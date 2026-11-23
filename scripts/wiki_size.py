"""Measure wiki page, section and table-cell sizes against fixed limits."""

import argparse
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from scripts.wiki_contents import HEADING, split_fences

PAGE_WORDS = 4000
SECTION_WORDS = 800
CELL_WORDS = 40
EXCLUDED_PAGES = frozenset({"_Sidebar.md", "_Footer.md"})
PREAMBLE = "(before first H2)"
DELIMITER_CELL = re.compile(r"^:?-+:?$")
UNESCAPED_PIPE = re.compile(r"(?<!\\)\|")


@dataclass(frozen=True)
class Section:
    heading: str
    line: int
    words: int


@dataclass(frozen=True)
class LongCell:
    line: int
    words: int


@dataclass
class PageMeasure:
    name: str
    words: int = 0
    fenced_words: int = 0
    fenced_lines: int = 0
    sections: list[Section] = field(default_factory=list)
    cells: list[LongCell] = field(default_factory=list)

    @property
    def h2_count(self) -> int:
        return sum(1 for section in self.sections if section.heading != PREAMBLE)

    @property
    def over_page_limit(self) -> bool:
        return self.words > PAGE_WORDS

    @property
    def long_sections(self) -> list[Section]:
        return [section for section in self.sections if section.words > SECTION_WORDS]

    @property
    def long_cells(self) -> list[LongCell]:
        return [cell for cell in self.cells if cell.words > CELL_WORDS]


def _is_h2(line: str) -> bool:
    stripped = line.lstrip()
    return HEADING.match(line) is not None and len(stripped) - len(stripped.lstrip("#")) == 2


def _cells(line: str) -> list[str]:
    parts = UNESCAPED_PIPE.split(line.strip())
    if parts and not parts[0].strip():
        parts = parts[1:]
    if parts and not parts[-1].strip():
        parts = parts[:-1]
    return [part.strip() for part in parts]


def measure_page(name: str, text: str) -> PageMeasure:
    page = PageMeasure(name)
    heading, heading_line, section_words = PREAMBLE, 1, 0
    for number, line, fenced in split_fences(text.splitlines()):
        words = len(line.split())
        if fenced:
            page.fenced_words += words
            page.fenced_lines += 1
            continue
        if _is_h2(line):
            page.sections.append(Section(heading, heading_line, section_words))
            match = HEADING.match(line)
            heading = match.group(1) if match else line.strip()
            heading_line, section_words = number, 0
        page.words += words
        section_words += words
        if line.lstrip().startswith("|"):
            cells = _cells(line)
            if cells and all(DELIMITER_CELL.match(cell) for cell in cells):
                continue
            page.cells.extend(
                LongCell(number, len(cell.split()))
                for cell in cells
                if len(cell.split()) > CELL_WORDS
            )
    page.sections.append(Section(heading, heading_line, section_words))
    if (
        len(page.sections) > 1
        and page.sections[0].heading == PREAMBLE
        and not page.sections[0].words
    ):
        page.sections.pop(0)
    return page


def measure_directory(directory: Path) -> list[PageMeasure]:
    return [
        measure_page(path.name, path.read_text(encoding="utf-8"))
        for path in sorted(directory.glob("*.md"))
        if path.name not in EXCLUDED_PAGES and path.is_file()
    ]


def render(pages: list[PageMeasure]) -> str:
    width = max((len(page.name) for page in pages), default=4)
    out = [
        f"{'page':<{width}}  {'words':>6}  {'fenced words':>12}  {'fenced lines':>12}  {'H2':>3}"
    ]
    out.extend(
        f"{page.name:<{width}}  {page.words:>6}  {page.fenced_words:>12}"
        f"  {page.fenced_lines:>12}  {page.h2_count:>3}"
        for page in pages
    )
    out.append("")
    out.append(f"Sections over {SECTION_WORDS} words")
    long_sections = [(page, section) for page in pages for section in page.long_sections]
    out.extend(
        f"{page.name}:{section.line}  {section.words}  {section.heading}"
        for page, section in long_sections
    )
    out.append("")
    out.append(f"Table cells over {CELL_WORDS} words")
    long_cells = [(page, cell) for page in pages for cell in page.long_cells]
    out.extend(f"{page.name}:{cell.line}  {cell.words}" for page, cell in long_cells)
    out.append("")
    over_pages = [page for page in pages if page.over_page_limit]
    out.append(
        f"pages {len(pages)}; over {PAGE_WORDS} words {len(over_pages)}; "
        f"sections over limit {len(long_sections)}; cells over limit {len(long_cells)}; "
        f"words {sum(page.words for page in pages)}; "
        f"fenced words {sum(page.fenced_words for page in pages)}"
    )
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Measure wiki page sizes.")
    parser.add_argument("--check", action="store_true", help="exit 1 when a limit is exceeded")
    parser.add_argument("directory", nargs="?", type=Path, default=Path("docs"))
    arguments = parser.parse_args(argv)
    if not arguments.directory.is_dir():
        print(f"{arguments.directory}: not a directory", file=sys.stderr)
        return 2
    pages = measure_directory(arguments.directory)
    print(render(pages))
    exceeded = any(page.over_page_limit or page.long_sections or page.long_cells for page in pages)
    return 1 if arguments.check and exceeded else 0


if __name__ == "__main__":
    raise SystemExit(main())
