"""Maintain the contents list at the top of wiki pages; standard library only."""

import argparse
import re
import sys
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

FENCE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
HEADING = re.compile(r"^ {0,3}#{1,6}[ \t]+(.+)$")
LINK_MARKUP = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")

CONTENTS_LABEL = "**Contents**"
MIN_SECTIONS = 4
SKIPPED_PAGES = frozenset({"Changelog.md", "Contributing.md", "_Sidebar.md", "_Footer.md"})
BULLET = "- "


@dataclass(frozen=True)
class Heading:
    level: int
    text: str
    slug: str


def split_fences(lines: list[str]) -> Iterator[tuple[int, str, bool]]:
    """Yield (line number, line, inside a fenced block) for every line."""
    fence: tuple[str, int] | None = None
    for number, line in enumerate(lines, start=1):
        marker = FENCE.match(line)
        if fence is None:
            if marker and not (marker.group(1)[0] == "`" and "`" in marker.group(2)):
                fence = (marker.group(1)[0], len(marker.group(1)))
                yield number, line, True
                continue
            yield number, line, False
            continue
        yield number, line, True
        if (
            marker
            and marker.group(1)[0] == fence[0]
            and len(marker.group(1)) >= fence[1]
            and not marker.group(2).strip()
        ):
            fence = None


def slug(heading: str) -> str:
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", heading)
    text = re.sub(r"<[^>]+>", "", text)
    text = text.replace("`", "").replace("*", "")
    return re.sub(r"[^\w\- ]", "", text.strip().lower()).replace(" ", "-")


def slugs(headings: list[str]) -> set[str]:
    seen: Counter[str] = Counter()
    found: set[str] = set()
    for heading in headings:
        base = slug(heading)
        found.add(base if seen[base] == 0 else f"{base}-{seen[base]}")
        seen[base] += 1
    return found


def heading_text(line: str) -> str | None:
    """Return an ATX heading's text without its closing sequence, or None for other lines."""
    match = HEADING.match(line)
    if match is None:
        return None
    text = match.group(1).rstrip(" \t")
    bare = text.rstrip("#")
    if bare != text and (not bare or bare[-1] in " \t"):
        text = bare.rstrip(" \t")
    return text


def _level(line: str) -> int:
    stripped = line.lstrip()
    return len(stripped) - len(stripped.lstrip("#"))


def headings(text: str) -> list[Heading]:
    seen: Counter[str] = Counter()
    found: list[Heading] = []
    for _, line, fenced in split_fences(text.splitlines()):
        if fenced:
            continue
        title = heading_text(line)
        if title is None:
            continue
        base = slug(title)
        suffixed = base if seen[base] == 0 else f"{base}-{seen[base]}"
        seen[base] += 1
        found.append(Heading(_level(line), title, suffixed))
    return found


def contents_block(text: str) -> str | None:
    return _render_block(text, "\n")


def _render_block(text: str, eol: str) -> str | None:
    sections = [heading for heading in headings(text) if heading.level == 2]
    if len(sections) < MIN_SECTIONS:
        return None
    bullets = [
        BULLET + "[" + LINK_MARKUP.sub(r"\1", heading.text) + "](#" + heading.slug + ")"
        for heading in sections
    ]
    return eol.join([CONTENTS_LABEL, "", *bullets, ""]) + eol


def _bare(line: str) -> str:
    parts = line.splitlines()
    return parts[0] if parts else ""


def _first_h2(bare: list[str]) -> int | None:
    for number, line, fenced in split_fences(bare):
        if not fenced and HEADING.match(line) is not None and _level(line) == 2:
            return number - 1
    return None


def _existing_block(bare: list[str], first_h2: int) -> tuple[int, int] | None:
    fenced_flags = [fenced for _, _, fenced in split_fences(bare[:first_h2])]
    label = next(
        (
            index
            for index in range(first_h2)
            if not fenced_flags[index] and bare[index].rstrip() == CONTENTS_LABEL
        ),
        None,
    )
    if label is None:
        return None
    index = label + 1
    while index < first_h2 and not bare[index].strip():
        index += 1
    start_bullets = index
    while index < first_h2 and bare[index].startswith(BULLET):
        index += 1
    if index == start_bullets:
        return None
    while index < first_h2 and not bare[index].strip():
        index += 1
    return label, index


def has_contents(text: str) -> bool:
    bare = [_bare(line) for line in text.splitlines(keepends=True)]
    first_h2 = _first_h2(bare)
    return first_h2 is not None and _existing_block(bare, first_h2) is not None


def add_contents(text: str) -> str:
    lines = text.splitlines(keepends=True)
    bare = [_bare(line) for line in lines]
    first_h2 = _first_h2(bare)
    if first_h2 is None:
        return text
    eol = "\r\n" if "\r\n" in text else "\n"
    block = _render_block(text, eol)
    if block is None:
        return text
    existing = _existing_block(bare, first_h2)
    if existing is not None:
        start, end = existing
        return "".join(lines[:start]) + block + "".join(lines[end:])
    prefix = "".join(lines[:first_h2])
    if first_h2 > 0 and bare[first_h2 - 1].strip():
        prefix += eol
    return prefix + block + "".join(lines[first_h2:])


def _refusals(directory: Path, files: list[Path]) -> list[str]:
    problems: list[str] = []
    if directory.is_symlink():
        problems.append(f"{directory}: directory is a symlink")
    resolved_directory = directory.resolve()
    for path in files:
        if path.is_symlink():
            problems.append(f"{path}: file is a symlink")
        elif path.resolve().parent != resolved_directory:
            problems.append(f"{path}: resolves outside the directory")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Insert contents lists into wiki pages.")
    parser.add_argument("directory", type=Path)
    directory: Path = parser.parse_args(argv).directory
    if not directory.is_dir():
        print(f"{directory}: not a directory", file=sys.stderr)
        return 2
    files = [
        path
        for path in sorted(directory.glob("*.md"))
        if path.name not in SKIPPED_PAGES and (path.is_symlink() or path.is_file())
    ]
    problems = _refusals(directory, files)
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    changes: list[tuple[Path, str]] = []
    for path in files:
        original = path.read_bytes().decode("utf-8")
        updated = add_contents(original)
        if updated != original:
            changes.append((path, updated))
    for path, updated in changes:
        path.write_bytes(updated.encode("utf-8"))
        print(path.name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
