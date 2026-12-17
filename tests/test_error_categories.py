"""Every product error says what it means for the request, or is known never to reach a route."""

import importlib
import pkgutil

import app
from app.auth.errors import ProductError

# Job results, errors converted where they are caught, sign-in refusals with their own pages and
# the refusals of an automated update.
NEVER_LEFT_TO_THE_SHARED_ANSWER = {
    "_Refusal",
    "AuthenticationRequired",
    "ContainerExportIncomplete",
    "ContainerFileIncomplete",
    "CredentialMismatch",
    "CredentialUnavailable",
    "Deferred",
    "ExportFormatError",
    "ExportIncomplete",
    "ImagePullFailed",
    "ImagePushFailed",
    "IntegrityMismatch",
    "InvalidCredentials",
    "InvalidTicket",
    "MountNotEmpty",
    "PrivateAddress",
    "RevealRefused",
    "SealError",
    "ServiceUpdateFailed",
    "SetupClosed",
    "SetupTokenRejected",
    "StackExportIncomplete",
    "UnlockAttemptsExhausted",
    "UnlockFailed",
}


def subclasses(kind: type[ProductError]) -> set[type[ProductError]]:
    direct = set(kind.__subclasses__())
    return direct.union(*(subclasses(child) for child in direct))


def all_product_errors() -> set[type[ProductError]]:
    for module in pkgutil.walk_packages(app.__path__, "app."):
        if not module.name.endswith("__main__"):
            importlib.import_module(module.name)
    return {kind for kind in subclasses(ProductError) if kind.__module__.startswith("app.")}


def names_without_category(kinds: set[type[ProductError]]) -> set[str]:
    return {kind.__name__ for kind in kinds if kind.category is None}


def test_an_error_without_a_category_is_a_named_exception() -> None:
    errors = all_product_errors()

    uncategorised = names_without_category(errors)

    assert uncategorised == NEVER_LEFT_TO_THE_SHARED_ANSWER
