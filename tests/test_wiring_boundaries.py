"""Guards on composition: who may build services, and which packages know the web framework."""

import ast
from collections.abc import Iterator
from functools import cache
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parent.parent / "app"
FRAMEWORKS = ("fastapi", "starlette")
FRAMEWORK_FREE = ("services", "subsystems", "scheduler", "docker_engine", "wiring")
SERVICE_SUFFIXES = ("Service", "Queries", "Actions", "Resolver", "Planner", "Validator")
REFUSALS = {"RestrictedService"}
EXEMPT = {
    # A change that outlives its request records the owner on a session it opens itself.
    "ResourceControlService": "services/",
    # Lives as long as the Engine runtime, not as long as one session.
    "EnvironmentSnapshotService": "services/engine_setup.py",
}

type Found = tuple[str, int]


@cache
def module(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"))


def parsed(*packages: str) -> Iterator[tuple[str, ast.Module]]:
    for package in packages:
        for path in sorted((APP / package).rglob("*.py")):
            name = path.relative_to(APP).as_posix()
            yield name, module(path)


def imported(tree: ast.Module) -> Iterator[tuple[str, int]]:
    for node in ast.walk(tree):
        match node:
            case ast.Import():
                yield from ((alias.name, node.lineno) for alias in node.names)
            case ast.ImportFrom(module=str(module)):
                yield module, node.lineno
                yield from ((f"{module}.{alias.name}", node.lineno) for alias in node.names)


def within(name: str, package: str) -> bool:
    return name == package or name.startswith(f"{package}.")


def framework_uses(tree: ast.Module) -> list[int]:
    """Return the lines that import the framework or read an application's state."""
    lines = {
        line
        for name, line in imported(tree)
        if any(within(name, framework) for framework in FRAMEWORKS)
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr == "state":
            owner = node.value
            called = owner.attr if isinstance(owner, ast.Attribute) else getattr(owner, "id", "")
            if called.strip("_") in ("app", "application"):
                lines.add(node.lineno)
    return sorted(lines)


def service_classes() -> dict[str, str]:
    return {
        node.name: name
        for name, tree in parsed("services")
        for node in tree.body
        if isinstance(node, ast.ClassDef)
        and node.name.endswith(SERVICE_SUFFIXES)
        and not node.decorator_list
        and node.name not in REFUSALS
    }


def built(tree: ast.Module, classes: dict[str, str]) -> Iterator[Found]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = node.func.id if isinstance(node.func, ast.Name) else None
            if name in classes:
                yield name, node.lineno


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        pytest.param("from fastapi import Request", [1], id="framework"),
        pytest.param("def f():\n    import starlette.applications\n", [2], id="inside-a-function"),
        pytest.param("x = self._app.state.settings", [1], id="held-application"),
        pytest.param("x = request.app.state", [1], id="request"),
        pytest.param("x = container.state", [], id="other-state"),
    ],
)
def test_the_framework_check_finds_imports_and_reads_of_application_state(
    source: str, expected: list[int]
) -> None:
    assert framework_uses(ast.parse(source)) == expected


def test_services_subsystems_and_builders_know_neither_the_framework_nor_application_state() -> (
    None
):
    offenders = [
        f"{name}:{line}"
        for name, tree in parsed(*FRAMEWORK_FREE)
        for line in framework_uses(tree)
        if not name.startswith("wiring/providers/")
    ]

    assert offenders == []


def test_nothing_below_the_composition_package_imports_it() -> None:
    offenders = [
        f"{name}:{line}"
        for name, tree in parsed("services", "scheduler", "docker_engine", "db", "auth")
        for module, line in imported(tree)
        if within(module, "app.wiring")
    ]

    assert offenders == []


def test_only_the_routes_use_the_providers_of_the_composition_package() -> None:
    offenders = {
        f"{name}:{line}"
        for name, tree in parsed(".")
        if not name.startswith(("web/", "api/", "wiring/providers/"))
        for module, line in imported(tree)
        if within(module, "app.wiring.providers")
    }

    assert offenders == set()


def test_services_are_built_only_by_the_composition_package_and_the_application_factory() -> None:
    classes = service_classes()
    offenders = [
        f"{name}:{line} builds {service}"
        for name, tree in parsed(".")
        if not name.startswith("wiring/") and name != "main.py"
        for service, line in built(tree, classes)
        if classes[service] != name and not name.startswith(EXEMPT.get(service, "-"))
    ]

    assert offenders == []


def test_each_service_is_built_in_one_place_of_the_composition_package() -> None:
    classes = service_classes()
    places: dict[str, list[str]] = {}
    for name, tree in parsed("wiring"):
        for service, line in built(tree, classes):
            places.setdefault(service, []).append(f"{name}:{line}")

    assert {service: found for service, found in places.items() if len(found) > 1} == {}
