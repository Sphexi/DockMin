"""Guard: an Engine client needs an environment pass, and few modules may issue one."""

import ast
import copy
import inspect
import pickle
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from app.auth.errors import PermissionDenied
from app.auth.principal import Principal
from app.services.environment_pass import EnvironmentPass
from app.services.object_inspector import EngineObjectInspector, HostClients
from app.subsystems.base import OwnerGate
from tests.environment_passes import passed

APP_DIR = Path(__file__).resolve().parent.parent / "app"
DEFINITION = "services/environment_pass.py"
CHECKS = {"services/authorisation.py", "subsystems/base.py"}
SYSTEM_WORK = {
    "services/container_recovery.py",
    "services/self_identity_probe.py",
    "services/self_update.py",
    "subsystems/engine_events.py",
}
CONNECTOR_CALL = "connector.client("
CONNECTOR_CALLERS = {"services/environment_snapshots.py", "services/object_inspector.py"}
FIRST = 1
SECOND = 2
STANDARD = Principal(2, "standard-user", "standard")


def names_in(source: str) -> set[str]:
    """Return every name the source imports, reads or reaches as an attribute."""
    found: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        match node:
            case ast.ImportFrom(names=aliases) | ast.Import(names=aliases):
                found |= {alias.name.rpartition(".")[2] for alias in aliases}
            case ast.Name(id=name) | ast.Attribute(attr=name):
                found.add(name)
    return found


def called_in(source: str) -> set[str]:
    """Return the bare or final name of every call in the source."""
    calls = [node.func for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Call)]
    return {f.id for f in calls if isinstance(f, ast.Name)} | {
        f.attr for f in calls if isinstance(f, ast.Attribute)
    }


SOURCES = {
    path.relative_to(APP_DIR).as_posix(): path.read_text(encoding="utf-8")
    for path in APP_DIR.rglob("*.py")
}


def users_of(name: str) -> set[str]:
    """Return the modules that use a name; the one that defines it does not count."""
    return {module for module, source in SOURCES.items() if name in names_in(source)}


@pytest.mark.parametrize(
    "source",
    [
        "from app.services.environment_pass import checked_pass",
        "from app.services.environment_pass import checked_pass as issue",
        "from app.services import environment_pass\nenvironment_pass.checked_pass(1)",
    ],
)
def test_the_guard_sees_every_way_of_reaching_an_issuer(source: str) -> None:
    assert "checked_pass" in names_in(source)


def test_only_the_access_checks_issue_a_pass_for_a_caller() -> None:
    assert users_of("checked_pass") == CHECKS


def test_only_the_listed_modules_issue_a_pass_for_system_work() -> None:
    assert users_of("system_pass") == SYSTEM_WORK


def test_no_module_constructs_a_pass_or_reaches_the_key_itself() -> None:
    constructing = {m for m, source in SOURCES.items() if "EnvironmentPass" in called_in(source)}
    reaching = {m for m, source in SOURCES.items() if "environment_pass._KEY" in source}

    assert constructing == {DEFINITION}
    assert reaching == set()


def test_only_the_host_lookup_and_the_snapshots_ask_the_connector_for_a_client() -> None:
    callers = {module for module, source in SOURCES.items() if CONNECTOR_CALL in source}

    assert callers == CONNECTOR_CALLERS


def test_the_host_lookup_hands_out_a_client_by_one_method_that_takes_a_pass() -> None:
    giving = {
        name: list(inspect.signature(member).parameters.values())[1].annotation
        for name, member in inspect.getmembers(HostClients, inspect.iscoroutinefunction)
        if name != "environment"
    }

    assert giving == {"client": EnvironmentPass}


def test_every_read_of_the_inspector_takes_a_pass() -> None:
    reads = {
        name: list(inspect.signature(member).parameters.values())[1].annotation
        for name, member in inspect.getmembers(EngineObjectInspector, inspect.iscoroutinefunction)
    }

    assert set(reads.values()) == {EnvironmentPass}


def test_a_pass_cannot_be_constructed_without_the_key() -> None:
    with pytest.raises(TypeError):
        EnvironmentPass(FIRST, object())


class Connector:
    async def client(self, environment: Any, stored: Any) -> Any:
        return f"client of {environment.id}"


class Rows:
    async def get(self, environment_id: int) -> Any:
        return SimpleNamespace(id=environment_id, status="reachable")


def host_clients() -> HostClients:
    return HostClients(
        environments=cast(Any, Rows()), tls=cast(Any, Rows()), connector=cast(Any, Connector())
    )


async def test_a_pass_opens_only_the_environment_it_names() -> None:
    hosts = host_clients()

    opened: list[Any] = [await hosts.client(passed(FIRST)), await hosts.client(passed(SECOND))]

    assert opened == ["client of 1", "client of 2"]


@pytest.mark.parametrize("bare", [FIRST, passed(FIRST) + 1, int(passed(FIRST))])
async def test_a_plain_id_opens_no_client_even_when_it_was_derived_from_a_pass(bare: int) -> None:
    with pytest.raises(TypeError):
        await host_clients().client(cast(Any, bare))


def test_a_rule_owner_checked_on_one_environment_has_no_pass_for_another() -> None:
    async def current() -> bool:
        return True

    gate = OwnerGate(STANDARD, None, current, environment=passed(FIRST))

    assert gate.environment_pass(FIRST) == FIRST
    with pytest.raises(PermissionDenied):
        gate.environment_pass(SECOND)


def test_a_copied_pass_stays_one_and_a_pickled_one_becomes_a_plain_id() -> None:
    original = passed(FIRST)

    restored = pickle.loads(pickle.dumps(original))

    assert copy.copy(original) is original
    assert (type(restored), restored) == (int, FIRST)
