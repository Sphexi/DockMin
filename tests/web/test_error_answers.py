"""The status, heading, title and text each surface answers a product error with."""

from collections.abc import Mapping
from types import SimpleNamespace
from typing import Any, NamedTuple

import pytest
from fastapi import FastAPI

import app.services.backups as backups
import app.services.container_export as container_export
import app.services.container_files as container_files
import app.services.container_provisioning as provisioning
import app.services.image_views as image_views
import app.services.networks as networks
import app.services.stack_deploy as stack_deploy
import app.services.stack_export as stack_export
import app.services.stack_import as stack_import
import app.services.swarm_service_views as service_views
import app.services.terminals as terminals
import app.services.volume_export as volume_export
import app.services.volume_import as volume_import
import app.services.volume_views as volume_views
from app.auth.errors import (
    PermissionDenied,
    ResourceNotFound,
    SelfIdentityIncomplete,
    SelfProtected,
)
from app.auth.passwords import HashingBusy
from app.scheduler.loop import SchedulerBusy
from app.services.bulk_bindings import BulkReviewBusy, BulkReviewExpired
from app.services.container_actions import ContainerGone, ContainerStateConflict, EngineRefused
from app.services.container_import import ContainerImportFailed
from app.services.container_stats import ContainerNotRunning
from app.services.containers import ContainerListTooLarge
from app.services.critical_sections import ShuttingDown
from app.services.object_locks import TooManyStreams
from app.services.onboarding import OnboardingChanged
from app.services.pull_credentials import CandidateListTooLarge
from app.services.registry_resolution import CredentialSetUnavailable
from app.services.restore import RestoreBusy
from app.services.stack_jobs import TooManyStackJobs
from app.services.swarm import NodeChangedSinceReview, NodeGone, NodeRefused
from app.services.swarm_configs import (
    SwarmObjectChangedSinceReview,
    SwarmObjectGone,
    SwarmObjectInUse,
)
from app.web.problems import UNREACHABLE_NEXT, error_copy
from tests.auth_support import ADMIN_SESSION_TOKEN, Browsers
from tests.error_answer_support import (
    LOCKED,
    TOO_LARGE,
    UNDECIDED,
    UNREACHABLE,
    WRONG,
    FailingService,
    Notice,
    answering,
    failing,
    notice_of,
    send,
    serve,
)

pytestmark = [
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.usefixtures("module_app_guard"),
]


class Said(NamedTuple):
    """An error shown with a text that is not its own."""

    error: Exception
    text: str


type Row = tuple[str | Exception | Said, ...]


class Surface(NamedTuple):
    """One request, and the notice each error its service can raise is shown as.

    A row is the status and title, then the errors answered so. `data` makes the request a post.
    """

    heading: str
    route: str
    rows: tuple[Row, ...]
    data: Mapping[str, str] | None = None
    answers: Mapping[str, Any] = {}


def held(who: str, subject: str, age: int) -> Said:
    text = f"{who} started a remove on {subject} {age} seconds ago and it has not finished. "
    return Said(LOCKED, f"{text}Wait for it to complete, then try again.")


def busy(title: str, subject: str = "it") -> Row:
    """Pin a locked object on a surface whose service describes the holder."""
    return f"409 {title}", held("Another user", subject, 5)


def locked(title: str) -> Row:
    """Pin a locked object on a surface that describes the holder itself."""
    return f"409 {title}", held("holder", "it", 0)


def failed(reason: str) -> stack_deploy.StackOperationFailed:
    return stack_deploy.StackOperationFailed(reason, "The operation failed.")


ENGINE_TEXT = "invalid reference format"
PROTECTED = SelfProtected("This is the container dockmin runs in.")
UNKNOWN_SELF = SelfIdentityIncomplete("dockmin cannot tell yet.")
DENIED = PermissionDenied("internal reason")
HIDDEN = ResourceNotFound("internal reason")
PAUSED = ContainerStateConflict("It is paused.")
VOLUME_REFUSED = volume_views.VolumeRefused(ENGINE_TEXT)

AGAIN = Said(UNREACHABLE, f"{UNREACHABLE} {UNREACHABLE_NEXT}")
NOT_REACHABLE: Row = (
    "503 The environment is not reachable",
    AGAIN,
    Said(UNDECIDED, f"{UNDECIDED} {UNREACHABLE_NEXT}"),
)
UNAVAILABLE = "503 Not available right now"
HOST: tuple[Row, ...] = (NOT_REACHABLE, (UNAVAILABLE, TOO_LARGE, ContainerListTooLarge()))
CHECK: Row = ("400 Check the request", WRONG)
SELF: Row = ("409 Protected", PROTECTED)
OWN: Row = ("409 This container is protected", PROTECTED)
NO_CONTAINER: Row = ("404 The container no longer exists", ContainerGone())
VOLUME_CHANGED: Row = ("409 The volume changed", volume_views.VolumeChangedSinceReview())
NO_VOLUME: Row = ("404 The volume no longer exists", volume_views.VolumeGone())
REFUSED = "502 Docker refused the action"
CHANGED = "409 It changed since you reviewed it"
GONE = "404 It no longer exists"
NAMES = "409 Objects with these names already exist"
PREEXISTING = stack_deploy.PreexistingObjects(["Network shop"])
TOO_MANY: Row = ("429 Too many operations are running", TooManyStackJobs("user"))
STACK: tuple[Row, ...] = (
    busy("This stack is busy", "the stack"),
    (NAMES, PREEXISTING, failed("preexisting_objects")),
    ("409 The stack changed", stack_deploy.ChangedSinceReview(), failed("changed_since_review")),
    ("409 The stack is not deployed", stack_deploy.NotDeployed()),
    ("503 Docker Compose is not ready", stack_deploy.ComposeNotReady(message="Not installed.")),
    ("503 The server is busy", stack_deploy.StackBusy()),
    ("503 The result is not known", failed("outcome_unknown")),
    (UNAVAILABLE, failed("unreachable")),
    ("403 Your role cannot deploy this", failed("restricted")),
    ("502 Docker or Compose failed", failed("compose_failed")),
    TOO_MANY,
    CHECK,
    *HOST,
)
SWARM: tuple[Row, ...] = (
    busy("This object is busy"),
    ("409 The credential set cannot be used", CredentialSetUnavailable("missing")),
    (REFUSED, EngineRefused(ENGINE_TEXT)),
    CHECK,
    *HOST,
)
NOT_ENABLED = "The automation was not enabled"
EXPIRED = "A review is held for 30 minutes for the person who started it. Start a new review."
APPLYING = (
    "This review is already being applied. Its result is shown on the review when it finishes."
)
ONBOARDING_REVIEWS = SimpleNamespace(
    get=lambda *_: object(),
    confirmed=lambda *_: object(),
    begin_apply=lambda *_: True,
    end_apply=lambda *_: None,
)

SURFACES = (
    Surface(
        "Remove volume",
        "environment_volume_remove_run",
        (
            busy("This volume is busy"),
            SELF,
            (*VOLUME_CHANGED, volume_views.VolumeNameInUse()),
            CHECK,
            ("409 The volume is in use", volume_views.VolumeInUse(1)),
            ("409 The removal cannot go ahead", volume_views.ForceRefused((), 1)),
            ("409 A container cannot do that now", PAUSED),
            NO_VOLUME,
            ("404 A container no longer exists", ContainerGone()),
            (REFUSED, VOLUME_REFUSED, EngineRefused(ENGINE_TEXT)),
            *HOST,
        ),
        {"expected_in_use": "0"},
    ),
    Surface(
        "Volume",
        "environment_volume_detail",
        HOST,
    ),
    Surface(
        "Export volume",
        "environment_volume_export_confirm",
        (
            locked("This volume is busy"),
            SELF,
            VOLUME_CHANGED,
            CHECK,
            NO_VOLUME,
            (
                "409 The volume cannot be exported",
                volume_export.VolumeExportRefused("x", "Not now."),
            ),
            *HOST,
        ),
    ),
    Surface(
        "Import volume",
        "environment_volume_import_review",
        (
            locked("This volume is busy"),
            SELF,
            ("409 The upload is gone", volume_import.ImportUploadGone()),
            (
                "409 The volume cannot be imported",
                volume_import.VolumeImportRefused("x", "Not now."),
            ),
            ("502 The import failed", volume_import.VolumeImportFailed("x", volume_removed=True)),
            CHECK,
            ("502 Docker refused this configuration", VOLUME_REFUSED),
            *HOST,
        ),
    ),
    Surface(
        "Remove network",
        "environment_network_remove_run",
        (
            busy("This object is busy"),
            ("409 The network changed", networks.NetworkChangedSinceReview()),
            CHECK,
            ("409 The network is in use", networks.NetworkInUse(1)),
            ("409 The network cannot be removed", networks.NetworkPredefined()),
            OWN,
            ("409 The container cannot do that now", PAUSED),
            ("404 The network no longer exists", networks.NetworkGone()),
            NO_CONTAINER,
            (REFUSED, networks.NetworkRefused(ENGINE_TEXT)),
            *HOST,
        ),
        {"expected_in_use": "0", "expected_name": "front"},
    ),
    Surface(
        "Remove image",
        "environment_image_remove_run",
        (
            busy("This image is busy", "this image"),
            ("409 The image changed", image_views.ImageChangedSinceReview()),
            ("409 The image is in use", image_views.ImageInUse(1)),
            ("409 Other images depend on this one", image_views.ImageHasDependents()),
            CHECK,
            ("404 The image no longer exists", image_views.ImageGone()),
            (REFUSED, EngineRefused()),
            *HOST,
        ),
        {"expected_in_use": "0"},
    ),
    Surface(
        "Stop did not run",
        "environment_container_action",
        (
            OWN,
            ("409 The action could not be carried out", PAUSED),
            CHECK,
            ("409 The container changed", provisioning.NameChanged()),
            NO_CONTAINER,
            (REFUSED, EngineRefused()),
            (
                "403 You cannot change this container",
                Said(DENIED, "You can read it but not change it."),
            ),
            (
                "404 Container not found",
                Said(HIDDEN, "It does not exist, or you do not have access to it."),
            ),
            (UNAVAILABLE, ShuttingDown()),
            ("503 The environment is not reachable", AGAIN),
            ("503 The container cannot be read", TOO_LARGE),
        ),
        {"expected_name": "web"},
    ),
    Surface(
        "Stop: outcome unknown",
        "environment_container_action",
        (("503 The environment is not reachable", NOT_REACHABLE[2]),),
        {"expected_name": "web"},
    ),
    Surface(
        "Container",
        "environment_container_detail",
        (("503 This container cannot be shown", UNREACHABLE, TOO_LARGE),),
    ),
    Surface(
        "Recreate did not complete",
        "environment_container_recreate",
        (
            OWN,
            ("409 The container changed", provisioning.NameChanged()),
            (
                "409 This container cannot be recreated",
                provisioning.NotRecreatable(["auto_remove"]),
            ),
            ("400 Check the container's configuration", WRONG),
            NO_CONTAINER,
            ("409 The container cannot be recreated now", PAUSED),
            (
                "502 The image could not be pulled",
                Said(
                    provisioning.PullFailed(),
                    f"{provisioning.PullFailed()} The original container was not changed.",
                ),
            ),
            ("200 The container was not recreated", provisioning.RecreateFailed("It failed.")),
            (
                "502 The container was not recreated",
                provisioning.ConfigurationRejected(ENGINE_TEXT),
            ),
            ("503 The environment is not reachable", AGAIN),
            ("503 The container cannot be read", TOO_LARGE),
            (UNAVAILABLE, ShuttingDown()),
        ),
        {},
    ),
    Surface(
        "Recreate result unknown",
        "environment_container_recreate",
        (
            (
                "200 The result of the recreate is not known",
                provisioning.RecreateFailed("No answer.", outcome_unknown=True),
            ),
            ("503 The result of the recreate is not known", UNDECIDED),
        ),
        {},
    ),
    Surface(
        "Terminal",
        "environment_container_terminal",
        (
            OWN,
            ("403 A terminal cannot be opened here", terminals.RestrictedContainer(("mounts",))),
            ("409 The container is not running", ContainerNotRunning()),
            (
                "409 This container cannot be attached to",
                terminals.AttachNotAvailable("Use exec."),
            ),
            ("429 Too many terminals are open", TooManyStreams("user", "terminal")),
            NO_CONTAINER,
            *HOST,
        ),
        {},
    ),
    Surface(
        "Export container",
        "environment_container_export_confirm",
        (
            locked("A volume is busy"),
            SELF,
            ("409 The container changed", container_export.ContainerChangedSinceReview()),
            CHECK,
            (
                "409 The container cannot be exported",
                container_export.ContainerExportRefused("x", "Not now."),
            ),
            *HOST,
        ),
    ),
    Surface(
        "Import container",
        "environment_container_import_review",
        (
            locked("An object is busy"),
            ("409 The archive was changed", stack_import.ArchiveAltered()),
            ("409 The upload is gone", stack_import.StackUploadGone()),
            ("502 The import failed", ContainerImportFailed("x", removed=(), kept=())),
            (
                "502 Docker refused the request",
                networks.NetworkRefused(ENGINE_TEXT),
                VOLUME_REFUSED,
            ),
            ("409 The import cannot start", stack_import.ImportBlocked("x", "Names collide.")),
            CHECK,
            *HOST,
        ),
    ),
    Surface(
        "Forget stack",
        "environment_stack_forget_run",
        STACK,
        {},
    ),
    Surface(
        "Forget stack",
        "environment_swarm_stack_forget_run",
        STACK,
        {},
    ),
    Surface(
        "Export stack",
        "environment_stack_export_confirm",
        (
            locked("This stack is busy"),
            SELF,
            (
                "409 The stack changed",
                Said(
                    stack_export.StackChangedSinceReview(),
                    "The stack changed after you reviewed it. Review it again.",
                ),
            ),
            CHECK,
            (
                "409 The stack cannot be exported",
                stack_export.StackExportRefused("x", "Not now."),
            ),
            *HOST,
        ),
    ),
    Surface(
        "Import stack",
        "environment_stack_import_review",
        (
            ("409 The archive was changed", stack_import.ArchiveAltered()),
            ("409 The upload is gone", stack_import.StackUploadGone()),
            ("502 The import failed", stack_import.StackImportFailed("x", removed=(), kept=())),
            (
                "409 Names are in use or changed",
                stack_deploy.ChangedSinceReview(),
                stack_deploy.StackNameInUse(),
                PREEXISTING,
            ),
            (
                "400 Docker Compose rejected the file",
                stack_deploy.StackRejected({"compose_file": "Bad file."}, "invalid_compose"),
            ),
            ("503 The server is busy", stack_deploy.StackBusy()),
            ("502 Docker or Compose failed", failed("compose_failed")),
            TOO_MANY,
            ("409 A volume name is in use", volume_views.VolumeNameInUse()),
            CHECK,
            *HOST,
        ),
    ),
    Surface(
        "Scale service",
        "environment_swarm_service_scale_run",
        (
            (CHANGED, service_views.ServiceChangedSinceReview()),
            ("409 This service cannot be scaled", service_views.NotReplicated()),
            ("409 There is nothing to roll back to", service_views.NoPreviousSpec()),
            (GONE, service_views.ServiceGone()),
            (REFUSED, service_views.ServiceRefused(ENGINE_TEXT)),
            *SWARM,
        ),
        {"replicas": "2", "expected_replicas": "1", "expected_version": "1"},
    ),
    Surface(
        "Change node availability",
        "environment_swarm_node_availability_run",
        (
            (CHANGED, NodeChangedSinceReview()),
            (GONE, NodeGone()),
            (REFUSED, NodeRefused(ENGINE_TEXT)),
            *SWARM,
        ),
        {"availability": "drain", "expected_version": "1"},
    ),
    Surface(
        "Remove node",
        "environment_swarm_node_remove_run",
        (("409 This node is protected", PROTECTED),),
        {"expected_version": "1"},
    ),
    Surface(
        "Edit labels",
        "environment_swarm_config_labels",
        (
            (
                "409 This config is in use",
                Said(
                    SwarmObjectInUse("config", 2),
                    "2 services use this config. Remove it from them first.",
                ),
            ),
            (CHANGED, SwarmObjectChangedSinceReview("config")),
            (GONE, SwarmObjectGone("config")),
            *SWARM,
        ),
    ),
    Surface(
        "Enable automation",
        "automation_rule_enable",
        (
            (f"422 {NOT_ENABLED}", WRONG),
            (f"409 {NOT_ENABLED}", SchedulerBusy("A run is open.")),
            (f"503 {NOT_ENABLED}", UNREACHABLE, UNDECIDED, TOO_LARGE),
        ),
        {},
    ),
    Surface(
        "Bind unbound images",
        "bulk_binding_apply",
        (
            ("409 The review has expired", Said(BulkReviewExpired(), EXPIRED)),
            ("409 Already being applied", Said(BulkReviewBusy(), APPLYING)),
            ("400 Check the selection", WRONG),
            *HOST,
        ),
        {},
    ),
    Surface(
        "Adopt everything on this host",
        "environment_onboarding_apply",
        (
            ("409 The host changed", OnboardingChanged()),
            ("400 Check the selection", WRONG),
            *HOST,
        ),
        {},
        {"reviews": ONBOARDING_REVIEWS},
    ),
    Surface(
        "Download a backup",
        "backup_download",
        (
            (
                "503 The backup could not be made",
                backups.BackupFailed("insufficient_space", "No space."),
            ),
        ),
        {},
    ),
    Surface(
        "Restore",
        "restore_begin",
        (("409 The restore cannot do that now", RestoreBusy("Already running.")),),
        {"confirm_offline": "yes"},
    ),
)


def expected(rows: tuple[Row, ...], heading: str | None) -> list[tuple[Exception, Notice]]:
    """Pair each error with its notice; the text is the error's own unless the row gives one."""
    pairs = []
    for label, *shown in rows:
        status, title = str(label).split(" ", 1)
        for item in shown:
            error, text = item if isinstance(item, Said) else (item, str(item))
            assert isinstance(error, Exception)
            detail = getattr(error, "engine_detail", None)
            pairs.append((error, Notice(int(status), title, text, heading, detail)))
    return pairs


async def check(app: FastAPI, browsers: Browsers, surface: Surface, *, htmx: bool = False) -> None:
    client = browsers.open(session_token=ADMIN_SESSION_TOKEN)
    pairs = expected(surface.rows, None if htmx else surface.heading)

    answered = []
    for error, _ in pairs:
        serve(app, FailingService(error, surface.answers))
        response = await send(client, app, surface.route, surface.data, htmx=htmx)
        answered.append(notice_of(response))

    assert answered == [notice for _, notice in pairs]


@pytest.mark.parametrize(
    "surface", SURFACES, ids=[f"{surface.route}: {surface.heading}" for surface in SURFACES]
)
async def test_each_error_a_surface_can_raise_has_its_own_notice(
    module_started_app: FastAPI, module_browsers: Browsers, surface: Surface
) -> None:
    await check(module_started_app, module_browsers, surface)


FRAGMENTS = (
    Surface("", "environment_volume_detail", HOST),
    Surface("", "environment_container_network_disconnect", HOST),
    Surface(
        "",
        "environment_container_action",
        (OWN, NO_CONTAINER, NOT_REACHABLE),
        {"expected_name": "web"},
    ),
)


@pytest.mark.parametrize("surface", FRAGMENTS, ids=[surface.route for surface in FRAGMENTS])
async def test_a_fragment_shows_the_notice_of_the_error_a_route_handles(
    module_started_app: FastAPI, module_browsers: Browsers, surface: Surface
) -> None:
    await check(module_started_app, module_browsers, surface, htmx=True)


async def test_image_and_container_actions_do_not_show_dockers_own_text(
    module_started_app: FastAPI, module_browsers: Browsers
) -> None:
    client = module_browsers.open(session_token=ADMIN_SESSION_TOKEN)
    serve(module_started_app, FailingService(EngineRefused(ENGINE_TEXT)))
    data = {"expected_in_use": "0", "expected_name": "web"}

    image = await send(client, module_started_app, "environment_image_remove_run", data)
    container = await send(client, module_started_app, "environment_container_action", data)

    assert (image.status_code, container.status_code) == (502, 502)
    assert ENGINE_TEXT not in image.text + container.text


UNCAUGHT: tuple[Row, ...] = (
    ("403 Your role does not allow this", Said(DENIED, error_copy(403).message)),
    ("404 Not found", Said(HIDDEN, error_copy(404).message)),
    ("409 Protected", PROTECTED, UNKNOWN_SELF),
    CHECK,
    ("503 The environment is not reachable", AGAIN),
    (UNAVAILABLE, ShuttingDown(), TOO_LARGE),
    (REFUSED, EngineRefused()),
)


@pytest.mark.parametrize("htmx", [False, True], ids=["page", "fragment"])
@pytest.mark.parametrize(
    ("route", "rows"),
    [
        ("environment_network_new", UNCAUGHT),
        ("environment_stack_forget_run", UNCAUGHT[:3]),
        ("environment_swarm_service_force_update_run", UNCAUGHT[:3]),
    ],
)
async def test_an_error_the_route_leaves_is_answered_by_its_category(
    module_started_app: FastAPI,
    module_browsers: Browsers,
    route: str,
    rows: tuple[Row, ...],
    htmx: bool,
) -> None:
    client = module_browsers.open(session_token=ADMIN_SESSION_TOKEN)
    data = {"expected_version": "1"} if route.endswith("_run") else None
    pairs = expected(rows, None)

    answered, reswaps = [], set()
    for error, _ in pairs:
        serve(module_started_app, FailingService(error))
        response = await send(client, module_started_app, route, data, htmx=htmx)
        answered.append(notice_of(response)._replace(heading=None))
        reswaps.add(response.headers.get("HX-Reswap"))

    assert answered == [notice for _, notice in pairs]
    assert reswaps == ({"none"} if htmx else {None})


async def test_a_full_password_check_queue_says_when_to_retry(
    module_started_app: FastAPI, module_browsers: Browsers
) -> None:
    client = module_browsers.open(session_token=ADMIN_SESSION_TOKEN)
    serve(module_started_app, FailingService(HashingBusy()))

    notice = notice_of(await send(client, module_started_app, "environment_network_new"))

    assert (notice.status, notice.retry_after) == (503, "1")


NOT_STARTED = Notice(429, "The export was not started", "Busy.", "", None, "5")
DOWNLOAD = "Download from container"
OPENED: tuple[tuple[str, str, dict[str, str] | None, Exception, Notice], ...] = (
    (
        "volume_export_routes.open_volume_export_service",
        "environment_volume_export",
        {},
        volume_export.VolumeExportBusy("Busy."),
        NOT_STARTED._replace(heading="Export volume"),
    ),
    (
        "container_export_routes.open_container_export_service",
        "environment_container_export",
        {"secret_handling": "omit"},
        container_export.ContainerExportBusy("Busy."),
        NOT_STARTED._replace(heading="Export container"),
    ),
    (
        "stack_export_routes.open_stack_export_service",
        "environment_stack_export",
        {"secrets": "omitted"},
        stack_export.StackExportBusy("Busy."),
        NOT_STARTED._replace(heading="Export stack"),
    ),
    (
        "container_file_routes.open_container_files",
        "container_file_download?path=/etc",
        None,
        container_files.ContainerFileBusy("Busy."),
        NOT_STARTED._replace(title="The download was not started", heading=DOWNLOAD),
    ),
    (
        "container_file_routes.open_container_files",
        "container_file_download?path=/etc",
        None,
        TOO_LARGE,
        Notice(503, "Not available right now", str(TOO_LARGE), DOWNLOAD),
    ),
)


@pytest.mark.parametrize(
    ("opener", "route", "data", "error", "notice"),
    OPENED,
    ids=[f"{case[1]}-{type(case[3]).__name__}" for case in OPENED],
)
async def test_a_download_that_cannot_start_says_why_and_when_to_retry(
    module_started_app: FastAPI,
    module_browsers: Browsers,
    monkeypatch: pytest.MonkeyPatch,
    opener: str,
    route: str,
    data: dict[str, str] | None,
    error: Exception,
    notice: Notice,
) -> None:
    client = module_browsers.open(session_token=ADMIN_SESSION_TOKEN)
    monkeypatch.setattr(f"app.web.{opener}", lambda *_: FailingService(error))

    assert notice_of(await send(client, module_started_app, route, data)) == notice


CONFIRMATION = SimpleNamespace(
    image="nginx", pull_available=False, environment_id=1, container_id="x", name="web"
)
IMPORT_REVIEW = SimpleNamespace(
    plan=None, pull_references=("nginx:1",), environment_id=1, upload_id="x"
)
TOO_MANY_SETS = CandidateListTooLarge()


@pytest.mark.parametrize(
    ("route", "service", "data", "status", "text"),
    [
        pytest.param(
            "environment_image_push_start",
            FailingService(UNREACHABLE, {"prepare_push": failing(WRONG)}),
            {},
            503,
            AGAIN.text,
            id="push form shown again",
        ),
        pytest.param(
            "environment_container_recreate_confirm",
            FailingService(UNREACHABLE, {"recreate_confirmation": answering(CONFIRMATION)}),
            None,
            503,
            AGAIN.text,
            id="recreate review after its first read",
        ),
        pytest.param(
            "environment_container_create",
            FailingService(ShuttingDown(), {"prepare_create": answering(False)}),
            {},
            503,
            str(ShuttingDown()),
            id="create while shutting down",
        ),
        pytest.param(
            "environment_stack_import_review",
            FailingService(TOO_MANY_SETS, {"review": answering(IMPORT_REVIEW)}),
            None,
            400,
            str(TOO_MANY_SETS),
            id="credential pickers of an import",
        ),
    ],
)
async def test_an_error_raised_late_in_a_request_keeps_its_status(
    module_started_app: FastAPI,
    module_browsers: Browsers,
    route: str,
    service: FailingService,
    data: dict[str, str] | None,
    status: int,
    text: str,
) -> None:
    client = module_browsers.open(session_token=ADMIN_SESSION_TOKEN)
    serve(module_started_app, service)

    notice = notice_of(await send(client, module_started_app, route, data))

    assert (notice.status, notice.text) == (status, text)
