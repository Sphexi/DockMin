"""Wiki size measurement and limits."""

from pathlib import Path

import pytest

from scripts.wiki_size import CELL_WORDS, PREAMBLE, main, measure_page

FENCED_PAGE = "one two\n```\nthree four five\nsix\n```\nseven\n"
SECTIONED_PAGE = (
    "lead words\n\n## First\n\none two\n\n### Nested\n\nthree four five\n\n## Second\n\nsix\n"
)


def _table(cell_words: int) -> str:
    cell = " ".join(["word"] * cell_words)
    return f"| Head | Other |\n|---|---|\n| short | {cell} |\n"


def test_word_count_excludes_fenced_blocks_and_reports_fenced_words_and_lines() -> None:
    page = measure_page("Page.md", FENCED_PAGE)

    assert page.words == 3
    assert page.fenced_words == 2 + 3 + 1
    assert page.fenced_lines == 4


def test_sections_count_h3_content_and_the_text_before_the_first_h2() -> None:
    page = measure_page("Page.md", SECTIONED_PAGE)

    counts = {section.heading: section.words for section in page.sections}
    assert counts[PREAMBLE] == 2
    assert counts["First"] == 2 + 2 + 2 + 3
    assert counts["Second"] == 2 + 1
    assert page.h2_count == 2


def test_a_cell_over_the_limit_is_reported() -> None:
    page = measure_page("Page.md", _table(CELL_WORDS + 1))

    assert [cell.words for cell in page.long_cells] == [CELL_WORDS + 1]


def test_a_cell_at_the_limit_is_not_reported() -> None:
    assert measure_page("Page.md", _table(CELL_WORDS)).long_cells == []


def test_check_returns_one_when_a_limit_is_exceeded(tmp_path: Path) -> None:
    (tmp_path / "Usage-Page.md").write_text(_table(CELL_WORDS + 1), encoding="utf-8")

    assert main(["--check", str(tmp_path)]) == 1


def test_check_returns_zero_when_no_limit_is_exceeded(tmp_path: Path) -> None:
    (tmp_path / "Usage-Page.md").write_text(_table(CELL_WORDS), encoding="utf-8")

    assert main(["--check", str(tmp_path)]) == 0


def test_without_check_an_exceeded_limit_still_returns_zero(tmp_path: Path) -> None:
    (tmp_path / "Usage-Page.md").write_text(_table(CELL_WORDS + 1), encoding="utf-8")

    assert main([str(tmp_path)]) == 0


def test_sidebar_is_excluded_from_measurement(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "_Sidebar.md").write_text(_table(CELL_WORDS + 1), encoding="utf-8")

    code = main(["--check", str(tmp_path)])

    assert code == 0
    assert "_Sidebar.md" not in capsys.readouterr().out
