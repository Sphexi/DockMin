"""Tests for the capped tar member reader."""

import io
import tarfile

import pytest

from app.services.tar_members import (
    MAX_NAME_BYTES,
    BytesSource,
    TarLimits,
    TarMember,
    TarRefusal,
    TarRefused,
    iter_tar_entries,
    read_tar_members,
)
from app.services.volume_export_writer import EXTENSION_MAX_BYTES, MAX_ENTRY_EXTENSIONS
from tests.archive_support import Member, build_tar

LIMITS = TarLimits(max_members=4, max_member_bytes=16, max_total_bytes=24)
CONTENT = b"content"
CHUNK = b"x" * 16
OVER_NAME = "n" * (MAX_NAME_BYTES + 1)
DIRECTORY = tarfile.DIRTYPE


def refusal(data: bytes, limits: TarLimits = LIMITS) -> TarRefused:
    with pytest.raises(TarRefused) as caught:
        read_tar_members(data, limits)
    return caught.value


def test_files_and_directories_are_returned_in_order_with_normalised_names() -> None:
    data = build_tar(
        Member("./", type=DIRECTORY),
        Member("./docs/", type=DIRECTORY),
        Member("./docs/a.txt", CONTENT),
        Member("b.txt", b""),
    )

    members = read_tar_members(data, LIMITS)

    assert members == (
        TarMember("docs", True, b""),
        TarMember("docs/a.txt", False, CONTENT),
        TarMember("b.txt", False, b""),
    )


def test_an_archive_with_no_members_yields_nothing() -> None:
    assert read_tar_members(build_tar(), LIMITS) == ()


def test_limits_are_inclusive_at_the_boundary() -> None:
    data = build_tar(
        Member("a", CHUNK),
        Member("b", b"y" * 8),
        Member("c", b""),
        Member("d", b"", type=DIRECTORY),
    )

    members = read_tar_members(data, LIMITS)

    assert [m.name for m in members] == ["a", "b", "c", "d"]


@pytest.mark.parametrize(
    ("members", "reason"),
    [
        pytest.param([Member("/etc/passwd", CONTENT)], TarRefusal.ABSOLUTE_NAME, id="absolute"),
        pytest.param([Member("../x", CONTENT)], TarRefusal.PARENT_COMPONENT, id="leading-parent"),
        pytest.param(
            [Member("a/../../x", CONTENT)], TarRefusal.PARENT_COMPONENT, id="inner-parent"
        ),
        pytest.param(
            [Member("a/..", type=DIRECTORY)], TarRefusal.PARENT_COMPONENT, id="dir-parent"
        ),
        pytest.param(
            [Member("a", b"", type=tarfile.SYMTYPE, linkname="/etc")],
            TarRefusal.MEMBER_TYPE,
            id="symlink",
        ),
        pytest.param(
            [Member("a", b"", type=tarfile.LNKTYPE, linkname="b")],
            TarRefusal.MEMBER_TYPE,
            id="hardlink",
        ),
        pytest.param(
            [Member("a", b"", type=tarfile.CHRTYPE)], TarRefusal.MEMBER_TYPE, id="char-device"
        ),
        pytest.param(
            [Member("a", b"", type=tarfile.BLKTYPE)], TarRefusal.MEMBER_TYPE, id="block-device"
        ),
        pytest.param([Member("a", b"", type=tarfile.FIFOTYPE)], TarRefusal.MEMBER_TYPE, id="fifo"),
        pytest.param(
            [Member("a", CONTENT), Member("a", CONTENT)], TarRefusal.DUPLICATE_NAME, id="duplicate"
        ),
        pytest.param(
            [Member("a", CONTENT), Member("./a", CONTENT)],
            TarRefusal.DUPLICATE_NAME,
            id="duplicate-normalised",
        ),
        pytest.param(
            [Member("a/", type=DIRECTORY), Member("a", CONTENT)],
            TarRefusal.DUPLICATE_NAME,
            id="file-over-directory",
        ),
        pytest.param(
            [Member(OVER_NAME, CONTENT)], TarRefusal.NAME_TOO_LONG, id="name-over-255-bytes"
        ),
        pytest.param(
            [Member("é" * 128, CONTENT)], TarRefusal.NAME_TOO_LONG, id="name-over-255-multibyte"
        ),
        pytest.param([Member("a\nb", CONTENT)], TarRefusal.BAD_NAME, id="control-character"),
        pytest.param([Member(".", CONTENT)], TarRefusal.BAD_NAME, id="file-named-dot"),
        pytest.param(
            [Member("a", CHUNK + b"x")], TarRefusal.MEMBER_TOO_LARGE, id="member-over-limit"
        ),
        pytest.param(
            [Member("a", CHUNK), Member("b", b"y" * 9)],
            TarRefusal.TOTAL_TOO_LARGE,
            id="total-over-limit",
        ),
        pytest.param(
            [Member(name, b"") for name in "abcde"],
            TarRefusal.TOO_MANY_MEMBERS,
            id="too-many-members",
        ),
        pytest.param(
            [Member("d/", b"data", type=DIRECTORY)], TarRefusal.MALFORMED, id="directory-with-data"
        ),
    ],
)
def test_each_hostile_member_is_refused_with_its_own_reason(
    members: list[Member], reason: TarRefusal
) -> None:
    assert refusal(build_tar(*members)).reason is reason


def test_a_name_that_is_not_utf8_is_refused() -> None:
    data = build_tar(Member("caf\xe9", CONTENT), encoding="latin-1")

    assert refusal(data).reason is TarRefusal.BAD_NAME


def test_a_name_of_exactly_255_bytes_is_accepted() -> None:
    members = read_tar_members(build_tar(Member("n" * MAX_NAME_BYTES, CONTENT)), LIMITS)

    assert len(members[0].name) == MAX_NAME_BYTES


def test_nothing_is_returned_when_a_later_member_is_refused() -> None:
    data = build_tar(Member("good", CONTENT), Member("../bad", CONTENT))

    assert refusal(data).reason is TarRefusal.PARENT_COMPONENT


def test_a_refusal_names_the_member_printably_and_truncated() -> None:
    error = refusal(build_tar(Member("a\x1b[31m" + "z" * 200, CONTENT)))

    assert error.member is not None
    assert error.member == "a?[31m" + "z" * 74


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(b"", id="empty"),
        pytest.param(b"not a tar archive" * 64, id="garbage"),
        pytest.param(build_tar(Member("a", CHUNK))[:600], id="truncated-data"),
        pytest.param(build_tar(Member("a", CONTENT), tail=b"trailing"), id="data-after-the-end"),
    ],
)
def test_bytes_that_are_not_a_whole_archive_are_malformed(data: bytes) -> None:
    assert refusal(data).reason is TarRefusal.MALFORMED


BLOCK = tarfile.BLOCKSIZE
END = bytes(2 * BLOCK)
WIDE = TarLimits(max_members=64, max_member_bytes=1024, max_total_bytes=4096)
EXTENSION_TYPES = [
    pytest.param(tarfile.XHDTYPE, id="pax"),
    pytest.param(tarfile.XGLTYPE, id="global-pax"),
    pytest.param(tarfile.GNUTYPE_LONGNAME, id="long-name"),
    pytest.param(tarfile.GNUTYPE_LONGLINK, id="long-link"),
]
PAX_CHAIN_LENGTH = 400


class CountingSource:
    def __init__(self, data: bytes) -> None:
        self._inner = BytesSource(data)
        self.read_bytes = 0

    def read(self, size: int, /) -> bytes:
        chunk = self._inner.read(size)
        self.read_bytes += len(chunk)
        return chunk


def header(name: str, size: int, kind: bytes = tarfile.REGTYPE, mode: int = 0o644) -> bytes:
    info = tarfile.TarInfo(name)
    info.type = kind
    info.size = size
    info.mode = mode
    return info.tobuf(tarfile.USTAR_FORMAT, "utf-8", "surrogateescape")


def padded(data: bytes) -> bytes:
    return data + bytes(-len(data) % BLOCK)


def member(name: str, data: bytes = b"", mode: int = 0o644) -> bytes:
    return header(name, len(data), mode=mode) + padded(data)


def extension(kind: bytes, payload: bytes) -> bytes:
    return header("ext", len(payload), kind) + padded(payload)


def pax_record(key: str, value: str) -> bytes:
    body = f" {key}={value}\n".encode()
    length = len(body) + len(str(len(body)))
    length += len(str(length)) - len(str(len(body)))
    return str(length).encode() + body


def raw_pax_record(body: bytes) -> bytes:
    body = b" " + body + b"\n"
    length = len(body) + len(str(len(body)))
    length += len(str(length)) - len(str(len(body)))
    return str(length).encode() + body


def negative_uid_member(name: str) -> bytes:
    block = bytearray(member(name))
    block[108:116] = b"\xff" * 8
    block[148:156] = b" " * 8
    block[148:156] = b"%06o\0 " % sum(block)
    return bytes(block)


def small_payload(kind: bytes) -> bytes:
    if kind in (tarfile.XHDTYPE, tarfile.XGLTYPE):
        return pax_record("comment", "a")
    return b"n\0"


def payload_of_size(kind: bytes, size: int) -> bytes:
    if kind in (tarfile.XHDTYPE, tarfile.XGLTYPE):
        overhead = (
            len(pax_record("comment", ""))
            + len(str(size))
            - len(str(len(pax_record("comment", ""))))
        )
        payload = pax_record("comment", "a" * (size - overhead))
    else:
        payload = b"n\0" + bytes(size - 2)
    assert len(payload) == size
    return payload


def member_name(kind: bytes) -> str:
    return "n" if kind == tarfile.GNUTYPE_LONGNAME else "f"


def stdlib_reference(data: bytes) -> list[tuple[str, int, bool]] | None:
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r|") as tar:
            found = [(i.name, i.size, bool(i.mode & 0o111)) for i in tar]
            rest = b""
            while tar.fileobj is not None and (chunk := tar.fileobj.read(BLOCK)):
                rest += chunk
    except (tarfile.TarError, EOFError, ValueError):
        return None
    return None if rest.count(0) != len(rest) else found


def read_view(data: bytes) -> list[tuple[str, int, bool]] | None:
    try:
        entries = list(iter_tar_entries(BytesSource(data), WIDE))
    except TarRefused:
        return None
    return [(e.name, e.size, e.executable) for e in entries]


@pytest.mark.parametrize("kind", EXTENSION_TYPES)
def test_an_extension_header_one_byte_over_the_cap_is_refused_before_its_data_is_read(
    kind: bytes,
) -> None:
    over = extension(kind, bytes(EXTENSION_MAX_BYTES + 1)) + member("f") + END
    source = CountingSource(over)

    with pytest.raises(TarRefused) as caught:
        list(iter_tar_entries(source, WIDE))

    assert caught.value.reason is TarRefusal.HEADER_TOO_LARGE
    assert source.read_bytes <= EXTENSION_MAX_BYTES


@pytest.mark.parametrize("kind", EXTENSION_TYPES)
def test_an_extension_header_of_exactly_the_cap_is_read(kind: bytes) -> None:
    data = extension(kind, payload_of_size(kind, EXTENSION_MAX_BYTES)) + member("f") + END

    assert [m.name for m in read_tar_members(data, WIDE)] == [member_name(kind)]


@pytest.mark.parametrize("kind", EXTENSION_TYPES)
def test_a_member_with_a_seventeenth_extension_header_is_refused_and_sixteen_pass(
    kind: bytes,
) -> None:
    def archive(count: int) -> bytes:
        return extension(kind, small_payload(kind)) * count + member("f") + END

    source = CountingSource(archive(MAX_ENTRY_EXTENSIONS + 1))

    with pytest.raises(TarRefused) as caught:
        list(iter_tar_entries(source, WIDE))

    assert caught.value.reason is TarRefusal.HEADER_TOO_LARGE
    assert source.read_bytes <= EXTENSION_MAX_BYTES
    accepted = read_tar_members(archive(MAX_ENTRY_EXTENSIONS), WIDE)
    assert [m.name for m in accepted] == [member_name(kind)]


def test_a_chain_of_pax_headers_is_refused_instead_of_exhausting_the_stack() -> None:
    data = extension(tarfile.XHDTYPE, small_payload(tarfile.XHDTYPE)) * PAX_CHAIN_LENGTH
    data += member("f") + END

    assert refusal(data, WIDE).reason is TarRefusal.HEADER_TOO_LARGE


@pytest.mark.parametrize("key", ["path", "linkpath", "size"])
def test_a_global_pax_header_that_sets_a_member_field_is_malformed(key: str) -> None:
    data = extension(tarfile.XGLTYPE, pax_record(key, "9")) + member("f", CONTENT) + END

    assert refusal(data, WIDE).reason is TarRefusal.MALFORMED


def test_a_global_pax_header_with_other_keys_is_ignored_and_a_local_one_still_applies() -> None:
    data = (
        extension(tarfile.XGLTYPE, pax_record("comment", "x") + pax_record("uid", "5"))
        + extension(tarfile.XHDTYPE, pax_record("path", "renamed"))
        + member("f", CONTENT)
        + END
    )

    assert [m.name for m in read_tar_members(data, WIDE)] == ["renamed"]


def _stdlib_archive(*pairs: tuple[str, bytes], fmt: int, mode: int = 0o644) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w", format=fmt) as tar:
        for name, data in pairs:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = mode
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def _unterminated(data: bytes) -> bytes:
    return data.rstrip(b"\0")


def _long_name_archive() -> bytes:
    return _stdlib_archive((("d/" * 70) + "file", CONTENT), fmt=tarfile.GNU_FORMAT)


def _pax_archive() -> bytes:
    return _stdlib_archive(("é" * 90, CONTENT), fmt=tarfile.PAX_FORMAT)


def _short_final_block() -> bytes:
    return member("a", CONTENT) + b"\x01" * 100


def _bad_checksum_then_zeros() -> bytes:
    return member("a", CONTENT) + b"\x01" * BLOCK + END


def _bad_checksum_then_data() -> bytes:
    return member("a", CONTENT) + b"\x01" * BLOCK + member("b", CONTENT) + END


def _pax_numbers(**records: str) -> bytes:
    payload = b"".join(pax_record(key, value) for key, value in records.items())
    return extension(tarfile.XHDTYPE, payload) + member("a") + END


def _raw_pax(body: bytes) -> bytes:
    return extension(tarfile.XHDTYPE, raw_pax_record(body)) + member("a") + END


DIFFERENTIAL_ARCHIVES = [
    pytest.param(member("a", CONTENT) + member("d/b", b"", mode=0o755) + END, id="plain"),
    pytest.param(_long_name_archive(), id="gnu-long-name"),
    pytest.param(_pax_archive(), id="pax-name"),
    pytest.param(_unterminated(member("a", CONTENT)), id="no-end-marker"),
    pytest.param(_short_final_block(), id="short-final-block"),
    pytest.param(_bad_checksum_then_zeros(), id="bad-checksum-block-ends-archive"),
    pytest.param(_bad_checksum_then_data(), id="bad-checksum-block-then-data"),
    pytest.param(member("a", CONTENT) + END + b"trailing", id="data-after-end"),
    pytest.param(member("a", CHUNK)[:600], id="truncated-in-data"),
    pytest.param(b"", id="empty"),
    pytest.param(END, id="only-the-end-marker"),
    pytest.param(
        extension(tarfile.GNUTYPE_LONGNAME, b"long\0") + END, id="end-marker-after-extension"
    ),
    pytest.param(_pax_numbers(uid="abc"), id="non-numeric-pax-uid"),
    pytest.param(_pax_numbers(gid="abc"), id="non-numeric-pax-gid"),
    pytest.param(_pax_numbers(size="abc"), id="non-numeric-pax-size"),
    pytest.param(_pax_numbers(mtime="nan"), id="non-finite-pax-mtime"),
    pytest.param(_pax_numbers(mtime="inf"), id="infinite-pax-mtime"),
    pytest.param(_pax_numbers(uid="-1"), id="negative-pax-uid"),
    pytest.param(_pax_numbers(gid="-1"), id="negative-pax-gid"),
    pytest.param(negative_uid_member("a") + END, id="negative-base-256-header-uid"),
    pytest.param(_raw_pax(b"\xff\xfe=x"), id="non-utf8-pax-keyword"),
    pytest.param(_raw_pax(b"comment=\xff"), id="non-utf8-pax-value"),
    pytest.param(_pax_numbers(**{"SCHILY.xattr.user.test": "value"}), id="pax-xattr-record"),
]


@pytest.mark.parametrize("data", DIFFERENTIAL_ARCHIVES)
def test_the_reader_accepts_and_refuses_what_the_standard_library_stream_reader_does(
    data: bytes,
) -> None:
    assert read_view(data) == stdlib_reference(data)


def test_a_negative_pax_size_is_malformed() -> None:
    assert refusal(_pax_numbers(size="-1"), WIDE).reason is TarRefusal.MALFORMED


def test_a_pax_sparse_member_is_refused_with_its_name() -> None:
    data = extension(tarfile.XHDTYPE, pax_record("GNU.sparse.major", "1")) + member("a") + END

    error = refusal(data, WIDE)

    assert (error.reason, error.member) == (TarRefusal.MEMBER_TYPE, "a")


def test_a_pax_sparse_member_is_refused_under_its_pax_path() -> None:
    payload = pax_record("path", "renamed") + pax_record("GNU.sparse.major", "1")

    error = refusal(extension(tarfile.XHDTYPE, payload) + member("a") + END, WIDE)

    assert (error.reason, error.member) == (TarRefusal.MEMBER_TYPE, "renamed")


def test_an_unsupported_member_type_is_refused_with_its_name() -> None:
    error = refusal(build_tar(Member("pipe", b"", type=tarfile.FIFOTYPE)))

    assert (error.reason, error.member) == (TarRefusal.MEMBER_TYPE, "pipe")
