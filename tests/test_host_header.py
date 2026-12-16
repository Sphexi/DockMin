"""The Host header parser both listeners share."""

import pytest

from app.host_header import MAX_HOST_LENGTH, parse_host

LONGEST_NAME = ".".join(["a" * 63] * 3 + ["a" * 61])


@pytest.mark.parametrize(
    ("value", "strict", "with_container_names"),
    [
        pytest.param(b"dockmin.example.test", "dockmin.example.test", "same", id="dns"),
        pytest.param(b"Dockmin.Example.Test:8443", "Dockmin.Example.Test", "same", id="port"),
        pytest.param(b"dockmin.example.test.", "dockmin.example.test.", "same", id="rooted"),
        pytest.param(b"localhost", "localhost", "same", id="single-label"),
        pytest.param(b"192.0.2.5:8000", "192.0.2.5", "same", id="ipv4"),
        pytest.param(b"[2001:db8::1]:8443", "[2001:db8::1]", "same", id="ipv6"),
        pytest.param(LONGEST_NAME.encode(), LONGEST_NAME, "same", id="longest-name"),
        pytest.param(b"my_stack_dockmin_1:8000", None, "my_stack_dockmin_1", id="underscores"),
        pytest.param(b"_dockmin-", None, "_dockmin-", id="hyphen-at-the-end"),
        pytest.param(b"", None, None, id="empty"),
        pytest.param(b"x/api", None, None, id="path"),
        pytest.param(b"x/api/health?", None, None, id="path-and-query"),
        pytest.param(b"x#y", None, None, id="fragment"),
        pytest.param(b"x\\api", None, None, id="backslash"),
        pytest.param(b"user@x", None, None, id="user-name"),
        pytest.param(b"x y", None, None, id="blank"),
        pytest.param(b"x\n", None, None, id="trailing-newline"),
        pytest.param(b"a..b", None, None, id="empty-label"),
        pytest.param(b"a,b", None, None, id="two-hosts-in-one-value"),
        pytest.param(b"x:", "x", "x", id="empty-port"),
        pytest.param(b"x:8o", None, None, id="port-not-a-number"),
        pytest.param(b"x:65536", None, None, id="port-out-of-range"),
        pytest.param(b"2001:db8::1", None, None, id="ipv6-without-brackets"),
        pytest.param(b"[2001:db8::1", None, None, id="unclosed-bracket"),
        pytest.param(b"[1:2]", None, None, id="not-an-ipv6-address"),
        pytest.param("dockminé".encode(), None, None, id="not-ascii"),
        pytest.param(b"a" * 64, None, None, id="label-too-long"),
        pytest.param(b"a." * MAX_HOST_LENGTH, None, None, id="name-too-long"),
    ],
)
def test_a_host_value_is_read_or_refused(
    value: bytes, strict: str | None, with_container_names: str | None
) -> None:
    relaxed = strict if with_container_names == "same" else with_container_names

    assert parse_host(value) == strict
    assert parse_host(value, container_names=True) == relaxed
