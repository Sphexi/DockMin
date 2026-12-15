"""Git pkt-line framing, incremental decoding and side-band demultiplexing."""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from enum import Enum
from typing import Final

from app.git_remote.errors import GitCode, GitFailure

MAX_PACKET: Final = 65520
MAX_PAYLOAD: Final = MAX_PACKET - 4
_HEX: Final = frozenset(b"0123456789abcdefABCDEF")

BAND_DATA: Final = 1
BAND_PROGRESS: Final = 2
BAND_ERROR: Final = 3


class Marker(Enum):
    FLUSH = "0000"
    DELIM = "0001"
    RESPONSE_END = "0002"


@dataclass(frozen=True, slots=True)
class Data:
    payload: bytes


type Packet = Data | Marker

FLUSH_PACKET: Final = Marker.FLUSH.value.encode("ascii")
DELIM_PACKET: Final = Marker.DELIM.value.encode("ascii")


def encode(payload: bytes) -> bytes:
    """Frame payload as one data packet."""
    if len(payload) > MAX_PAYLOAD:
        raise ValueError("a packet carries at most 65516 bytes")
    return f"{len(payload) + 4:04x}".encode("ascii") + payload


def encode_line(text: str) -> bytes:
    """Frame text followed by a newline as one data packet."""
    return encode(text.encode("utf-8") + b"\n")


class PacketReader:
    """Decodes a byte stream into packets as chunks arrive."""

    def __init__(self) -> None:
        self._buffer = bytearray()

    @property
    def pending(self) -> int:
        """Return the count of buffered bytes that do not yet form a whole packet."""
        return len(self._buffer)

    def feed(self, chunk: bytes) -> Iterator[Packet]:
        """Yield every packet that the chunk completes; a malformed header raises."""
        self._buffer += chunk
        position = 0
        try:
            while (packet := self._next(position)) is not None:
                yield packet[0]
                position = packet[1]
        finally:
            del self._buffer[:position]

    def _next(self, position: int) -> tuple[Packet, int] | None:
        header = self._buffer[position : position + 4]
        if len(header) < 4:
            self._check_header(header)
            return None
        length = self._check_header(header)
        if length < 4:
            return Marker(header.decode("ascii")), position + 4
        end = position + length
        if len(self._buffer) < end:
            return None
        return Data(bytes(self._buffer[position + 4 : end])), end

    @staticmethod
    def _check_header(header: bytes | bytearray) -> int:
        if not all(byte in _HEX for byte in header):
            raise GitFailure("git_invalid_response")
        if len(header) < 4:
            return 4
        length = int(header, 16)
        if length == 3 or length > MAX_PACKET:
            raise GitFailure("git_invalid_response")
        return length


def parse_packets(data: bytes, *, max_packets: int) -> list[Packet]:
    """Decode a complete buffer; a truncated trailing packet or one over the limit raises."""
    reader = PacketReader()
    packets: list[Packet] = []
    for packet in reader.feed(data):
        if len(packets) >= max_packets:
            raise GitFailure("git_invalid_response")
        packets.append(packet)
    if reader.pending:
        raise GitFailure("git_invalid_response")
    return packets


def split_sideband(payload: bytes) -> tuple[int, bytes]:
    """Return the channel and body of a side-band payload."""
    if not payload:
        raise GitFailure("git_invalid_response")
    return payload[0], payload[1:]


def sideband_data(
    packets: Iterable[Packet], *, error_code: GitCode = "git_remote_error"
) -> Iterator[bytes]:
    """Yield channel 1 bodies, drop channel 2 unread, and raise on channel 3 without its text."""
    for packet in packets:
        if not isinstance(packet, Data):
            continue
        band, body = split_sideband(packet.payload)
        match band:
            case 1:
                yield body
            case 2:
                continue
            case 3:
                raise GitFailure(error_code)
            case _:
                raise GitFailure("git_invalid_response")
