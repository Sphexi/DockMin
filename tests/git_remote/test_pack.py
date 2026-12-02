import hashlib
import zlib
from collections.abc import Callable
from typing import Any

import pytest

from app.git_remote.errors import GitCode, GitFailure
from app.git_remote.objects import parse_commit
from app.git_remote.pack import PackLimits, read_pack
from tests.git_remote.pack_builder import (
    PackBuilder,
    commit_data,
    copy_op,
    delta_between,
    delta_bytes,
    insert_ops,
    object_id,
    pack_of,
    tag_data,
    tree_data,
)

BASE = b"a" * 8
CAP = 32
SMALL_CAPS = PackLimits(max_blob_bytes=CAP, max_tree_bytes=2 * CAP)
INVALID: GitCode = "git_invalid_response"
TOO_LARGE: GitCode = "git_too_large"
DEPTH_CAP = 3
INCOMPRESSIBLE = b"".join(hashlib.sha256(bytes([i % 256, i // 256])).digest() for i in range(6400))


def _build(*steps: Callable[[PackBuilder], object], **options: Any) -> bytes:
    builder = PackBuilder()
    for step in steps:
        step(builder)
    return builder.build(**options)


def _chain(length: int) -> bytes:
    builder = PackBuilder()
    builder.add("blob", BASE)
    previous = 0
    for _ in range(length):
        previous = builder.add_ofs_delta(previous, delta_between(BASE, BASE))
    return builder.build()


def _add_base(builder: PackBuilder) -> object:
    return builder.add("blob", BASE)


def _delta_pack(delta: bytes) -> bytes:
    return _build(_add_base, lambda b: b.add_ofs_delta(0, delta))


def _raw_blob(declared: int, body: bytes) -> bytes:
    return _build(lambda b: b.add_raw(3, declared, body))


async def test_read_pack_indexes_every_object_by_its_computed_id() -> None:
    blob = b"content"
    tree = tree_data([("100644", "file.txt", object_id("blob", blob))])
    commit = commit_data(object_id("tree", tree))
    tag = tag_data(object_id("commit", commit), "commit")
    data = pack_of([("blob", blob), ("tree", tree), ("commit", commit), ("tag", tag)])

    store = await read_pack(data)

    assert len(store) == 4
    assert store.get(object_id("blob", blob)).data == blob
    assert store.get(object_id("tree", tree)).kind == "tree"
    assert parse_commit(store.get(object_id("commit", commit)).data).tree == object_id("tree", tree)
    assert store.get(object_id("tag", tag)).kind == "tag"


async def test_read_pack_inflates_an_object_spanning_several_input_chunks() -> None:
    data = pack_of([("blob", INCOMPRESSIBLE)])

    store = await read_pack(data)

    assert store.get(object_id("blob", INCOMPRESSIBLE)).data == INCOMPRESSIBLE


async def test_ofs_delta_resolves_to_the_base_kind_and_new_content() -> None:
    target = BASE + b"tail"
    data = _delta_pack(delta_between(BASE, target))

    store = await read_pack(data)

    assert store.get(object_id("blob", target)).data == target


async def test_ref_delta_resolves_when_its_base_comes_later_in_the_pack() -> None:
    target = BASE + b"tail"
    builder = PackBuilder()
    builder.add_ref_delta(object_id("blob", BASE), delta_between(BASE, target))
    builder.add("blob", BASE)

    store = await read_pack(builder.build())

    assert store.get(object_id("blob", target)).data == target
    assert store.get(object_id("blob", BASE)).data == BASE


async def test_delta_chain_at_the_depth_cap_resolves() -> None:
    store = await read_pack(_chain(DEPTH_CAP), limits=PackLimits(max_delta_depth=DEPTH_CAP))

    assert store.get(object_id("blob", BASE)).data == BASE


async def test_copy_instructions_decode_offset_and_size_bytes() -> None:
    base = bytes(range(256)) * 274
    instructions = copy_op(66000, 3000) + copy_op(5, 0) + insert_ops(b"end")
    expected = base[66000:69000] + base[5 : 5 + 0x10000] + b"end"
    result_size = len(expected)
    builder = PackBuilder()
    builder.add("blob", base)
    builder.add_ofs_delta(0, delta_bytes(len(base), result_size, instructions))

    store = await read_pack(builder.build())

    assert store.get(object_id("blob", expected)).data == expected


async def test_object_exactly_at_the_blob_cap_is_accepted() -> None:
    data = pack_of([("blob", b"x" * CAP)])

    store = await read_pack(data, limits=SMALL_CAPS)

    assert len(store) == 1


async def test_a_tree_may_exceed_the_blob_cap_up_to_its_own_cap() -> None:
    data = pack_of([("tree", b"t" * (CAP + 1))])

    store = await read_pack(data, limits=SMALL_CAPS)

    assert len(store) == 1


async def test_object_changed_after_the_checksum_is_not_found_under_the_original_id() -> None:
    original = object_id("blob", b"one")

    store = await read_pack(pack_of([("blob", b"two")]))

    assert original not in store
    with pytest.raises(GitFailure) as failure:
        store.get(original)
    assert failure.value.code == INVALID


async def test_inflation_never_produces_more_than_the_declared_size_plus_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    produced: list[int] = []
    real = zlib.decompressobj

    class Recording:
        def __init__(self) -> None:
            self.inner = real()

        @property
        def eof(self) -> bool:
            return self.inner.eof

        @property
        def unconsumed_tail(self) -> bytes:
            return self.inner.unconsumed_tail

        @property
        def unused_data(self) -> bytes:
            return self.inner.unused_data

        def decompress(self, data: bytes, max_length: int) -> bytes:
            out = self.inner.decompress(data, max_length)
            produced.append(len(out))
            return out

    declared = 10
    data = _raw_blob(declared, zlib.compress(b"\0" * 100_000))
    monkeypatch.setattr(zlib, "decompressobj", Recording)
    with pytest.raises(GitFailure):
        await read_pack(data)

    assert max(produced) <= declared + 1


REFUSALS = [
    pytest.param(pack_of([("blob", BASE)])[:-1] + b"\x00", None, INVALID, id="checksum"),
    pytest.param(PackBuilder().build(valid_checksum=False), None, INVALID, id="checksum-empty"),
    pytest.param(b"", None, INVALID, id="empty-input"),
    pytest.param(b"PACK", None, INVALID, id="header-only"),
    pytest.param(PackBuilder().build(signature=b"PECK"), None, INVALID, id="bad-signature"),
    pytest.param(PackBuilder().build(version=1), None, INVALID, id="version-1"),
    pytest.param(_build(_add_base, count=2), None, INVALID, id="count-above-entries"),
    pytest.param(
        _build(_add_base, lambda b: b.add("blob", b"b"), count=1), None, INVALID, id="count-below"
    ),
    pytest.param(_build(_add_base, trailing=b"junk"), None, INVALID, id="bytes-after-last-object"),
    pytest.param(
        _build(lambda b: b.add_raw(5, 0, zlib.compress(b""))), None, INVALID, id="reserved-type-5"
    ),
    pytest.param(
        _build(lambda b: b.add_raw(0, 0, zlib.compress(b""))), None, INVALID, id="reserved-type-0"
    ),
    pytest.param(_raw_blob(4, b"not-a-zlib-stream"), None, INVALID, id="zlib-corrupt"),
    pytest.param(_raw_blob(4, zlib.compress(b"abcd")[:-4]), None, INVALID, id="zlib-truncated"),
    pytest.param(
        _raw_blob(10, zlib.compress(b"abc")), None, INVALID, id="stream-shorter-than-size"
    ),
    pytest.param(
        _raw_blob(10, zlib.compress(b"\0" * 100_000)), None, INVALID, id="zlib-past-declared-size"
    ),
    pytest.param(
        _raw_blob(CAP + 1, zlib.compress(b"x")), SMALL_CAPS, TOO_LARGE, id="declared-over-blob-cap"
    ),
    pytest.param(
        _build(lambda b: b.add("tree", b"t" * (2 * CAP + 1))),
        SMALL_CAPS,
        TOO_LARGE,
        id="tree-over-tree-cap",
    ),
    pytest.param(
        _build(lambda b: b.add("commit", b"c" * (CAP + 1))),
        SMALL_CAPS,
        TOO_LARGE,
        id="commit-over-cap",
    ),
    pytest.param(
        pack_of([("blob", b"x" * 100)]), PackLimits(max_pack_bytes=40), TOO_LARGE, id="pack-bytes"
    ),
    pytest.param(
        pack_of([("blob", b"a"), ("blob", b"b"), ("blob", b"c")]),
        PackLimits(max_objects=2),
        TOO_LARGE,
        id="object-count",
    ),
    pytest.param(
        PackBuilder().build(count=3), PackLimits(max_objects=2), TOO_LARGE, id="declared-count"
    ),
    pytest.param(
        pack_of([("blob", bytes([i]) * 40) for i in range(3)]),
        PackLimits(max_total_inflated=100),
        TOO_LARGE,
        id="total-inflated",
    ),
    pytest.param(
        _chain(DEPTH_CAP + 1), PackLimits(max_delta_depth=DEPTH_CAP), TOO_LARGE, id="chain"
    ),
    pytest.param(
        _build(
            lambda b: b.add("blob", b"x" * CAP),
            lambda b: b.add_ofs_delta(0, delta_between(b"x" * CAP, b"x" * CAP + b"z")),
        ),
        SMALL_CAPS,
        TOO_LARGE,
        id="delta-result-over-cap",
    ),
    pytest.param(
        _build(lambda b: b.add_ref_delta("ab" * 20, delta_between(BASE, BASE))),
        None,
        INVALID,
        id="ref-delta-base-absent",
    ),
    pytest.param(
        _build(
            _add_base,
            lambda b: b.add_ref_delta(object_id("blob", b"other"), delta_between(BASE, BASE)),
        ),
        None,
        INVALID,
        id="ref-delta-base-under-another-id",
    ),
    pytest.param(
        _build(_add_base, lambda b: b.add_ofs_delta_at(3, delta_between(BASE, BASE))),
        None,
        INVALID,
        id="ofs-base-not-an-entry",
    ),
    pytest.param(
        _build(_add_base, lambda b: b.add_ofs_delta_at(10_000, delta_between(BASE, BASE))),
        None,
        INVALID,
        id="ofs-base-before-pack",
    ),
    pytest.param(
        _delta_pack(delta_bytes(len(BASE) + 1, 1, insert_ops(b"x"))),
        None,
        INVALID,
        id="delta-base-size",
    ),
    pytest.param(
        _delta_pack(delta_bytes(len(BASE), 10, insert_ops(b"abc"))),
        None,
        INVALID,
        id="delta-result-size",
    ),
    pytest.param(
        _delta_pack(delta_bytes(len(BASE), 3, insert_ops(b"abcdef"))),
        None,
        INVALID,
        id="delta-output-over-declared",
    ),
    pytest.param(
        _delta_pack(delta_bytes(len(BASE), 10, copy_op(4, 10))),
        None,
        INVALID,
        id="delta-copy-range",
    ),
    pytest.param(
        _delta_pack(delta_bytes(len(BASE), 0, b"\x00")), None, INVALID, id="delta-reserved-op"
    ),
    pytest.param(
        _delta_pack(delta_bytes(len(BASE), 5, b"\x05ab")), None, INVALID, id="delta-insert-overrun"
    ),
    pytest.param(
        _delta_pack(delta_bytes(len(BASE), 1, b"\x81")), None, INVALID, id="delta-copy-args"
    ),
    pytest.param(_delta_pack(b"\x80"), None, INVALID, id="delta-header-truncated"),
]


@pytest.mark.parametrize(("data", "limits", "code"), REFUSALS)
async def test_read_pack_refuses_each_malformed_or_over_cap_input(
    data: bytes, limits: PackLimits | None, code: GitCode
) -> None:
    with pytest.raises(GitFailure) as failure:
        await read_pack(data, limits=limits or PackLimits())

    assert failure.value.code == code
