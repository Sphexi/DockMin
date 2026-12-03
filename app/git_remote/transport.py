"""HTTPS exchanges with a Git server under the address policy, bounded in size and time."""

import asyncio
import base64
import ssl
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import TracebackType
from typing import Final, Self
from urllib.parse import parse_qs, urldefrag, urljoin, urlsplit, urlunsplit

import httpx

from app.git_remote.errors import GitFailure
from app.git_remote.spec import GitSourceSpec
from app.net_transport import AddressRefused, policy_transport

USER_AGENT: Final = "git/dockmin"
MAX_REDIRECTS: Final = 3
MAX_URL_CHARS: Final = 2048
DEFAULT_USER: Final = "git"
_REDIRECT_STATUSES: Final = frozenset({301, 302, 303, 307, 308})
_CAUSE_DEPTH: Final = 6
_HTTPS_PORT: Final = 443

type TransportFactory = Callable[[], httpx.AsyncBaseTransport]
type Origin = tuple[str, int]


@dataclass(frozen=True, slots=True)
class Reply:
    url: str
    content_type: str
    body: bytes


def _repository_base(discovery_url: str) -> str:
    parts = urlsplit(discovery_url)
    path = parts.path.removesuffix("/info/refs").rstrip("/")
    return urlunsplit((parts.scheme, parts.netloc, path, "", ""))


def origin_of(url: str) -> Origin:
    """Return the lower-case host and port of an https URL."""
    parts = urlsplit(url)
    return (parts.hostname or "").lower(), parts.port or _HTTPS_PORT


def url_failure(url: str) -> GitFailure | None:
    """Return the failure for an address that is not https or carries user information."""
    if len(url) > MAX_URL_CHARS or url[:8].lower() != "https://":
        return GitFailure("git_not_https")
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError:
        return GitFailure("git_not_https")
    if not parts.hostname:
        return GitFailure("git_not_https")
    if "@" in parts.netloc or parts.username is not None or parts.password is not None:
        return GitFailure("git_userinfo_refused")
    return None


def basic_header(username: str | None, token: str | None) -> str | None:
    """Return the Authorization value for a stored credential, or None without a token."""
    if not token:
        return None
    raw = f"{username or DEFAULT_USER}:{token}".encode()
    return "Basic " + base64.b64encode(raw).decode("ascii")


def _is_tls_failure(error: BaseException) -> bool:
    cause: BaseException | None = error
    for _ in range(_CAUSE_DEPTH):
        if cause is None:
            return False
        if isinstance(cause, ssl.SSLError):
            return True
        cause = cause.__cause__ or cause.__context__
    return False


class GitHttp:
    """One fetch's HTTP session: redirects by hand, credentials only to the source's origin."""

    def __init__(
        self,
        spec: GitSourceSpec,
        *,
        trust: ssl.SSLContext,
        transport_factory: TransportFactory | None = None,
    ) -> None:
        if (failure := url_failure(spec.url)) is not None:
            raise failure
        self._origin = origin_of(spec.url)
        self._authorization = basic_header(spec.username, spec.token)
        self._base = spec.url.rstrip("/")
        self._trust = trust
        self._transport_factory = transport_factory
        self._client: httpx.AsyncClient | None = None

    @property
    def base_url(self) -> str:
        """Return the repository address, moved by any redirect discovery followed."""
        return self._base

    async def __aenter__(self) -> Self:
        factory = self._transport_factory
        transport = (
            factory()
            if factory is not None
            else policy_transport(
                verify=self._trust,
                limits=httpx.Limits(max_connections=2, max_keepalive_connections=1),
            )
        )
        self._client = httpx.AsyncClient(
            transport=transport, trust_env=False, follow_redirects=False
        )
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def discover(
        self,
        *,
        headers: Mapping[str, str],
        max_bytes: int,
        timeout: float,  # noqa: ASYNC109
    ) -> Reply:
        """GET the discovery document, following at most 3 redirects, and move the base to it."""
        suffix = "/info/refs?service=git-upload-pack"
        url = self._base + suffix
        for _ in range(MAX_REDIRECTS + 1):
            reply, location = await self._exchange(
                "GET", url, None, headers, max_bytes, timeout, follow=True
            )
            if reply is not None:
                self._base = _repository_base(reply.url)
                return reply
            url = self._redirect_target(url, location or "")
        raise GitFailure("git_too_many_redirects")

    async def post(
        self,
        body: bytes,
        *,
        headers: Mapping[str, str],
        max_bytes: int,
        timeout: float,  # noqa: ASYNC109
    ) -> Reply:
        """POST to the upload-pack service of the repository; a redirect is refused."""
        reply, _ = await self._exchange(
            "POST", self._base + "/git-upload-pack", body, headers, max_bytes, timeout, follow=False
        )
        assert reply is not None
        return reply

    def _redirect_target(self, current: str, location: str) -> str:
        if not location or len(location) > MAX_URL_CHARS:
            raise GitFailure("git_redirect_refused")
        target = str(urldefrag(urljoin(current, location)).url)
        if url_failure(target) is not None:
            raise GitFailure("git_redirect_refused")
        if self._authorization is not None and origin_of(target) != self._origin:
            raise GitFailure("git_redirect_refused")
        parts = urlsplit(target)
        service = parse_qs(parts.query).get("service")
        if not parts.path.endswith("/info/refs") or service != ["git-upload-pack"]:
            raise GitFailure("git_redirect_refused")
        return target

    async def _exchange(
        self,
        method: str,
        url: str,
        body: bytes | None,
        headers: Mapping[str, str],
        max_bytes: int,
        timeout: float,  # noqa: ASYNC109
        *,
        follow: bool,
    ) -> tuple[Reply | None, str | None]:
        assert self._client is not None
        sent = {**headers, "User-Agent": USER_AGENT, "Accept-Encoding": "identity"}
        if self._authorization is not None and origin_of(url) == self._origin:
            sent["Authorization"] = self._authorization
        try:
            async with asyncio.timeout(timeout):
                async with self._client.stream(
                    method, url, content=body, headers=sent, timeout=timeout
                ) as response:
                    if response.status_code in _REDIRECT_STATUSES:
                        if not follow:
                            raise GitFailure("git_redirect_refused")
                        return None, response.headers.get("location", "")
                    return await self._read(url, response, max_bytes), None
        except GitFailure:
            raise
        except TimeoutError:
            raise GitFailure("git_timeout") from None
        except AddressRefused:
            raise GitFailure("git_address_refused") from None
        except ssl.SSLError:
            raise GitFailure("git_tls") from None
        except (httpx.HTTPError, OSError) as error:
            raise GitFailure("git_tls" if _is_tls_failure(error) else "git_network") from None

    @staticmethod
    async def _read(url: str, response: httpx.Response, max_bytes: int) -> Reply:
        status = response.status_code
        if status in (401, 403):
            raise GitFailure("git_auth_failed")
        if status == 404:
            raise GitFailure("git_repository_not_found")
        if status != httpx.codes.OK:
            raise GitFailure("git_status")
        if response.headers.get("content-encoding", "").strip().lower() not in ("", "identity"):
            raise GitFailure("git_invalid_response")
        declared = response.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > max_bytes:
            raise GitFailure("git_too_large")
        body = bytearray()
        async for chunk in response.aiter_raw():
            body += chunk
            if len(body) > max_bytes:
                raise GitFailure("git_too_large")
        content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
        return Reply(url, content_type, bytes(body))
