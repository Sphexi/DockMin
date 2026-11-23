"""Contents-list maintenance for wiki pages."""

from pathlib import Path

import pytest

from scripts.wiki_contents import (
    CONTENTS_LABEL,
    MIN_SECTIONS,
    SKIPPED_PAGES,
    add_contents,
    contents_block,
    has_contents,
    heading_text,
    headings,
    main,
)

LONG_RUN = 200_000
FOUR_SECTIONS = "Intro\n\n## A\n\n## B\n\n## C\n\n## D\n"
THREE_SECTIONS = "Intro\n\n## A\n\n## B\n\n## C\n"
REPEATED_HEADING_PAGE = "### Notes\n\n## Notes\n\n## B\n\n## C\n\n## D\n"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("```\n## Hidden\n```\n## Shown\n", ["Shown"]),
        ("~~~\n## Hidden\n~~~\n## Shown\n", ["Shown"]),
        ("````\n```\n## Hidden\n```\n````\n## Shown\n", ["Shown"]),
    ],
)
def test_headings_inside_fenced_blocks_are_ignored(text: str, expected: list[str]) -> None:
    assert [heading.text for heading in headings(text)] == expected


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("## Title ##", "Title"),
        ("## Title   ###   ", "Title"),
        ("## Title#", "Title#"),
        ("## C#", "C#"),
        ("## ###", ""),
        ("## Title", "Title"),
        ("not a heading", None),
        ("    ## indented code", None),
    ],
)
def test_heading_text_strips_a_closing_sequence_only_after_whitespace(
    line: str, expected: str | None
) -> None:
    assert heading_text(line) == expected


def test_headings_processes_a_heading_line_of_a_whitespace_run_then_a_letter() -> None:
    crafted = "## " + " " * LONG_RUN + "x\n"

    found = headings(crafted)

    assert [(heading.level, heading.text) for heading in found] == [(2, "x")]


def test_a_heading_repeated_at_level_three_then_two_takes_the_suffixed_slug() -> None:
    found = headings(REPEATED_HEADING_PAGE)

    assert [heading.slug for heading in found[:2]] == ["notes", "notes-1"]


def test_contents_link_uses_the_suffixed_slug_of_the_repeated_heading() -> None:
    block = contents_block(REPEATED_HEADING_PAGE)

    assert block is not None
    assert "- [Notes](#notes-1)" in block.splitlines()


@pytest.mark.parametrize(
    ("heading", "link"),
    [
        ("[Linked](x.md) text", "- [Linked text](#linked-text)"),
        ("The `code` span", "- [The `code` span](#the-code-span)"),
    ],
)
def test_contents_link_text_drops_link_markup_and_keeps_code_spans(heading: str, link: str) -> None:
    block = contents_block(f"## {heading}\n\n## B\n\n## C\n\n## D\n")

    assert block is not None
    assert block.splitlines()[2] == link


def test_page_with_fewer_than_the_minimum_sections_is_unchanged() -> None:
    assert MIN_SECTIONS == 4
    assert add_contents(THREE_SECTIONS) == THREE_SECTIONS


def test_page_with_the_minimum_sections_gets_the_block_before_the_first_section() -> None:
    result = add_contents(FOUR_SECTIONS)

    assert result.startswith("Intro\n\n" + CONTENTS_LABEL + "\n\n- [A](#a)\n")
    assert result.index(CONTENTS_LABEL) < result.index("## A")
    assert result.endswith("\n\n## A\n\n## B\n\n## C\n\n## D\n")


def test_add_contents_is_idempotent() -> None:
    once = add_contents(FOUR_SECTIONS)

    assert add_contents(once) == once
    assert has_contents(once)


def test_add_contents_replaces_a_stale_block() -> None:
    stale = add_contents(FOUR_SECTIONS).replace("- [A](#a)", "- [Old](#old)")

    assert add_contents(stale) == add_contents(FOUR_SECTIONS)


def test_inserting_the_block_leaves_the_headings_unchanged() -> None:
    assert headings(add_contents(FOUR_SECTIONS)) == headings(FOUR_SECTIONS)


def test_has_contents_is_false_for_a_page_without_a_block() -> None:
    assert not has_contents(FOUR_SECTIONS)


def test_crlf_page_gets_a_crlf_block() -> None:
    result = add_contents(FOUR_SECTIONS.replace("\n", "\r\n"))

    assert "\n" not in result.replace("\r\n", "")


def test_main_rewrites_a_qualifying_page_and_leaves_skipped_pages_untouched(
    tmp_path: Path,
) -> None:
    (tmp_path / "Usage-Page.md").write_text(FOUR_SECTIONS, encoding="utf-8")
    skipped = sorted(SKIPPED_PAGES)[0]
    (tmp_path / skipped).write_text(FOUR_SECTIONS, encoding="utf-8")

    code = main([str(tmp_path)])

    assert code == 0
    assert (tmp_path / "Usage-Page.md").read_text(encoding="utf-8") == add_contents(FOUR_SECTIONS)
    assert (tmp_path / skipped).read_text(encoding="utf-8") == FOUR_SECTIONS


def test_main_refuses_and_writes_nothing_when_a_file_is_a_symlink(tmp_path: Path) -> None:
    target = tmp_path / "outside.txt"
    target.write_text(FOUR_SECTIONS, encoding="utf-8")
    pages = tmp_path / "pages"
    pages.mkdir()
    (pages / "Usage-Real.md").write_text(FOUR_SECTIONS, encoding="utf-8")
    (pages / "Usage-Link.md").symlink_to(target)

    code = main([str(pages)])

    assert code != 0
    assert (pages / "Usage-Real.md").read_text(encoding="utf-8") == FOUR_SECTIONS
    assert target.read_text(encoding="utf-8") == FOUR_SECTIONS


def test_main_returns_two_for_a_missing_directory(tmp_path: Path) -> None:
    assert main([str(tmp_path / "absent")]) == 2
