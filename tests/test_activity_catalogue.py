"""The activity catalogue on the wiki names exactly the actions the code records."""

import ast
import re
from functools import cache
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app"
DOCS = ROOT / "docs"
CATALOGUE_PAGES = "Reference-Activity-Events*.md"
ACTION_NAME = re.compile(r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$")
ACTION_HEADER = "action"
NAME_CELL = re.compile(r"^`[^`]+`(?:, `[^`]+`)*$")
CODE_SPAN = re.compile(r"`([^`]+)`")
ACTION_CONSTANT_SUFFIX = "_ACTION"
ACTION_MAP_SUFFIX = "_ACTIONS"
BUILT_NAME = re.compile(r"^(?P<kind>[a-z]+)_(?P<suffix>[a-z]+)$")

# Names built at run time from call arguments or returned by a property, so no literal names them.
COMPUTED_ACTIONS = frozenset(
    {
        "container_exec_ended",
        "container_attach_ended",
        "config_created",
        "config_removed",
        "secret_created",
        "secret_removed",
        "instance_updated",
        "instance_update_rolled_back",
        "instance_update_lost",
        "image_binding_removed",
    }
)
# Strings the scan reads from an `action` argument or an `*_ACTION` constant that are not actions.
NOT_RECORDED_ACTIONS = frozenset({"create", "update", "unchanged", "onboarding", "restart"})
# Defined in the code but never recorded: nothing calls the method.
UNCATALOGUED_ACTIONS = frozenset({"uncontrolled_default_changed"})

Assignments = dict[str, ast.expr]


def _module_assignments(tree: ast.Module) -> Assignments:
    found: Assignments = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target, value = node.targets[0], node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            target, value = node.target, node.value
        else:
            continue
        if isinstance(target, ast.Name):
            found[target.id] = value
    return found


def _is_string(node: ast.expr) -> bool:
    return isinstance(node, ast.Constant) and isinstance(node.value, str)


def _unique_constants(modules: list[Assignments]) -> dict[str, str]:
    values: dict[str, set[str]] = {}
    for assignments in modules:
        for name, node in assignments.items():
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                values.setdefault(name, set()).add(node.value)
    return {name: next(iter(found)) for name, found in values.items() if len(found) == 1}


def _strings(node: ast.expr, local: Assignments, shared: dict[str, str]) -> set[str]:
    """Return the strings an action expression can evaluate to."""
    if isinstance(node, ast.Constant):
        return {node.value} if isinstance(node.value, str) else set()
    if isinstance(node, ast.Name):
        bound = local.get(node.id)
        if bound is not None and _is_string(bound):
            return _strings(bound, local, shared)
        return {shared[node.id]} if node.id in shared else set()
    if isinstance(node, ast.IfExp):
        return _strings(node.body, local, shared) | _strings(node.orelse, local, shared)
    if isinstance(node, ast.Lambda):
        return _strings(node.body, local, shared)
    if isinstance(node, ast.Dict):
        return set().union(*(_strings(value, local, shared) for value in node.values))
    if isinstance(node, ast.Tuple | ast.List | ast.Set):
        return set().union(*(_strings(item, local, shared) for item in node.elts))
    return set()


def _action_arguments(tree: ast.Module) -> list[ast.expr]:
    return [
        keyword.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        for keyword in node.keywords
        if keyword.arg == "action"
    ]


def _action_constants(assignments: Assignments) -> list[ast.expr]:
    return [
        value
        for name, value in assignments.items()
        if name.endswith(ACTION_CONSTANT_SUFFIX)
        or (name.endswith(ACTION_MAP_SUFFIX) and isinstance(value, ast.Dict))
    ]


@cache
def scanned_actions() -> frozenset[str]:
    """Return the action names written as `action=` arguments or `*_ACTION` constants under app/."""
    trees = [ast.parse(path.read_text(encoding="utf-8")) for path in sorted(APP.rglob("*.py"))]
    modules = [_module_assignments(tree) for tree in trees]
    shared = _unique_constants(modules)
    found: set[str] = set()
    for tree, local in zip(trees, modules, strict=True):
        for expression in [*_action_arguments(tree), *_action_constants(local)]:
            found |= _strings(expression, local, shared)
    return frozenset(name for name in found if ACTION_NAME.match(name))


def code_actions() -> frozenset[str]:
    return (scanned_actions() - NOT_RECORDED_ACTIONS) | COMPUTED_ACTIONS


def _row_cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _is_delimiter(cells: list[str]) -> bool:
    return all(re.fullmatch(r":?-+:?", cell) for cell in cells)


def _catalogue_rows(text: str) -> set[str]:
    names: set[str] = set()
    in_action_table = False
    for line in text.splitlines():
        if not line.lstrip().startswith("|"):
            in_action_table = False
            continue
        cells = _row_cells(line)
        if _is_delimiter(cells):
            continue
        if cells[0].lower() == ACTION_HEADER:
            in_action_table = True
        elif in_action_table and NAME_CELL.match(cells[0]):
            names.update(CODE_SPAN.findall(cells[0]))
    return names


@cache
def catalogue_actions() -> frozenset[str]:
    """Return the action names in the `Action` tables of the Reference-Activity-Events pages."""
    pages = sorted(DOCS.glob(CATALOGUE_PAGES))
    return frozenset().union(*(_catalogue_rows(page.read_text(encoding="utf-8")) for page in pages))


@cache
def _app_source() -> str:
    return "\n".join(path.read_text(encoding="utf-8") for path in sorted(APP.rglob("*.py")))


def _named_in_app(name: str) -> bool:
    source = _app_source()
    if re.search(rf"\b{name}\b", source):
        return True
    built = BUILT_NAME.match(name)
    if built is None:
        return False
    kind_literal = f'"{built["kind"]}"'
    suffix_template = re.compile(rf'f"\{{[^}}]+\}}_{built["suffix"]}"')
    return kind_literal in source and suffix_template.search(source) is not None


@pytest.mark.parametrize("name", sorted(COMPUTED_ACTIONS | UNCATALOGUED_ACTIONS))
def test_hand_listed_action_is_still_named_in_the_code(name: str) -> None:
    assert _named_in_app(name), name


def test_every_action_the_code_records_is_in_the_catalogue() -> None:
    missing = code_actions() - catalogue_actions() - UNCATALOGUED_ACTIONS

    assert sorted(missing) == []


def test_every_catalogue_action_is_one_the_code_records() -> None:
    unknown = catalogue_actions() - code_actions()

    assert sorted(unknown) == []
