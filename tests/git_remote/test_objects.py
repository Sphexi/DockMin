import pytest

from app.git_remote.errors import GitFailure
from app.git_remote.objects import (
    MODE_SUBMODULE,
    MODE_SYMLINK,
    MODE_TREE,
    GitObject,
    ObjectStore,
    parse_commit,
    parse_tag,
    parse_tree,
)
from tests.git_remote.pack_builder import commit_data, tag_data, tree_data

TREE = "1" * 40
PARENT_A = "a" * 40
PARENT_B = "b" * 40
BLOB = "c" * 40


def _refused(call: object, *args: object) -> str:
    with pytest.raises(GitFailure) as failure:
        call(*args)  # type: ignore[operator]
    return failure.value.code


def test_parse_commit_returns_the_tree_and_every_parent_in_order() -> None:
    commit = parse_commit(commit_data(TREE, [PARENT_A, PARENT_B]))

    assert commit.tree == TREE
    assert commit.parents == (PARENT_A, PARENT_B)


def test_parse_commit_without_parents_returns_an_empty_tuple() -> None:
    assert parse_commit(commit_data(TREE)).parents == ()


def test_parse_commit_ignores_signature_continuation_lines_and_message_text() -> None:
    data = commit_data(
        TREE,
        [PARENT_A],
        message=f"parent {PARENT_B}\ntree {PARENT_B}",
        extra_header="gpgsig -----BEGIN\n parent " + PARENT_B + "\n -----END",
    )

    commit = parse_commit(data)

    assert commit.tree == TREE
    assert commit.parents == (PARENT_A,)


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(b"", id="empty"),
        pytest.param(b"author A\n\nmessage\n", id="no-tree"),
        pytest.param(f"parent {PARENT_A}\ntree {TREE}\n\n".encode(), id="tree-not-first"),
        pytest.param(b"tree " + b"A" * 40 + b"\n\n", id="upper-case-id"),
        pytest.param(b"tree " + b"1" * 39 + b"\n\n", id="short-id"),
        pytest.param(f"tree {TREE}\nparent zz\n\n".encode(), id="bad-parent"),
        pytest.param(b"tree \xff\xfe\n\n", id="not-utf-8"),
    ],
)
def test_parse_commit_refuses_a_malformed_header(data: bytes) -> None:
    assert _refused(parse_commit, data) == "git_invalid_response"


def test_parse_tree_returns_entries_with_modes_names_and_hex_ids() -> None:
    data = tree_data(
        [
            ("100644", "a.txt", BLOB),
            ("100755", "run.sh", BLOB),
            (MODE_TREE, "dir", TREE),
            (MODE_SYMLINK, "link", BLOB),
            (MODE_SUBMODULE, "sub", BLOB),
        ]
    )

    entries = parse_tree(data)

    assert [(e.mode, e.name, e.oid) for e in entries] == [
        ("100644", "a.txt", BLOB),
        ("100755", "run.sh", BLOB),
        (MODE_TREE, "dir", TREE),
        (MODE_SYMLINK, "link", BLOB),
        (MODE_SUBMODULE, "sub", BLOB),
    ]


def test_parse_tree_of_nothing_is_empty() -> None:
    assert parse_tree(b"") == ()


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(b"100644 a", id="no-nul"),
        pytest.param(b"100644 a\0" + b"\x01" * 19, id="short-oid"),
        pytest.param(b"100644 \0" + b"\x01" * 20, id="empty-name"),
        pytest.param(b"100644 ..\0" + b"\x01" * 20, id="dot-dot"),
        pytest.param(b"100644 .\0" + b"\x01" * 20, id="dot"),
        pytest.param(b"100644 a/b\0" + b"\x01" * 20, id="slash-in-name"),
        pytest.param(b"10x644 a\0" + b"\x01" * 20, id="non-octal-mode"),
        pytest.param(b"12345678 a\0" + b"\x01" * 20, id="mode-too-long"),
        pytest.param(b"100644 \xff\0" + b"\x01" * 20, id="name-not-utf-8"),
        pytest.param(b"100644a\0" + b"\x01" * 20, id="no-space"),
    ],
)
def test_parse_tree_refuses_a_malformed_entry(data: bytes) -> None:
    assert _refused(parse_tree, data) == "git_invalid_response"


def test_parse_tag_returns_the_target_and_its_kind() -> None:
    tag = parse_tag(tag_data(PARENT_A, "commit"))

    assert tag.target == PARENT_A
    assert tag.kind == "commit"


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(b"", id="empty"),
        pytest.param(f"object {PARENT_A}\n".encode(), id="no-type"),
        pytest.param(f"type commit\nobject {PARENT_A}\n".encode(), id="type-first"),
        pytest.param(f"object {PARENT_A}\ntype widget\n".encode(), id="unknown-kind"),
        pytest.param(b"object nothex\ntype commit\n", id="bad-id"),
    ],
)
def test_parse_tag_refuses_a_malformed_header(data: bytes) -> None:
    assert _refused(parse_tag, data) == "git_invalid_response"


def test_object_store_lookup_distinguishes_present_and_absent_ids() -> None:
    held = GitObject("blob", b"data")
    store = ObjectStore({BLOB: held})

    assert store.get(BLOB) is held
    assert store.find(TREE) is None
    assert BLOB in store
    assert _refused(store.get, TREE) == "git_invalid_response"
