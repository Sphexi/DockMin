"""Stack import pages for Compose and Swarm stacks: upload, review, passphrase, import, result."""

import re
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Annotated, Any, Concatenate, Final, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from fastapi.responses import HTMLResponse, Response

from app.auth.dependencies import require_administrator_or_not_found, require_user
from app.auth.errors import ProductError, ResourceNotFound, ValidationFailed
from app.auth.principal import Principal
from app.runtime import runtime_of
from app.services.object_locks import ObjectBusy
from app.services.pull_credentials import CredentialChoice
from app.services.stack_deploy import (
    ChangedSinceReview,
    PreexistingObjects,
    StackError,
    StackNameInUse,
    StackRejected,
)
from app.services.stack_import import (
    ArchiveAltered,
    ImportBlocked,
    ImportReview,
    StackImportChanged,
    StackImported,
    StackImportFailed,
    StackUploadGone,
    UnlockFailed,
    UnlockLimited,
)
from app.services.stack_import_plan import ImportChoices
from app.services.stack_jobs import TooManyStackJobs
from app.services.volume_views import VolumeNameInUse
from app.web.bound_handlers import bound_handler
from app.web.flash import Flash
from app.web.identifiers import PathId
from app.web.image_helpers import credential_choice_of
from app.web.object_pages import Failure, failure_of, page_response, problem_page, redirect, route
from app.web.problems import Titles, title_in
from app.web.registry_providers import CATALOGUE
from app.web.restore_upload import read_archive_upload
from app.web.stack_pages import OfferChoice
from app.web.stack_routes import problem_of, refusal_failure
from app.web.swarm_routes import swarm_router
from app.wiring.providers.hosts import Environments, StackImports, Stacks
from app.wiring.stacks import StackServices, start_stack_job

UPLOAD_ID_PATTERN: Final = re.compile(r"[0-9a-f]{32}")
FIELD: Final = re.compile(
    r"(?P<group>path|credential|secret|mount)-(?P<index>[0-9]{1,3})-(?P<part>source|choice|reference|name|value|confirm)"
)
SCALARS: Final = frozenset({"name", "action", "expected_plan"})
MAX_FIELDS: Final = 400
MAX_NAME_FIELD: Final = 512
MAX_VALUE_FIELD: Final = 70_000
MAX_TOKEN_FIELD: Final = 128
HEADING: Final = "Import stack"
CANCELLED: Final = "The upload was discarded. Nothing was changed."
OPENED: Final = "The sealed values were opened."
MAX_FLASHED: Final = 3

type Kind = Literal["compose", "swarm"]


@dataclass(frozen=True, slots=True)
class _Names:
    """The route names and templates of one stack kind."""

    kind: Kind
    form: str
    upload: str
    review: str
    run: str
    unlock: str
    cancel: str
    list: str
    detail: str
    job: str
    label: str


type Handler = Callable[Concatenate[_Names, ...], Awaitable[Response]]

COMPOSE: Final = _Names(
    "compose",
    "environment_stack_import_form",
    "environment_stack_import_upload",
    "environment_stack_import_review",
    "environment_stack_import_run",
    "environment_stack_import_unlock",
    "environment_stack_import_cancel",
    "environment_stack_list",
    "environment_stack_detail",
    "environment_stack_job",
    "Compose stack",
)
SWARM: Final = _Names(
    "swarm",
    "environment_swarm_stack_import_form",
    "environment_swarm_stack_import_upload",
    "environment_swarm_stack_import_review",
    "environment_swarm_stack_import_run",
    "environment_swarm_stack_import_unlock",
    "environment_swarm_stack_import_cancel",
    "environment_swarm_stack_list",
    "environment_swarm_stack_detail",
    "environment_swarm_stack_job",
    "Swarm stack",
)

router = APIRouter(
    prefix="/environments/{environment_id}/stacks",
    tags=["stacks"],
    dependencies=[Depends(require_user)],
)
swarm = swarm_router()
Administrator = Annotated[Principal, Depends(require_administrator_or_not_found)]


def _upload_id(upload_id: Annotated[str, Path(max_length=64)]) -> str:
    if UPLOAD_ID_PATTERN.fullmatch(upload_id) is None:
        raise ResourceNotFound("not found")
    return upload_id


UploadId = Annotated[str, Depends(_upload_id)]


def _session_id(actor: Principal) -> int:
    if actor.session_id is None:
        raise HTTPException(status_code=403)
    return actor.session_id


@dataclass(frozen=True, slots=True)
class _Posted:
    """The posted review form: the choices, the action and the raw rows to show again."""

    choices: ImportChoices
    action: str
    expected_plan: str
    chosen: dict[str, str]
    errors: dict[str, str]


async def _read_form(request: Request, fallback: str) -> _Posted:
    posted = await request.form()
    scalars: dict[str, str] = {}
    paths: dict[int, dict[str, str]] = {}
    credentials: dict[int, dict[str, str]] = {}
    secrets: dict[int, dict[str, str]] = {}
    mounts: dict[int, dict[str, str]] = {}
    for count, (key, value) in enumerate(posted.multi_items()):
        if count >= MAX_FIELDS:
            break
        if not isinstance(value, str):
            continue
        if key in SCALARS:
            scalars[key] = value
        elif (found := FIELD.fullmatch(key)) is not None:
            group = {
                "path": paths,
                "credential": credentials,
                "secret": secrets,
                "mount": mounts,
            }[found["group"]]
            group.setdefault(int(found["index"]), {})[found["part"]] = value
    errors: dict[str, str] = {}
    host_paths = {
        row["source"]: row.get("choice", "")
        for row in paths.values()
        if row.get("source") and row.get("choice")
    }
    chosen: dict[str, str] = {}
    made: dict[str, CredentialChoice] = {}
    for row in credentials.values():
        reference = row.get("reference", "").strip()
        if not reference:
            continue
        chosen[reference] = row.get("choice", "")
        try:
            choice = credential_choice_of(row.get("choice", ""))
        except ValidationFailed as invalid:
            errors[reference] = "; ".join(invalid.fields.values())
            continue
        if choice is not None:
            made[reference] = choice
    entered = {
        row["name"]: row["value"][:MAX_VALUE_FIELD]
        for row in secrets.values()
        if row.get("name") and row.get("value")
    }
    name = scalars.get("name", fallback)[:MAX_NAME_FIELD]
    return _Posted(
        ImportChoices(
            name=name,
            host_paths=host_paths,
            credentials=made,
            entered=entered,
            confirmed_mounts=frozenset(
                row["confirm"][:MAX_TOKEN_FIELD] for row in mounts.values() if row.get("confirm")
            ),
        ),
        scalars.get("action", ""),
        scalars.get("expected_plan", "")[:128],
        chosen,
        errors,
    )


TITLES: Final[Titles] = {
    ArchiveAltered: "The archive was changed",
    ChangedSinceReview: "Names are in use or changed",
    ObjectBusy: "This stack is busy",
    PreexistingObjects: "Names are in use or changed",
    StackImportFailed: "The import failed",
    StackNameInUse: "Names are in use or changed",
    StackUploadGone: "The upload is gone",
    VolumeNameInUse: "A volume name is in use",
}


def _failure_of(error: ProductError, stacks: StackServices, actor: Principal) -> Failure:
    if isinstance(error, StackRejected):
        found = problem_of(error, stacks, actor)
        rejection = found.rejection
        detail = "; ".join(
            [
                *found.errors.values(),
                *(text for _, text in (rejection.problems if rejection else ())),
            ]
        )
        title = rejection.title if rejection is not None else "The stack file is refused"
        return Failure(found.status, title, detail or str(error))
    if isinstance(error, StackError) and title_in(TITLES, error) is None:
        return refusal_failure(problem_of(error, stacks, actor), error)
    return failure_of(
        error,
        actor,
        TITLES,
        lambda busy, viewer: stacks.gate.describe_busy(busy, viewer),
        subject="the stack",
    )


def _href(request: Request, name: str, environment_id: int, **params: Any) -> str:
    return route(request, name, environment_id=environment_id, **params)


def _problem(
    names: _Names,
    request: Request,
    stacks: StackServices,
    error: ProductError,
    actor: Principal,
    environment_id: int,
    review_href: str | None = None,
) -> Response:
    gone = isinstance(error, StackUploadGone)
    return problem_page(
        request,
        heading=HEADING,
        failure=_failure_of(error, stacks, actor),
        back_href=_href(request, names.form if gone else names.list, environment_id),
        back_label="Upload the archive again" if gone else "Back to stacks",
        review_href=None if gone else review_href,
        region=None,
    )


async def _upload_page(
    names: _Names,
    request: Request,
    environments: Environments,
    actor: Principal,
    environment_id: int,
    *,
    errors: Mapping[str, str] | None = None,
    status_code: int = 200,
) -> Response:
    environment = (await environments.environments.get(actor, environment_id)).summary
    return page_response(
        request,
        "stacks/import_upload.html",
        {
            "environment": environment,
            "kind_label": names.label,
            "errors": errors or {},
            "post_href": _href(request, names.upload, environment_id),
            "list_href": _href(request, names.list, environment_id),
        },
        status_code,
    )


async def _review_page(
    names: _Names,
    request: Request,
    stacks: StackServices,
    actor: Principal,
    review: ImportReview,
    posted: _Posted | None,
    errors: Mapping[str, str],
    reference_errors: Mapping[str, str],
    status_code: int = 200,
) -> Response:
    chosen = posted.chosen if posted is not None else {}
    return page_response(
        request,
        "stacks/import_review.html",
        {
            "review": review,
            "plan": review.plan,
            "kind_label": names.label,
            "errors": errors,
            "entered": sorted(posted.choices.entered) if posted is not None else [],
            "offers": await _offers(stacks, actor, review, chosen, reference_errors),
            "catalogue": CATALOGUE,
            "post_href": _href(
                request,
                names.run,
                review.environment_id,
                upload_id=review.upload_id,
            ),
            "unlock_href": _href(
                request,
                names.unlock,
                review.environment_id,
                upload_id=review.upload_id,
            ),
            "cancel_href": _href(
                request,
                names.cancel,
                review.environment_id,
                upload_id=review.upload_id,
            ),
            "list_href": _href(request, names.list, review.environment_id),
        },
        status_code,
    )


async def _show_review(
    names: _Names,
    request: Request,
    stacks: StackServices,
    imports: Any,
    actor: Principal,
    environment_id: int,
    upload_id: str,
    posted: _Posted | None = None,
    errors: Mapping[str, str] | None = None,
    reference_errors: Mapping[str, str] | None = None,
    status_code: int = 200,
    notices: Mapping[str, str] | None = None,
) -> Response:
    try:
        review = await imports.review(
            actor,
            _session_id(actor),
            environment_id,
            names.kind,
            upload_id,
            None if posted is None else posted.choices,
        )
        merged = {**(errors or {}), **(posted.errors if posted is not None else {})}
        return await _review_page(
            names,
            request,
            stacks,
            actor,
            review,
            posted,
            {**merged, **(notices or {})},
            {**merged, **(reference_errors or {})},
            status_code,
        )
    except ProductError as error:
        return _problem(names, request, stacks, error, actor, environment_id)


async def import_form(
    names: _Names,
    request: Request,
    environments: Environments,
    actor: Administrator,
    environment_id: PathId,
) -> Response:
    """Show the archive upload form; administrators only."""
    return await _upload_page(names, request, environments, actor, environment_id)


async def upload_archive(
    names: _Names,
    request: Request,
    imports: StackImports,
    stacks: Stacks,
    environments: Environments,
    actor: Administrator,
    environment_id: PathId,
) -> Response:
    """Receive the archive as a stream, validate it and redirect to its review.

    The first part of the body is the CSRF token; no file byte is read before it is checked.
    """
    session_id = _session_id(actor)
    declared = request.headers.get("content-length", "")

    async def receive(parts: AsyncIterator[bytes]) -> str:
        return await imports.receive(
            actor,
            session_id,
            environment_id,
            names.kind,
            parts,
            declared_size=int(declared) if declared.isdigit() else None,
        )

    try:
        upload_id = await read_archive_upload(request, receive)
    except ValidationFailed as invalid:
        return await _upload_page(
            names,
            request,
            environments,
            actor,
            environment_id,
            errors=invalid.fields,
            status_code=422,
        )
    except ProductError as error:
        return _problem(names, request, stacks, error, actor, environment_id)
    return redirect(
        request,
        _href(request, names.review, environment_id, upload_id=upload_id),
    )


async def review_import(
    names: _Names,
    request: Request,
    imports: StackImports,
    stacks: Stacks,
    actor: Administrator,
    environment_id: PathId,
    upload_id: UploadId,
) -> Response:
    """Name everything the import creates; nothing is changed."""
    return await _show_review(names, request, stacks, imports, actor, environment_id, upload_id)


async def run_import(
    names: _Names,
    request: Request,
    imports: StackImports,
    stacks: Stacks,
    actor: Administrator,
    environment_id: PathId,
    upload_id: UploadId,
) -> Response:
    """Check the choices again, or create the stack and start its deployment as a job."""
    posted = await _read_form(request, "")
    if posted.action != "import":
        return await _show_review(
            names, request, stacks, imports, actor, environment_id, upload_id, posted=posted
        )
    review_href = _href(request, names.review, environment_id, upload_id=upload_id)
    try:
        with stacks.jobs.reserve(actor):
            result = await imports.import_stack(
                actor,
                environment_id,
                names.kind,
                upload_id,
                posted.choices,
                posted.expected_plan,
            )
    except (StackImportChanged, ImportBlocked) as refused:
        text = (
            "; ".join(refused.fields.values())
            if isinstance(refused, ValidationFailed)
            else str(refused)
        )
        return await _show_review(
            names,
            request,
            stacks,
            imports,
            actor,
            environment_id,
            upload_id,
            posted=posted,
            errors={"import": text},
            status_code=409,
        )
    except (StackNameInUse, PreexistingObjects):
        return await _show_review(
            names,
            request,
            stacks,
            imports,
            actor,
            environment_id,
            upload_id,
            posted=posted,
            status_code=409,
        )
    except StackRejected as rejected:
        found = problem_of(rejected, stacks, actor)
        return await _show_review(
            names,
            request,
            stacks,
            imports,
            actor,
            environment_id,
            upload_id,
            posted=posted,
            errors=dict(found.errors) or {"stack": "; ".join(rejected.fields.values())},
            reference_errors=dict(found.reference_errors),
            status_code=found.status,
        )
    except ProductError as error:
        return _problem(names, request, stacks, error, actor, environment_id, review_href)
    return _deploy(request, stacks, actor, environment_id, result, posted.choices, names)


async def unlock_import(
    names: _Names,
    request: Request,
    imports: StackImports,
    stacks: Stacks,
    actor: Administrator,
    environment_id: PathId,
    upload_id: UploadId,
) -> Response:
    """Open the sealed values with the passphrase; the passphrase is shown again nowhere."""
    posted = await request.form()
    passphrase = posted.get("passphrase")
    try:
        await imports.unlock(
            actor,
            _session_id(actor),
            environment_id,
            names.kind,
            upload_id,
            passphrase if isinstance(passphrase, str) else "",
        )
    except UnlockFailed as failed:
        return await _show_review(
            names,
            request,
            stacks,
            imports,
            actor,
            environment_id,
            upload_id,
            errors={"passphrase": str(failed)},
            status_code=422,
        )
    except UnlockLimited as limited:
        return await _show_review(
            names,
            request,
            stacks,
            imports,
            actor,
            environment_id,
            upload_id,
            errors={"passphrase": str(limited)},
            status_code=429,
        )
    except ValidationFailed as invalid:
        return await _show_review(
            names,
            request,
            stacks,
            imports,
            actor,
            environment_id,
            upload_id,
            errors=invalid.fields,
            status_code=422,
        )
    except ProductError as error:
        return _problem(names, request, stacks, error, actor, environment_id)
    return redirect(
        request,
        _href(request, names.review, environment_id, upload_id=upload_id),
        [Flash("ok", OPENED)],
    )


async def cancel_import(
    names: _Names,
    request: Request,
    imports: StackImports,
    stacks: Stacks,
    actor: Administrator,
    environment_id: PathId,
    upload_id: UploadId,
) -> Response:
    """Discard the held upload and remove its file."""
    try:
        await imports.cancel(actor, _session_id(actor), environment_id, names.kind, upload_id)
    except ProductError as error:
        return _problem(names, request, stacks, error, actor, environment_id)
    return redirect(request, _href(request, names.list, environment_id), [Flash("ok", CANCELLED)])


def _deploy(
    request: Request,
    stacks: StackServices,
    actor: Principal,
    environment_id: int,
    result: StackImported,
    choices: ImportChoices,
    names: _Names,
) -> Response:
    """Start the deployment of the stack that now exists and send the caller to its job page."""
    summary = (
        f"Imported {names.label.lower()} {result.name}: "
        f"{len(result.volumes)} volume{'' if len(result.volumes) == 1 else 's'} written, "
        f"{result.variables} variable{'' if result.variables == 1 else 's'}."
    )
    flashes = [
        Flash("ok", summary),
        *(Flash("warn", text) for text in result.warnings[:MAX_FLASHED]),
    ]
    name = result.name
    credentials = dict(choices.credentials)
    try:
        if names.kind == "compose":
            job_id = start_stack_job(
                runtime_of(request),
                actor,
                environment_id,
                "create",
                name,
                lambda services, progress: services.actions.deploy(
                    actor,
                    environment_id,
                    name,
                    choices=credentials,
                    progress=progress,
                    check_collisions=True,
                ),
            )
        else:
            job_id = start_stack_job(
                runtime_of(request),
                actor,
                environment_id,
                "create",
                name,
                lambda services, progress: services.swarm_actions.deploy(
                    actor,
                    environment_id,
                    name,
                    sink=progress,
                    choices=credentials,
                    check_collisions=True,
                ),
                stack_kind="swarm",
            )
    except TooManyStackJobs as busy:
        return page_response(
            request,
            "stacks/import_result.html",
            {
                "result": result,
                "kind_label": names.label,
                "reason": str(busy),
                "detail_href": route(
                    request,
                    names.detail,
                    environment_id=environment_id,
                    **{_DETAIL[names.kind]: name},
                ),
                "list_href": route(request, names.list, environment_id=environment_id),
            },
            429,
        )
    return redirect(
        request, route(request, names.job, environment_id=environment_id, job_id=job_id), flashes
    )


_DETAIL: Final = {"compose": "stack_name", "swarm": "namespace"}


async def _offers(
    stacks: StackServices,
    actor: Principal,
    review: ImportReview,
    posted: Mapping[str, str],
    errors: Mapping[str, str],
) -> tuple[OfferChoice, ...]:
    """Build the credential pickers, one per image to pull, with nothing chosen until asked."""
    references = list(review.pull_references)
    if not references:
        return ()
    offers = await stacks.offers.credential_pickers(actor, review.environment_id, references)
    shown: list[OfferChoice] = []
    for index, (reference, offer) in enumerate(zip(references, offers, strict=True)):
        valid = {"anonymous", *(str(candidate.id) for candidate in offer.candidates)}
        text = posted.get(reference, "").strip()
        shown.append(
            OfferChoice(
                index, reference, offer, text if text in valid else "", errors.get(reference)
            )
        )
    return tuple(shown)


def _register(target: APIRouter, names: _Names, base: str) -> None:
    """Add the import routes of one stack kind to its router; `base` is the path below it."""
    start = f"{base}/-/import"
    held = f"{start}/{{upload_id}}"
    get, post = ["GET"], ["POST"]

    def add(methods: list[str], path: str, name: str, handler: Handler) -> None:
        target.add_api_route(
            path,
            bound_handler(handler, names),
            methods=methods,
            response_class=HTMLResponse,
            name=name,
        )

    add(get, start, names.form, import_form)
    add(post, start, names.upload, upload_archive)
    add(get, held, names.review, review_import)
    add(post, held, names.run, run_import)
    add(post, f"{held}/unlock", names.unlock, unlock_import)
    add(post, f"{held}/cancel", names.cancel, cancel_import)


_register(router, COMPOSE, "")
_register(swarm, SWARM, "/stacks")
