import pytest

from app.git_remote import pktline
from app.git_remote.errors import GitFailure
from app.git_remote.pktline import Data, Marker

MAX_LENGTH_HEADER = b"fff0"
OVER_LENGTH_HEADER = b"fff1"
MANY = 1000


def parse(wire: bytes) -> list[pktline.Packet]:
    return pktline.parse_packets(wire, max_packets=MANY)


def failure_code(action: object) -> str:
    with pytest.raises(GitFailure) as raised:
        action()  # type: ignore[operator]
    return raised.value.code


@pytest.mark.parametrize(
    ("payload", "framed"),
    [
        (b"", b"0004"),
        (b"a\n", b"0006a\n"),
        (b"command=ls-refs\n", b"0014command=ls-refs\n"),
    ],
)
def test_encode_prefixes_the_total_length_in_lower_case_hex(payload: bytes, framed: bytes) -> None:
    assert pktline.encode(payload) == framed


def test_encode_refuses_a_payload_over_the_packet_limit() -> None:
    with pytest.raises(ValueError, match="at most"):
        pktline.encode(b"x" * (pktline.MAX_PAYLOAD + 1))


def test_encode_accepts_the_largest_payload() -> None:
    framed = pktline.encode(b"x" * pktline.MAX_PAYLOAD)

    assert framed.startswith(MAX_LENGTH_HEADER)
    assert len(framed) == pktline.MAX_PACKET


def test_parse_packets_reads_data_flush_delim_and_response_end() -> None:
    wire = b"0006a\n" + b"0000" + b"0001" + b"0002" + b"0004"

    assert parse(wire) == [
        Data(b"a\n"),
        Marker.FLUSH,
        Marker.DELIM,
        Marker.RESPONSE_END,
        Data(b""),
    ]


def test_parse_packets_accepts_upper_case_hex_lengths() -> None:
    assert parse(b"000Aabcdef") == [Data(b"abcdef")]


@pytest.mark.parametrize(
    "wire",
    [b"zzzz", b"+006ab", b"00 6ab", b"0x06ab", b"0003", OVER_LENGTH_HEADER + b"x", b"00", b"0006a"],
    ids=["non-hex", "sign", "space", "prefix", "length-three", "over-length", "short", "truncated"],
)
def test_parse_packets_refuses_a_malformed_stream(wire: bytes) -> None:
    assert failure_code(lambda: parse(wire)) == "git_invalid_response"


def test_reader_yields_a_packet_once_its_last_byte_arrives() -> None:
    reader = pktline.PacketReader()
    wire = pktline.encode(b"hello") + pktline.FLUSH_PACKET

    first = list(reader.feed(wire[:3]))
    second = list(reader.feed(wire[3:8]))
    third = list(reader.feed(wire[8:]))

    assert (first, second, third) == ([], [], [Data(b"hello"), Marker.FLUSH])
    assert reader.pending == 0


def test_reader_refuses_a_bad_header_before_the_header_is_complete() -> None:
    reader = pktline.PacketReader()

    assert failure_code(lambda: list(reader.feed(b"0g"))) == "git_invalid_response"


def test_sideband_data_keeps_channel_one_and_drops_channel_two() -> None:
    packets = parse(
        pktline.encode(b"\x02Counting objects")
        + pktline.encode(b"\x01PACK")
        + pktline.encode(b"\x01data")
        + pktline.FLUSH_PACKET
    )

    assert list(pktline.sideband_data(packets)) == [b"PACK", b"data"]


def test_sideband_channel_three_raises_without_the_remote_text() -> None:
    packets = parse(pktline.encode(b"\x03secret repository detail"))

    with pytest.raises(GitFailure) as raised:
        list(pktline.sideband_data(packets))

    assert raised.value.code == "git_remote_error"
    assert "secret" not in str(raised.value)


def test_sideband_channel_three_raises_the_code_the_caller_names() -> None:
    packets = parse(pktline.encode(b"\x03denied"))

    with pytest.raises(GitFailure) as raised:
        list(pktline.sideband_data(packets, error_code="git_commit_not_fetchable"))

    assert raised.value.code == "git_commit_not_fetchable"


@pytest.mark.parametrize("payload", [b"", b"\x09x"], ids=["empty", "unknown-channel"])
def test_sideband_data_refuses_an_empty_or_unknown_channel(payload: bytes) -> None:
    packets = parse(pktline.encode(payload))

    assert failure_code(lambda: list(pktline.sideband_data(packets))) == "git_invalid_response"


def test_parse_packets_stops_at_the_packet_limit_before_the_rest_is_decoded() -> None:
    wire = b"0004" * 3 + b"zzzz"

    assert failure_code(lambda: pktline.parse_packets(wire, max_packets=2)) == (
        "git_invalid_response"
    )
    assert len(pktline.parse_packets(b"0004" * 2, max_packets=2)) == 2
