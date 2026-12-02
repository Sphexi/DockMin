"""Tests for the terminal hang-up helpers: which commands are wrapped, and the marker reader."""

import pytest

from app.services.terminal_hangup import (
    MARKER_MAX_BYTES,
    MARKER_WAIT_SECONDS,
    MAX_PID,
    MarkerReader,
    signal_command,
    wrapped_command,
)

PID = 4242
MARKER = b"\x1b]5379;4242\x07"
PROMPT = b"$ "
WRAPPER = 'printf "\\033]5379;%s\\007" "$$"; exec "$@"'


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


@pytest.mark.parametrize("program", ["sh", "/bin/sh", "/bin/bash", "/usr/bin/ash", "dash"])
def test_a_shell_is_wrapped_with_itself_and_reports_that_it_was(program: str) -> None:
    command = (program, "-l")

    sent, wrapped = wrapped_command(command)

    assert wrapped
    assert sent == (program, "-c", WRAPPER, "dockmin", program, "-l")


@pytest.mark.parametrize(
    "command",
    [("cat",), ("/bin/zsh",), ("/usr/bin/python3", "-i"), ("/opt/bash-5/run",), ("shx",)],
)
def test_a_program_that_is_not_a_listed_shell_is_sent_unchanged(command: tuple[str, ...]) -> None:
    assert wrapped_command(command) == (command, False)


def test_the_signal_command_runs_in_the_given_shell_and_names_the_process() -> None:
    assert signal_command("/bin/bash", PID) == (
        "/bin/bash",
        "-c",
        'kill -HUP "-$1"',
        "dockmin",
        str(PID),
    )


def test_a_marker_in_one_chunk_is_removed_and_the_rest_forwarded() -> None:
    reader = MarkerReader()

    forwarded = reader.feed(MARKER + PROMPT)

    assert (reader.pid, forwarded, reader.settled) == (PID, PROMPT, True)


def test_a_marker_split_across_chunks_is_removed_without_forwarding_a_piece_of_it() -> None:
    reader = MarkerReader()

    first = reader.feed(MARKER[:3])
    second = reader.feed(MARKER[3:9])
    third = reader.feed(MARKER[9:] + PROMPT)

    assert (first, second, third, reader.pid) == (b"", b"", PROMPT, PID)


def test_output_that_does_not_start_with_the_marker_is_forwarded_untouched() -> None:
    reader = MarkerReader()

    forwarded = reader.feed(PROMPT + MARKER)

    assert (reader.pid, forwarded) == (None, PROMPT + MARKER)


def test_bytes_after_the_decision_are_never_inspected() -> None:
    reader = MarkerReader()
    reader.feed(MARKER)

    assert reader.feed(MARKER) == MARKER
    assert reader.pid == PID


@pytest.mark.parametrize(
    "text",
    [
        b"\x1b]5379;\x07",
        b"\x1b]5379;12a\x07",
        b"\x1b]5379;0\x07",
        b"\x1b]5379;1\x07",
        b"\x1b]5379;%d\x07" % (MAX_PID + 1),
    ],
)
def test_a_marker_with_no_valid_process_id_is_forwarded_untouched(text: bytes) -> None:
    reader = MarkerReader()

    forwarded = reader.feed(text)

    assert (reader.pid, forwarded) == (None, text)


def test_a_marker_that_never_ends_is_released_at_the_size_limit() -> None:
    reader = MarkerReader()
    text = b"\x1b]5379;" + b"1" * MARKER_MAX_BYTES

    forwarded = reader.feed(text)

    assert (reader.pid, forwarded) == (None, text)


def test_a_partial_marker_is_released_once_the_wait_has_passed() -> None:
    clock = Clock()
    reader = MarkerReader(clock)
    held = reader.feed(MARKER[:4])
    clock.now = MARKER_WAIT_SECONDS + 0.1

    forwarded = reader.feed(MARKER[4:6])

    assert (held, forwarded, reader.pid) == (b"", MARKER[:6], None)


def test_flush_returns_a_partial_marker_when_the_stream_ends() -> None:
    reader = MarkerReader()
    reader.feed(MARKER[:4])

    assert (reader.flush(), reader.settled) == (MARKER[:4], True)
