"""Every detail key the code records is sent, sent as output, or withheld for a stated reason."""

import ast
from collections.abc import Iterator, Mapping
from functools import cache
from itertools import chain
from pathlib import Path
from typing import Final

from app.notifications.detail_keys import OUTPUT_KEYS, SENT_KEYS, WITHHELD_KEYS

APP = Path(__file__).resolve().parents[2] / "app"
DETAIL_TYPE = "DetailValue"
DETAILS_BY_NAME = "dict[str, dict["
DETAIL_ARGUMENTS = ("detail", "note")

# Keys the scan finds that no activity row holds.
NOT_ON_A_ROW: Final[Mapping[str, frozenset[str]]] = {
    "kept in a run's own record": frozenset(
        {
            "caller_address",
            "calls",
            "database_bytes",
            "delivered",
            "holder_age_seconds",
            "holder_label",
            "holder_type",
            "more_pending",
            "next_object_path",
            "not_found",
            "not_found_names",
            "pending_rows",
            "pending_rows_capped",
            "retention_deleted",
            "retention_kept",
            "retention_skipped",
            "retried",
            "running_run_id",
            "stack_files",
            "target_id",
            "target_kind",
            "target_outcomes",
            "targets",
            "unchanged",
            "unlisted_task",
            "with_cursor",
            "without_cursor",
        }
    ),
    "carried by an exception between services": frozenset({"refused_references"}),
    "written by a method nothing calls": frozenset({"new", "old"}),
}
EXCLUDED: Final = frozenset().union(*NOT_ON_A_ROW.values())


def _names_detail(node: ast.expr) -> bool:
    name = node.attr if isinstance(node, ast.Attribute) else getattr(node, "id", "")
    return str(name).endswith("detail")


def _is_detail_type(annotation: ast.expr | None) -> bool:
    text = "" if annotation is None else ast.unparse(annotation)
    return DETAIL_TYPE in text and DETAILS_BY_NAME not in text


def _literal(node: ast.expr | None) -> Iterator[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        yield node.value


def _dict_keys(node: ast.expr | None) -> Iterator[str]:
    for item in ast.walk(node) if node is not None else ():
        if isinstance(item, ast.Dict):
            for key in item.keys:
                yield from _literal(key)


def _call_keys(node: ast.Call) -> Iterator[str]:
    for keyword in node.keywords:
        if keyword.arg is not None and keyword.arg.endswith(DETAIL_ARGUMENTS):
            yield from _dict_keys(keyword.value)
    function = node.func
    if not isinstance(function, ast.Attribute):
        return
    updates_detail = function.attr == "update" and _names_detail(function.value)
    if updates_detail or function.attr == "note":
        yield from (keyword.arg for keyword in node.keywords if keyword.arg is not None)
        yield from chain.from_iterable(_dict_keys(argument) for argument in node.args)


def _assigned_keys(targets: list[ast.expr], value: ast.expr | None, typed: bool) -> Iterator[str]:
    for target in targets:
        if typed or _names_detail(target):
            yield from _dict_keys(value)
        if isinstance(target, ast.Subscript) and _names_detail(target.value):
            yield from _literal(target.slice)


def _typed_keys(function: ast.FunctionDef | ast.AsyncFunctionDef) -> Iterator[str]:
    """Yield the keys a function returns, or sets on a local, typed as detail values."""
    nodes = list(ast.walk(function))
    typed = {
        node.target.id
        for node in nodes
        if isinstance(node, ast.AnnAssign)
        and isinstance(node.target, ast.Name)
        and _is_detail_type(node.annotation)
    }
    for node in nodes:
        if isinstance(node, ast.Return) and _is_detail_type(function.returns):
            yield from _dict_keys(node.value)
        if (
            isinstance(node, ast.Subscript)
            and isinstance(node.ctx, ast.Store)
            and isinstance(node.value, ast.Name)
            and node.value.id in typed
        ):
            yield from _literal(node.slice)


def _keys_of(node: ast.AST) -> Iterator[str]:
    match node:
        case ast.Call():
            yield from _call_keys(node)
        case ast.Assign():
            yield from _assigned_keys(node.targets, node.value, typed=False)
        case ast.AnnAssign():
            typed = _is_detail_type(node.annotation)
            yield from _assigned_keys([node.target], node.value, typed)
        case ast.FunctionDef() | ast.AsyncFunctionDef():
            yield from _typed_keys(node)


@cache
def scanned_keys() -> frozenset[str]:
    """Return the detail keys written as string literals or keywords under app/."""
    trees = [ast.parse(path.read_text(encoding="utf-8")) for path in sorted(APP.rglob("*.py"))]
    return frozenset(key for tree in trees for node in ast.walk(tree) for key in _keys_of(node))


def test_every_recorded_detail_key_is_sent_or_withheld_for_a_reason() -> None:
    listed = SENT_KEYS.union(OUTPUT_KEYS, *WITHHELD_KEYS.values())

    assert sorted(scanned_keys() - listed - EXCLUDED) == []


def test_no_detail_key_is_listed_twice() -> None:
    keys = [*SENT_KEYS, *OUTPUT_KEYS, *chain.from_iterable(WITHHELD_KEYS.values())]

    assert sorted(key for key in set(keys) if keys.count(key) > 1) == []


def test_every_excluded_key_is_still_found_by_the_scan() -> None:
    assert sorted(EXCLUDED - scanned_keys()) == []
