"""The product's error classes: the base class and the errors the services raise on purpose."""

from enum import StrEnum
from typing import ClassVar, Final, Self

SELF_PROTECTED_REASON: Final = "self_protected"
SELF_IDENTITY_INCOMPLETE_REASON: Final = "self_identity_incomplete"
_INSTANCE_PAGE: Final = "Administration > Instance"
_UNKNOWN_REMEDY: Final = "If this lasts, add the local Docker socket as an environment."


class Category(StrEnum):
    """What a product error says about the request; the web layer answers each with a status."""

    INVALID = "invalid"
    DENIED = "denied"
    MISSING = "missing"
    CONFLICT = "conflict"
    PROTECTED = "protected"
    GONE = "gone"
    REFUSED = "refused"
    UNAVAILABLE = "unavailable"
    LIMITED = "limited"


class ProductError(Exception):
    """Base for errors raised on purpose.

    An error without a category is a fault when it reaches a route: it is logged and answered
    with a 500, and its text is not shown. A category makes the text visible to the caller, except
    for denied and missing ones.
    """

    category: ClassVar[Category | None] = None


class ValidationFailed(ProductError):
    """Raised when input is unacceptable; fields maps a field name to a message for the user."""

    category = Category.INVALID

    def __init__(self, fields: dict[str, str]) -> None:
        super().__init__("; ".join(fields.values()))
        self.fields = fields


class InvalidCredentials(ProductError):
    """Raised when a login fails; the message never says which half was wrong."""

    def __init__(self) -> None:
        super().__init__("Invalid username or password.")


class LockedOut(ProductError):
    """Raised when failures have locked a username or address out."""

    category = Category.LIMITED

    def __init__(self, retry_after: int) -> None:
        super().__init__("Too many failed attempts. Try again later.")
        self.retry_after = retry_after


class SetupClosed(ProductError):
    """Raised when bootstrap is attempted after an administrator exists."""


class SetupTokenRejected(ProductError):
    """Raised when the setup token is missing or wrong."""


class PermissionDenied(ProductError):
    """Raised when the caller's role does not allow the operation."""

    category = Category.DENIED


class NotFound(ProductError):
    """Base for errors the web layer answers with 404."""

    category = Category.MISSING


class UserNotFound(NotFound):
    """Raised when the named user does not exist."""


class ResourceNotFound(NotFound):
    """Raised for an object the caller may not see and for one that does not exist alike.

    The two must stay indistinguishable: telling them apart confirms the object exists.
    """


class TeamNotFound(NotFound):
    """Raised when a team does not exist or the caller has no standing to know of it."""


class TokenNotFound(NotFound):
    """Raised when a token does not exist or belongs to someone the caller may not manage."""


class ResourceControlNotFound(NotFound):
    """Raised when an object has no resource control to change or remove."""


class LastAdministratorError(ProductError):
    """Raised when an operation would leave the instance with no administrator able to sign in."""

    category = Category.CONFLICT


class UserHasActivity(ProductError):
    """Raised when a user with recorded activity is deleted; the user can only be disabled."""

    category = Category.CONFLICT


class SelfProtected(ProductError):
    """Raised when an action would take down the container dockmin runs in, or what it runs on."""

    category = Category.PROTECTED
    reason = SELF_PROTECTED_REASON

    @classmethod
    def container(cls) -> Self:
        """Return the refusal for a stop, restart, kill, pause, recreate, removal or detach."""
        return cls(
            "This is the container dockmin runs in. It cannot be stopped, restarted, recreated "
            f"or removed from dockmin; restart it from {_INSTANCE_PAGE}."
        )

    @classmethod
    def detach(cls) -> Self:
        """Return the refusal for detaching the container dockmin runs in from a network."""
        return cls(
            "This is the container dockmin runs in. It cannot be detached from a network "
            "from dockmin, because dockmin could lose its own connection."
        )

    @classmethod
    def terminal(cls) -> Self:
        """Return the refusal for a terminal in the container dockmin runs in."""
        return cls(
            "This is the container dockmin runs in. A terminal cannot be opened in it from dockmin."
        )

    @classmethod
    def volume(cls, name: str) -> Self:
        """Return the refusal for a volume the container dockmin runs in has mounted."""
        return cls(
            f"The volume {name} is mounted in the container dockmin runs in. "
            "It cannot be removed from dockmin."
        )

    @classmethod
    def export(cls, name: str) -> Self:
        """Return the refusal for exporting a volume the container dockmin runs in has mounted."""
        return cls(
            f"The volume {name} is mounted in the container dockmin runs in. "
            "It cannot be exported from dockmin."
        )

    @classmethod
    def export_unverified(cls) -> Self:
        """Return the refusal for an export while dockmin's own mounts on the host are unknown."""
        return cls(
            "dockmin cannot establish which volumes its own container mounts on this host, so "
            "no volume here can be exported until it can."
        )

    @classmethod
    def files(cls) -> Self:
        """Return the refusal for browsing the files of a container that shares dockmin's mounts."""
        return cls(
            "This is the container dockmin runs in, it shares a volume or path with it, or "
            "dockmin cannot establish what its own container mounts. Its files cannot be "
            "browsed or downloaded from dockmin."
        )

    @classmethod
    def import_target(cls) -> Self:
        """Return the refusal for importing into a path dockmin's own container mounts."""
        return cls(
            "The volume's device option names a path that the container dockmin runs in has "
            "mounted, or dockmin cannot establish which paths it mounts. "
            "Data cannot be imported into it from dockmin."
        )

    @classmethod
    def node(cls) -> Self:
        """Return the refusal for draining the Swarm node that runs dockmin's container."""
        return cls(
            "This node runs the container dockmin runs in. It cannot be drained from dockmin, "
            f"because the container would be stopped; restart dockmin from {_INSTANCE_PAGE} "
            "after moving it."
        )

    @classmethod
    def node_placement(cls) -> Self:
        """Return the refusal for a node change that breaks a constraint of dockmin's service."""
        return cls(
            "This node runs the container dockmin runs in. The change would break a placement "
            "constraint of its service and stop the container. Change the constraint with the "
            "Docker command line first."
        )

    @classmethod
    def node_unverified(cls) -> Self:
        """Return the refusal for a node change while dockmin's own service cannot be read."""
        return cls(
            "dockmin runs on this node and could not read its own service, so it cannot tell "
            "whether the change would stop its container. Nothing was changed. Try again shortly."
        )

    @classmethod
    def joins(cls) -> Self:
        """Return the refusal for joining the namespaces or volumes of dockmin's container."""
        return cls(
            "A container cannot join the process, IPC or network namespace of the container "
            "dockmin runs in, or inherit its volumes, from dockmin."
        )

    @classmethod
    def mount(cls, name: str) -> Self:
        """Return the refusal for mounting a volume that dockmin's container has mounted."""
        return cls(
            f"The volume {name} is mounted in the container dockmin runs in. "
            "It cannot be mounted in another container from dockmin."
        )

    @classmethod
    def stack(cls, name: str) -> Self:
        """Return the refusal for a Compose stack that contains the container dockmin runs in."""
        return cls(
            f"The stack {name} contains the container dockmin runs in. It cannot be stopped, "
            f"removed or redeployed from dockmin; restart dockmin from {_INSTANCE_PAGE}."
        )

    @classmethod
    def export_stack(cls, name: str) -> Self:
        """Return the refusal for exporting a stack that contains the container dockmin runs in."""
        return cls(
            f"The stack {name} contains the container dockmin runs in. "
            "It cannot be exported from dockmin."
        )

    @classmethod
    def service(cls) -> Self:
        """Return the refusal for a Swarm service that runs the container dockmin runs in."""
        return cls(
            "This service runs the container dockmin runs in. It cannot be changed or removed "
            f"from dockmin; restart dockmin from {_INSTANCE_PAGE}."
        )


class SelfIdentityIncomplete(SelfProtected):
    """Raised while dockmin cannot tell whether a Swarm target is, or holds, its own."""

    reason = SELF_IDENTITY_INCOMPLETE_REASON

    @classmethod
    def service(cls) -> Self:
        """Return the refusal for a Swarm service that may run dockmin's container."""
        return cls(
            "dockmin cannot yet tell whether this is the service it runs as, so the service "
            f"cannot be changed or removed. {_UNKNOWN_REMEDY}"
        )

    @classmethod
    def stack(cls, name: str) -> Self:
        """Return the refusal for a Swarm stack that may hold the service dockmin runs as."""
        return cls(
            f"dockmin cannot yet tell whether the stack {name} contains the service it runs as, "
            f"so the stack cannot be changed, removed or exported. {_UNKNOWN_REMEDY}"
        )

    @classmethod
    def node(cls) -> Self:
        """Return the refusal for a change to a Swarm node that may run dockmin's container."""
        return cls(
            "dockmin cannot yet tell whether it runs on this node, so the node cannot be "
            f"drained or removed, and its role and labels cannot be changed. {_UNKNOWN_REMEDY}"
        )


class RedirectRequired(Exception):
    """Raised by a dependency to answer the request with a redirect instead of running the route."""

    def __init__(self, location: str) -> None:
        super().__init__(location)
        self.location = location
