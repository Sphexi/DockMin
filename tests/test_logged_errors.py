"""Unexpected errors keep their cause in the log, and nothing the caller handled leaks with it."""

import ast
import io
import json
import logging
import re
from pathlib import Path

import pytest
from pydantic import BaseModel, ValidationError

from app.logging import DEFAULT_SCRUBBER, REDACTED, JsonFormatter, exception_text
from app.notifications.delivery import validate_token

APP = Path(__file__).resolve().parent.parent / "app"
SECRET = "registered-secret-value"
ERROR_NAME = re.compile(r"type\(\w+\).__name__")
LEVELS = {"debug", "info", "warning", "error", "critical"}


class Account(BaseModel):
    age: int


def raised(error: BaseException, cause: BaseException | None = None) -> BaseException:
    try:
        raise error from cause
    except BaseException as caught:
        return caught


def rendered(error: BaseException) -> dict[str, object]:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    record = logging.LogRecord(
        "app", logging.ERROR, "", 0, "failed", (), (type(error), error, error.__traceback__)
    )
    handler.emit(record)
    line: dict[str, object] = json.loads(stream.getvalue())
    return line


def test_an_error_is_logged_with_its_frames_its_message_and_its_cause() -> None:
    error = raised(RuntimeError("the step failed"), raised(KeyError("volumes")))

    text = str(rendered(error)["exception"])

    assert "RuntimeError: the step failed" in text
    assert "caused by:" in text and "KeyError: 'volumes'" in text
    assert "test_logged_errors.py" in text


def test_a_registered_secret_in_a_message_or_a_cause_is_redacted() -> None:
    with DEFAULT_SCRUBBER.scoped_secret(SECRET):
        line = rendered(raised(ValueError(f"bad {SECRET}"), raised(OSError(SECRET))))

    assert SECRET not in json.dumps(line)
    assert REDACTED in str(line["exception"])


def test_a_secret_across_the_message_cut_is_not_kept_in_part() -> None:
    with DEFAULT_SCRUBBER.scoped_secret(SECRET):
        text = exception_text(ValueError("x" * 490 + SECRET))

    assert SECRET[:8] not in text


def test_only_the_host_of_an_address_is_kept() -> None:
    error = ValueError("500 for url 'https://user:pass@hooks.example.test/api/webhooks/1/abc?k=v'")

    assert exception_text(error) == "ValueError: 500 for url 'https://hooks.example.test'"


def test_a_quoted_header_value_is_dropped() -> None:
    error = ValueError("Illegal header value b'Basic dXNlcjpwYXNz\\n' or Basic dXNlcjpwYXNz")

    assert "dXNlcjpwYXNz" not in exception_text(error)


def test_an_error_raised_under_credential_code_keeps_its_frames_but_not_its_message() -> None:
    with pytest.raises(ValueError, match="refused") as refused:
        try:
            validate_token("two\nlines")
        except ValueError as cause:
            raise ValueError("refused typed-credential") from cause

    text = exception_text(refused.value)

    assert "delivery.py" in text
    assert text.count("ValueError: (message withheld)") == 2


def test_a_validation_error_names_the_place_and_never_the_input() -> None:
    typed = {"age": "-".join(("typed", "by", "a", "user"))}
    with pytest.raises(ValidationError) as refused:
        Account.model_validate(typed)

    text = exception_text(refused.value)

    assert "age (int_parsing)" in text
    assert "typed-by-a-user" not in text


def test_an_unawaited_tasks_error_is_not_quoted_in_the_message() -> None:
    quoted = "Task exception was never retrieved\nfuture: <Task exception=ValueError('typed')>"
    record = logging.LogRecord("asyncio", logging.ERROR, "", 0, quoted, (), None)

    assert "typed" not in JsonFormatter().format(record)


def test_a_record_stays_on_one_line_for_readers_that_split_on_unicode_breaks() -> None:
    record = logging.LogRecord("app", logging.INFO, "", 0, "a\u2028b\u2029c\x85d", (), None)

    assert len(JsonFormatter().format(record).splitlines()) == 1


def test_a_chain_that_loops_ends() -> None:
    first, second = ValueError("a"), ValueError("b")
    first.__cause__, second.__cause__ = second, first

    assert exception_text(first).count("ValueError") == 2


def _broad(handler: ast.ExceptHandler) -> bool:
    if handler.type is None:
        return True
    names = {node.id for node in ast.walk(handler.type) if isinstance(node, ast.Name)}
    return bool(names & {"Exception", "BaseException"})


def _causeless(handler: ast.ExceptHandler, source: str) -> list[int]:
    return [
        call.lineno
        for call in ast.walk(handler)
        if isinstance(call, ast.Call)
        and isinstance(call.func, ast.Attribute)
        and call.func.attr in LEVELS
        and f"type({handler.name}).__name__" in (ast.get_source_segment(source, call) or "")
        and "exc_info" not in {keyword.arg for keyword in call.keywords}
    ]


def test_every_broad_handler_that_logs_an_error_logs_its_cause() -> None:
    sources = {path: path.read_text(encoding="utf-8") for path in APP.rglob("*.py")}

    found = [
        f"{path.relative_to(APP)}:{line}"
        for path, source in sources.items()
        for handler in ast.walk(ast.parse(source))
        if isinstance(handler, ast.ExceptHandler) and _broad(handler)
        for line in _causeless(handler, source)
    ]

    assert found == []


def _helpers_without_a_cause(tree: ast.AST, source: str) -> list[int]:
    handled = {
        id(node)
        for handler in ast.walk(tree)
        if isinstance(handler, ast.ExceptHandler)
        for node in ast.walk(handler)
    }
    return [
        call.lineno
        for call in ast.walk(tree)
        if isinstance(call, ast.Call)
        and id(call) not in handled
        and isinstance(call.func, ast.Attribute)
        and call.func.attr in {"warning", "error", "critical"}
        and ERROR_NAME.search(text := ast.get_source_segment(source, call) or "")
        and "exc_info" not in text
        and "status_code" not in text
    ]


def test_a_helper_that_logs_an_error_handed_to_it_logs_its_cause() -> None:
    sources = {path: path.read_text(encoding="utf-8") for path in APP.rglob("*.py")}

    found = [
        f"{path.relative_to(APP)}:{line}"
        for path, source in sources.items()
        for line in _helpers_without_a_cause(ast.parse(source), source)
    ]

    assert found == []
