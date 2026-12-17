"""Input grammars, fixed refusal wording and the fetched snapshot of a Git source."""

import ipaddress
import re
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Final, Literal, Self

from app.auth.errors import Category, ProductError, ValidationFailed
from app.netcheck import HIDDEN_CATEGORIES
from app.netpolicy import literal_host_refusal
from app.services.stack_document import CompanionFile

type RefKind = Literal["branch", "tag", "commit"]

REF_KINDS: Final[tuple[RefKind, ...]] = ("branch", "tag", "commit")
MAX_URL: Final = 400
MAX_REF: Final = 255
MAX_PATH: Final = 256
MAX_PATH_SEGMENTS: Final = 16
MAX_USERNAME: Final = 256
MAX_TOKEN: Final = 1024
MIN_TOKEN: Final = 8
COMMIT_ID_LENGTH: Final = 40

URL_FIELD: Final = "repository_url"
REF_KIND_FIELD: Final = "ref_kind"
REF_FIELD: Final = "ref"
PATH_FIELD: Final = "compose_path"
USERNAME_FIELD: Final = "username"
TOKEN_FIELD: Final = "token"

URL_NOT_HTTPS: Final = "Use an address that starts with https://."
URL_INVALID: Final = (
    "Enter the address as https://host/path: printable ASCII without spaces, a query or a fragment."
)
URL_USERINFO: Final = "Leave the user name and token out of the address."
URL_HOST: Final = "Enter a valid host name or IP address."
URL_PORT: Final = "Enter a port from 1 to 65535."
URL_PATH: Final = "Name the repository in the path, without empty, . or .. segments."
URL_TOO_LONG: Final = f"Use at most {MAX_URL} characters."
REF_KIND_INVALID: Final = "Choose branch, tag or commit."
REF_INVALID: Final = (
    "Use letters, digits, periods, underscores, hyphens and slashes, up to 255 characters, "
    "in a form Git accepts as a branch or tag name."
)
COMMIT_INVALID: Final = "Enter the full 40-character commit id."
PATH_INVALID: Final = (
    "Use up to 16 segments of letters, digits, periods, underscores and hyphens, "
    "without . or .. segments, up to 256 characters."
)
USERNAME_INVALID: Final = (
    "The user name is 1 to 256 characters, without a colon or control characters."
)
TOKEN_INVALID: Final = "The token is 8 to 1024 printable characters without spaces."

GIT_MESSAGES: Final[Mapping[str, str]] = {
    "git_not_https": "The repository address must start with https://.",
    "git_userinfo_refused": "The repository address may not contain a user name or token.",
    "git_address_refused": "The repository address is not one this instance may contact.",
    "git_timeout": "The repository did not answer in time.",
    "git_tls": "The repository's certificate was not accepted.",
    "git_network": "The repository could not be reached.",
    "git_status": "The repository answered with an unexpected status.",
    "git_auth_failed": "The repository refused the credentials, or none were accepted.",
    "git_repository_not_found": "The repository was not found at that address.",
    "git_too_many_redirects": "The repository redirected too many times.",
    "git_redirect_refused": "The repository redirected to an address that is not allowed.",
    "git_protocol_unsupported": "The address does not serve Git over smart HTTP.",
    "git_object_format_unsupported": "Only SHA-1 repositories are supported.",
    "git_ref_not_found": "The branch or tag was not found in the repository.",
    "git_path_not_found": "The path was not found in the repository.",
    "git_not_a_file": "The path names a directory, not a file.",
    "git_symlink_refused": "The path is a symbolic link, which is not followed.",
    "git_submodule_refused": "The path is a submodule, which is not followed.",
    "git_lfs_refused": "The file is stored in Git LFS, which is not supported.",
    "git_file_too_large": "The file is larger than the limit.",
    "git_too_large": "The repository content is larger than the limit.",
    "git_invalid_response": "The repository sent a response that could not be read.",
    "git_remote_error": "The repository reported an error.",
    "git_busy": "Too many repository fetches are running. Try again shortly.",
    "git_managed": "The stack's files come from its repository and cannot be edited here.",
    "git_file_conflict": "A file in the repository has the same name as a local file.",
    "git_commit_not_fetchable": "The repository will not serve that commit, or does not have it.",
    "commit_pinned": "The stack is pinned to a commit, so it does not move.",
}

_HEX: Final = re.compile(r"[0-9A-Fa-f]{40}")
_REF: Final = re.compile(rf"[A-Za-z0-9._/-]{{1,{MAX_REF}}}")
_PATH_SEGMENT: Final = re.compile(r"[A-Za-z0-9._-]+")
_HOST_LABEL: Final = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")
_PERCENT_DOT: Final = re.compile(r"%2e", re.IGNORECASE)
_URL_SCHEME: Final = "https://"
_MAX_HOST: Final = 253
_MAX_PORT: Final = 65535


class GitSourceUnavailable(ProductError):
    """A fetch from a Git source failed; `code` is one of `GIT_MESSAGES`."""

    category = Category.REFUSED

    def __init__(self, code: str) -> None:
        super().__init__(GIT_MESSAGES.get(code, code))
        self.code = code


class _Refused(ValueError):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True, slots=True)
class _Address:
    host: str
    port: str
    path: str

    def origin(self) -> str:
        return f"{_URL_SCHEME}{self.host}{self.port}"


def _split(text: str) -> _Address:
    if not 1 <= len(text) <= MAX_URL:
        raise _Refused(URL_TOO_LONG if text else URL_INVALID)
    if not all(0x21 <= ord(char) <= 0x7E for char in text) or "\\" in text:
        raise _Refused(URL_INVALID)
    if text[: len(_URL_SCHEME)].lower() != _URL_SCHEME:
        raise _Refused(URL_NOT_HTTPS)
    if "?" in text or "#" in text:
        raise _Refused(URL_INVALID)
    rest = text[len(_URL_SCHEME) :]
    authority, slash, tail = rest.partition("/")
    if "@" in authority:
        raise _Refused(URL_USERINFO)
    host, port = _split_authority(authority)
    path = slash + tail
    _check_path(path)
    return _Address(host=host, port=port, path=path)


def _split_authority(authority: str) -> tuple[str, str]:
    if authority.startswith("["):
        host, bracket, after = authority[1:].partition("]")
        if not bracket or (after and not after.startswith(":")):
            raise _Refused(URL_HOST)
        try:
            address = ipaddress.IPv6Address(host)
        except ValueError:
            raise _Refused(URL_HOST) from None
        return f"[{address.compressed}]", _port(after[1:]) if after else ""
    host, colon, number = authority.partition(":")
    port = _port(number) if colon else ""
    host = host.lower()
    if not host or len(host) > _MAX_HOST:
        raise _Refused(URL_HOST)
    if any(_HOST_LABEL.fullmatch(label) is None for label in host.split(".")):
        raise _Refused(URL_HOST)
    return host, port


def _port(number: str) -> str:
    if not number.isascii() or not number.isdigit() or not 1 <= int(number) <= _MAX_PORT:
        raise _Refused(URL_PORT)
    return f":{int(number)}"


def _check_path(path: str) -> None:
    segments = path.split("/")[1:]
    if segments and segments[-1] == "":
        segments.pop()
    if not segments:
        raise _Refused(URL_PATH)
    for segment in segments:
        folded = _PERCENT_DOT.sub(".", segment)
        if not segment or folded in {".", ".."}:
            raise _Refused(URL_PATH)


def parse_repository_url(text: str) -> str:
    """Return the repository address with its scheme and host lower-cased; ValidationFailed."""
    try:
        address = _split(text.strip())
    except _Refused as refused:
        raise ValidationFailed({URL_FIELD: refused.message}) from None
    refusal = literal_host_refusal(address.host)
    if refusal is not None:
        raise ValidationFailed({URL_FIELD: refusal})
    return address.origin() + address.path


def repository_origin(url: str) -> str:
    """Return `https://host[:port]` of a stored repository address."""
    return _split(url.strip()).origin()


def parse_ref_kind(text: str) -> RefKind:
    """Return the ref kind named by the text; ValidationFailed otherwise."""
    for kind in REF_KINDS:
        if text.strip() == kind:
            return kind
    raise ValidationFailed({REF_KIND_FIELD: REF_KIND_INVALID})


def parse_ref(kind: RefKind, text: str) -> str:
    """Return the ref to store: a full commit id lower-cased, a branch or tag name as entered."""
    entered = text.strip()
    if kind == "commit":
        if _HEX.fullmatch(entered) is None:
            raise ValidationFailed({REF_FIELD: COMMIT_INVALID})
        return entered.lower()
    if not _valid_ref_name(entered):
        raise ValidationFailed({REF_FIELD: REF_INVALID})
    return entered


def _valid_ref_name(name: str) -> bool:
    if _REF.fullmatch(name) is None:
        return False
    if ".." in name or "//" in name or name[0] in "-/" or name[-1] in "/.":
        return False
    return not any(part.startswith(".") or part.endswith(".lock") for part in name.split("/"))


def parse_compose_path(text: str) -> str:
    """Return the path of the Compose file within the repository; ValidationFailed otherwise."""
    entered = text.strip()
    segments = entered.split("/")
    if (
        not 1 <= len(entered) <= MAX_PATH
        or len(segments) > MAX_PATH_SEGMENTS
        or any(
            _PATH_SEGMENT.fullmatch(segment) is None or segment in {".", ".."}
            for segment in segments
        )
    ):
        raise ValidationFailed({PATH_FIELD: PATH_INVALID})
    return entered


def parse_username(text: str) -> str | None:
    """Return the user name, or None when the field is blank."""
    entered = text.strip()
    if not entered:
        return None
    if (
        len(entered) > MAX_USERNAME
        or ":" in entered
        or any(unicodedata.category(char) in HIDDEN_CATEGORIES for char in entered)
    ):
        raise ValidationFailed({USERNAME_FIELD: USERNAME_INVALID})
    return entered


def parse_token(text: str) -> str | None:
    """Return the token, or None when the field is blank."""
    entered = text.strip()
    if not entered:
        return None
    printable = all(0x21 <= ord(char) <= 0x7E for char in entered)
    if not MIN_TOKEN <= len(entered) <= MAX_TOKEN or not printable:
        raise ValidationFailed({TOKEN_FIELD: TOKEN_INVALID})
    return entered


@dataclass(frozen=True, slots=True)
class GitSourceForm:
    """The validated fields of a Git source; a blank token or user name is None."""

    repository_url: str
    ref_kind: RefKind
    ref: str
    compose_path: str
    username: str | None = None
    token: str | None = field(default=None, repr=False)

    @classmethod
    def parse(
        cls,
        *,
        repository_url: str,
        ref_kind: str,
        ref: str,
        compose_path: str,
        username: str = "",
        token: str = "",
    ) -> Self:
        """Validate every field and raise one ValidationFailed carrying each refusal."""
        problems: dict[str, str] = {}
        url = _collect(problems, parse_repository_url, repository_url)
        kind = _collect(problems, parse_ref_kind, ref_kind)
        stored_ref = None if kind is None else _collect(problems, _ref_of(kind), ref)
        path = _collect(problems, parse_compose_path, compose_path)
        user = _collect(problems, parse_username, username)
        secret = _collect(problems, parse_token, token)
        if problems or url is None or kind is None or stored_ref is None or path is None:
            raise ValidationFailed(problems)
        return cls(
            repository_url=url,
            ref_kind=kind,
            ref=stored_ref,
            compose_path=path,
            username=user,
            token=secret,
        )


def _ref_of(kind: RefKind) -> Callable[[str], str]:
    def parse(text: str) -> str:
        return parse_ref(kind, text)

    return parse


def _collect[T](problems: dict[str, str], parse: Callable[[str], T], text: str) -> T | None:
    try:
        return parse(text)
    except ValidationFailed as refused:
        problems.update(refused.fields)
        return None


@dataclass(frozen=True, slots=True)
class Snapshot:
    """The commit a source was read at, with the Compose text and plain companion files.

    `source_updated_at` is the stored source's `updated_at` when it was read, for a caller that
    applies the snapshot later and must refuse it if the source has been edited since.
    """

    commit: str
    compose_text: str = field(repr=False)
    files: tuple[CompanionFile, ...] = ()
    source_updated_at: str | None = None
