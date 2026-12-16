"""Inbound webhook calls: a token in the path or in the Authorization header starts one run."""

from http import HTTPStatus
from typing import Annotated, Any, Final, Literal

from fastapi import Depends, HTTPException, Path, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from app.api.openapi_metadata import (
    REQUEST_TOO_LARGE,
    ApiRouter,
    ReasonCode,
    Role,
    error_response,
    operation,
)
from app.auth.bearer import bearer_credentials
from app.auth.dependencies import remote_address
from app.db.engine import Session, get_session
from app.paths import HOOKS_PATH
from app.runtime import runtime_of
from app.services.webhooks import CallResult, Outcome, WebhookService
from app.tls import served_over_tls
from app.wiring.automation import build_webhook_service

router = ApiRouter(prefix=HOOKS_PATH, tags=["hooks"])

NO_STORE: Final = {"Cache-Control": "no-store"}
_REFUSALS: Final = {
    Outcome.USE_HTTPS: HTTPStatus.BAD_REQUEST,
    Outcome.QUERY_NOT_SUPPORTED: HTTPStatus.BAD_REQUEST,
    Outcome.NOT_ACCEPTING: HTTPStatus.CONFLICT,
}


class WebhookAnswer(BaseModel):
    """The answer to an accepted call."""

    status: Literal["accepted", "already_pending"] = Field(
        description="`accepted` when the call armed the webhook's run; `already_pending` when a "
        "call was already waiting and this one joined it."
    )


_USE_REASONS: Final = (ReasonCode.USE_HTTPS, ReasonCode.QUERY_NOT_SUPPORTED)
_NOT_ACCEPTING: Final = (
    ReasonCode.AUTO_DISABLED,
    ReasonCode.DISABLED,
    ReasonCode.PAUSED,
    ReasonCode.SUBSYSTEM_DISABLED,
    ReasonCode.UNAVAILABLE,
)
_CALL_RESPONSES: Final[dict[int | str, dict[str, Any]]] = {
    202: {
        "model": WebhookAnswer,
        "description": "The call was accepted or joined a waiting call.",
    },
    400: error_response(
        "The call arrived over plain HTTP while the instance has a certificate, or the URL has a "
        "query string; refused before the token is looked up",
        *_USE_REASONS,
    ),
    404: error_response(
        "The token is malformed, unknown, wrong, revoked or rotated out, or is an API token; the "
        "webhook is deleted; or its owner is disabled or missing. The answer is the same as for an "
        "unknown /api path"
    ),
    409: error_response("A valid token on a webhook that is not accepting calls", *_NOT_ACCEPTING),
    413: REQUEST_TOO_LARGE,
    429: error_response(
        "The webhook's call limit or the per-address limit is reached; `Retry-After` gives the "
        "seconds"
    ),
}
_CALL_BEHAVIOUR: Final = (
    " No body, query string or parameter is read, and no cookie is read or set. The answer "
    "carries `Cache-Control: no-store`, except 404."
)


def _service(request: Request, db: Session) -> WebhookService:
    state = runtime_of(request)
    return build_webhook_service(
        db,
        state.auth,
        state.scheduler,
        limiter=state.webhook_limiter,
        tls_enabled=state.settings.tls_enabled,
    )


def _answer(result: CallResult) -> Response:
    outcome = result.outcome
    if outcome in (Outcome.ACCEPTED, Outcome.ALREADY_PENDING):
        return JSONResponse({"status": outcome.value}, status_code=202, headers=NO_STORE)
    if outcome is Outcome.NOT_FOUND:
        # No extra header: this answer must equal the one for an unknown /api path.
        raise HTTPException(status_code=404)
    if outcome is Outcome.RATE_LIMITED:
        raise HTTPException(
            status_code=429, headers={**NO_STORE, "Retry-After": str(result.retry_after)}
        )
    status = _REFUSALS[outcome]
    reason = result.reason or outcome.value
    error = {"status": status.value, "message": status.phrase, "reason": reason}
    return JSONResponse({"error": error}, status_code=status.value, headers=NO_STORE)


async def _call(request: Request, db: Session, presented: str | None) -> Response:
    over_tls = served_over_tls(request) or request.url.scheme == "https"
    result = await _service(request, db).call(
        presented,
        address=remote_address(request),
        over_tls=over_tls,
        has_query=bool(request.scope.get("query_string")),
    )
    return _answer(result)


@router.post(
    "/{token}",
    include_in_schema=True,
    status_code=202,
    **operation(
        Role.WEBHOOK_TOKEN,
        "Call a webhook by path",
        "Arm the webhook's run. The token is the last path segment." + _CALL_BEHAVIOUR,
        token_in_path=True,
    ),
    responses=_CALL_RESPONSES,
)
async def call_by_path(
    token: Annotated[str, Path(description="The webhook token.")],
    request: Request,
    db: Annotated[Session, Depends(get_session)],
) -> Response:
    return await _call(request, db, token)


@router.post(
    "",
    include_in_schema=True,
    status_code=202,
    **operation(
        Role.WEBHOOK_TOKEN,
        "Call a webhook by header",
        "Arm the webhook's run. The token is the bearer credential." + _CALL_BEHAVIOUR,
    ),
    responses=_CALL_RESPONSES,
)
async def call_by_header(
    request: Request, db: Annotated[Session, Depends(get_session)]
) -> Response:
    return await _call(request, db, bearer_credentials(request))
