"""Declarations that put the JSON API contract into the generated OpenAPI document."""

from collections.abc import Callable
from enum import StrEnum
from typing import Annotated, Any, Final

from fastapi import APIRouter, Query
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field

from app.db.repositories.pagination import MAX_PAGE_SIZE
from app.paths import HEALTH_PATH, HOOKS_PATH, READY_PATH
from app.services.environments import DEFAULT_PAGE_SIZE
from app.web.limits import MAX_BODY_BYTES

SECURITY_SCHEMES: Final[dict[str, dict[str, str]]] = {
    "apiToken": {
        "type": "http",
        "scheme": "bearer",
        "description": (
            "An API token created by a signed-in user at /account/tokens, sent as "
            "`Authorization: Bearer <token>`. The request acts as the token's user with that "
            "user's role and access. A session cookie alone is not accepted."
        ),
    },
    "webhookToken": {
        "type": "http",
        "scheme": "bearer",
        "description": (
            "A webhook token of the form `dkwh_<8 characters>_<43 characters>`, sent as "
            "`Authorization: Bearer <token>` or, on the path form, as the last path segment. "
            "An API token is not accepted."
        ),
    },
}

type Responses = dict[int | str, dict[str, Any]]


class Role(StrEnum):
    """The credential a route needs; the value is the first sentence of its description."""

    NONE = "Role: none."
    ANY_USER = "Role: any user."
    ADMINISTRATOR = "Role: administrator."
    WEBHOOK_TOKEN = "Role: webhook token."


class ReasonCode(StrEnum):
    """Every machine-readable `error.reason` a route under /api returns."""

    ADDRESS_REFUSED = "address_refused"
    AUTO_DISABLED = "auto_disabled"
    BUILD_NOT_AVAILABLE = "build_not_available"
    BUSY = "busy"
    CHANGED_SINCE_REVIEW = "changed_since_review"
    COMPOSE_BUSY = "compose_busy"
    COMPOSE_FAILED = "compose_failed"
    COMPOSE_UNAVAILABLE = "compose_unavailable"
    COMPOSE_VERSION_UNSUPPORTED = "compose_version_unsupported"
    CONTAINER_NAME_IN_USE = "container_name_in_use"
    CREDENTIAL_CHOICE_REQUIRED = "credential_choice_required"
    CREDENTIAL_UNAVAILABLE = "credential_unavailable"
    CREDENTIALS = "credentials"
    DISABLED = "disabled"
    DRY_RUN_UNSUPPORTED = "dry_run_unsupported"
    ENGINE = "engine"
    ENGINE_REJECTED = "engine_rejected"
    FILE_IN_USE = "file_in_use"
    FILE_MISSING = "file_missing"
    GIT_MANAGED = "git_managed"
    HOST_UNRESOLVED = "host_unresolved"
    IMAGE_MISSING = "image_missing"
    INVALID = "invalid"
    INVALID_COMPOSE = "invalid_compose"
    NAME_CHANGED = "name_changed"
    NAME_IN_USE = "name_in_use"
    NETWORK_DIFFERS = "network_differs"
    NOT_DEPLOYED = "not_deployed"
    NOT_REPLICATED = "not_replicated"
    NOT_RUNNING = "not_running"
    NOT_SWARM_MANAGER = "not_swarm_manager"
    OBJECT_BUSY = "object_busy"
    OUTCOME_UNKNOWN = "outcome_unknown"
    PAUSED = "paused"
    PORT_IN_USE = "port_in_use"
    PORT_RANGE_TOO_LARGE = "port_range_too_large"
    PREEXISTING_OBJECTS = "preexisting_objects"
    PULL_FAILED = "pull_failed"
    QUERY_NOT_SUPPORTED = "query_not_supported"
    REFUSED_CONSTRUCT = "refused_construct"
    RESTRICTED = "restricted"
    RULE_DISABLED = "rule_disabled"
    RUNNING = "running"
    SECRET_IN_CONFIG = "secret_in_config"
    SECRETS_UNREADABLE = "secrets_unreadable"
    SELF_IDENTITY_INCOMPLETE = "self_identity_incomplete"
    SELF_PROTECTED = "self_protected"
    SERVICE_NAME_INVALID = "service_name_invalid"
    SUBSYSTEM_DISABLED = "subsystem_disabled"
    TOO_LARGE = "too_large"
    TOO_MANY_OPERATIONS = "too_many_operations"
    UNAVAILABLE = "unavailable"
    UNREACHABLE = "unreachable"
    UNSUPPORTED = "unsupported"
    USE_HTTPS = "use_https"


HOST_FAILURES: Final = (
    ReasonCode.CREDENTIALS,
    ReasonCode.ENGINE,
    ReasonCode.NOT_SWARM_MANAGER,
    ReasonCode.OUTCOME_UNKNOWN,
    ReasonCode.UNREACHABLE,
    ReasonCode.UNSUPPORTED,
)


NULLABLE_KEYS: Final = frozenset({"exit_code", "installed", "required"})


def _without_null(schema: dict[str, Any]) -> None:
    """Describe an optional member as absent, not null, except the keys a body sends as null."""
    for name, prop in schema.get("properties", {}).items():
        if name in NULLABLE_KEYS:
            continue
        options = prop.get("anyOf")
        if options is None:
            continue
        present = [option for option in options if option != {"type": "null"}]
        if len(present) == 1 and len(options) == 2:
            del prop["anyOf"]
            prop.pop("default", None)
            prop.update(present[0])


class FieldError(BaseModel):
    """One refused parameter or body field; the submitted value is never echoed."""

    loc: list[str | int] = Field(
        description="Where the problem is: `query`, `path`, `body`, `configuration` or `compose`, "
        "then the name or path. Empty when the problem concerns the whole stack."
    )
    msg: str = Field(description="What is wrong.")


class Candidate(BaseModel):
    """A credential set that fits an image reference."""

    id: int = Field(description="The credential set id.")
    name: str = Field(description="The credential set name.")


class Holder(BaseModel):
    """Who holds the lock of a busy object."""

    action: str = Field(description="The action in progress.")
    age_seconds: int = Field(description="Seconds since the action started.")
    holder: str = Field(
        description="A user name, `you`, `another user` or a subsystem name, as the caller may "
        "be told."
    )
    held_by_you: bool = Field(description="Whether the caller started the action.")


class CredentialReference(BaseModel):
    """An image reference of a stack that needs a credential choice."""

    reference: str = Field(description="The image reference.")
    message: str = Field(description="Why a choice is needed.")
    candidates: list[Candidate] = Field(description="The sets that fit the reference.")


class Finding(BaseModel):
    """One use a restriction refuses, at a Compose path."""

    path: str = Field(description="The Compose path of the refused use.")
    option: str = Field(description="The refused option.")
    label: str = Field(description="The option's label.")
    message: str = Field(description="The sentence shown beside the refusal.")


class ErrorDetail(BaseModel):
    """The `error` object. A key that does not apply is absent.

    `exit_code`, `installed` and `required` are null, not absent, when the error carries them
    without a value.
    """

    model_config = ConfigDict(json_schema_extra=_without_null)

    status: int = Field(description="The HTTP status.")
    message: str = Field(
        description="The status phrase, or the product's text for a domain failure."
    )
    reason: ReasonCode | None = Field(
        default=None, description="A machine-readable reason, on some domain failures."
    )
    fields: list[FieldError] | None = Field(
        default=None,
        description="The refused parameters or body fields. A stack refusal always carries it, "
        "and it is empty when the refusal names no field.",
    )
    holder: Holder | None = Field(default=None, description="The holder of a busy lock.")
    candidates: list[Candidate] | None = Field(
        default=None, description="The credential sets to choose between."
    )
    blockers: list[str] | None = Field(
        default=None, description="The codes of the blockers that stop a container recreate."
    )
    objects: list[str] | None = Field(
        default=None, description="The networks and volumes that already exist."
    )
    references: list[CredentialReference] | None = Field(
        default=None, description="The image references that need a credential choice."
    )
    findings: list[Finding] | None = Field(
        default=None, description="The uses a restriction refuses."
    )
    stderr: str | None = Field(
        default=None, description="Docker Compose's error text, scrubbed of secret values."
    )
    warnings: list[str] | None = Field(
        default=None, description="The warnings of the container name and port check."
    )
    exit_code: int | None = Field(
        default=None,
        description="The exit status of Docker Compose; null when it ended without one.",
    )
    events: int | None = Field(default=None, description="The number of Compose events seen.")
    progress: str | None = Field(default=None, description="A summary of the progress made.")
    failed_object: str | None = Field(
        default=None,
        description="The object a Swarm stack redeploy stopped at, as `kind:name`.",
    )
    installed: str | None = Field(
        default=None,
        description="The installed Docker Compose version; null for `compose_unavailable`.",
    )
    required: str | None = Field(
        default=None,
        description="The minimum Docker Compose version; null for `compose_unavailable`.",
    )
    stack_created: bool | None = Field(
        default=None, description="True when the stack exists although the deployment failed."
    )
    stack: str | None = Field(
        default=None, description="The name of the stack that exists, with `stack_created`."
    )


class ErrorResponse(BaseModel):
    """The body of every error under /api."""

    error: ErrorDetail


def operation(
    role: Role, summary: str, description: str = "", *, token_in_path: bool = False
) -> dict[str, Any]:
    """Return the keyword arguments that declare an operation's summary, role and security."""
    declared: dict[str, Any] = {
        "summary": summary,
        "description": f"{role.value} {description}".strip(),
    }
    match role:
        case Role.ANY_USER | Role.ADMINISTRATOR:
            declared["openapi_extra"] = {"security": [{"apiToken": []}]}
        case Role.WEBHOOK_TOKEN if not token_in_path:
            declared["openapi_extra"] = {"security": [{"webhookToken": []}]}
    return declared


def error_response(condition: str, *reasons: ReasonCode) -> dict[str, Any]:
    """Return an error response declaration; the description names the reasons returned."""
    description = condition if condition.endswith(".") else f"{condition}."
    if reasons:
        names = ", ".join(f"`{reason.value}`" for reason in sorted(reasons))
        description = f"{description} Reasons: {names}."
    return {"model": ErrorResponse, "description": description}


MAX_CURSOR: Final = 512
LIMIT_TEXT: Final = (
    f"The number of items in a page; 1 to {MAX_PAGE_SIZE}, default {DEFAULT_PAGE_SIZE}."
)
CURSOR_TEXT: Final = (
    f"The `next_cursor` of the previous page; an opaque value, at most {MAX_CURSOR} characters."
)
UNAUTHORIZED: Final = error_response("Invalid token, or a missing token on a read")
FORBIDDEN_NOT_ADMINISTRATOR: Final = error_response("The token's user is not an administrator")
BAD_CURSOR: Final = error_response("Invalid cursor")
UNPROCESSABLE: Final = error_response("A parameter or body outside its bounds")
PageLimit = Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE, description=LIMIT_TEXT)]

MUTATING_METHODS: Final = frozenset({"POST", "PUT", "PATCH", "DELETE"})
NO_BEARER_TOKEN: Final = "the request carries no bearer token"
SETUP_REQUIRED: Final = "no administrator exists yet and setup is required"
ANONYMOUS_LIMIT: Final = (
    "the request has a missing or invalid token and the address's anonymous request bucket is "
    "empty (`Retry-After` gives the seconds)"
)
BODY_TOO_LARGE: Final = f"the request body is over {MAX_BODY_BYTES // 1024} KiB"
REQUEST_TOO_LARGE: Final = error_response(BODY_TOO_LARGE[0].upper() + BODY_TOO_LARGE[1:])
SETUP_EXEMPT: Final = frozenset({HEALTH_PATH, READY_PATH})


def _extended(existing: dict[str, Any] | None, condition: str) -> dict[str, Any]:
    """Add a condition to a declared error response, or declare one that has none yet."""
    if existing is None:
        return error_response(condition[0].upper() + condition[1:])
    description: str = existing["description"]
    if condition in description:
        return existing
    head, separator, tail = description.partition(" Reasons: ")
    return {
        **existing,
        "description": f"{head.removesuffix('.')}, or {condition}.{separator}{tail}",
    }


def _takes_body(path: str, endpoint: Callable[..., Any], methods: list[str]) -> bool:
    return APIRoute(path, endpoint, methods=methods, response_model=None).body_field is not None


class ApiRouter(APIRouter):
    """A router that declares the responses each operation can return by its kind.

    A token route gains 429 for an anonymous request, and 403 when it mutates, for a request with
    no bearer token. An operation with a request body gains 413. Every operation except the probes
    and webhook calls gains 503 for the time before the first administrator exists.
    """

    def add_api_route(
        self, path: str, endpoint: Callable[..., Any], *args: Any, **kwargs: Any
    ) -> None:
        methods = sorted(kwargs.get("methods") or ["GET"])
        full_path = f"{self.prefix}{path}"
        security = (kwargs.get("openapi_extra") or {}).get("security") or []
        token_route = {"apiToken": []} in security
        declared: dict[int | str, dict[str, Any]] = dict(kwargs.get("responses") or {})
        if token_route and MUTATING_METHODS.intersection(methods):
            declared[403] = _extended(declared.get(403), NO_BEARER_TOKEN)
        if _takes_body(full_path, endpoint, methods):
            declared[413] = _extended(declared.get(413), BODY_TOO_LARGE)
        if token_route:
            declared[429] = _extended(declared.get(429), ANONYMOUS_LIMIT)
        if full_path not in SETUP_EXEMPT and not full_path.startswith(HOOKS_PATH):
            declared[503] = _extended(declared.get(503), SETUP_REQUIRED)
        kwargs["responses"] = declared
        super().add_api_route(path, endpoint, *args, **kwargs)
