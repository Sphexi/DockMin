"""Authentication, CSRF and limiter code compares the routed path, not one built from the Host."""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "app" / "web"
GUARDED = [
    *sorted((ROOT / "app" / "auth").glob("*.py")),
    WEB / "admission.py",
    WEB / "csrf.py",
    WEB / "host_check.py",
    WEB / "limits.py",
    WEB / "rate_limit.py",
]


def url_attribute_reads(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [
        f"{path.name}:{node.lineno}"
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute)
        and node.attr in ("path", "query")
        and isinstance(node.value, ast.Attribute)
        and node.value.attr == "url"
    ]


def test_no_guard_reads_the_path_or_query_of_the_request_url() -> None:
    found = [read for path in GUARDED for read in url_attribute_reads(path)]

    assert found == []
