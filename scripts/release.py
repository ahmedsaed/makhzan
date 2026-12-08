#!/usr/bin/env python3
"""Reads CHANGELOG.md for the Release workflow (.github/workflows/release.yml).

    python3 scripts/release.py version        the version on main: the newest dated section
    python3 scripts/release.py notes 1.2.0    that section's body, the release notes
    python3 scripts/release.py check          refuse a changelog the workflow could not release

Standard library only: the workflow runs it on a bare runner, before any install.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

CHANGELOG = Path(__file__).resolve().parent.parent / "CHANGELOG.md"

#: `## [1.2.0] — 2026-12-08`: an em dash, as Keep a Changelog writes it; a hyphen is accepted too.
_RELEASED = re.compile(r"^## \[(\d+\.\d+\.\d+)\] [—-] (\d{4}-\d{2}-\d{2})\s*$")
_UNRELEASED = re.compile(r"^## \[Unreleased\]\s*$")
_HEADLINE = re.compile(r"^\*\*[^*].*\*\*\s*$")


class ChangelogError(ValueError):
    """CHANGELOG.md is not in the shape a release can be cut from."""


@dataclass(frozen=True)
class Section:
    version: str
    date: date
    body: str
    line: int

    @property
    def key(self) -> tuple[int, ...]:
        return tuple(int(part) for part in self.version.split("."))


def parse(text: str) -> list[Section]:
    """The released sections, in file order. Every `## ` heading must be one of the two shapes:
    a typo in one would otherwise make its section vanish, and the release with it."""
    sections: list[Section] = []
    current: tuple[str, date, int] | None = None
    lines: list[str] = []

    def close() -> None:
        if current is not None:
            version, when, line = current
            sections.append(Section(version, when, "\n".join(lines).strip(), line))

    for number, line in enumerate(text.splitlines(), start=1):
        if not line.startswith("## "):
            lines.append(line)
            continue
        close()
        current, lines = None, []
        if _UNRELEASED.match(line):
            continue
        match = _RELEASED.match(line)
        if not match:
            raise ChangelogError(
                f"line {number}: {line!r} is neither `## [Unreleased]` "
                "nor `## [x.y.z] — YYYY-MM-DD`"
            )
        try:
            when = date.fromisoformat(match[2])
        except ValueError as exc:
            raise ChangelogError(f"line {number}: {match[2]} is not a date") from exc
        current = (match[1], when, number)
    close()
    return sections


def check(sections: list[Section], today: date) -> None:
    if not sections:
        raise ChangelogError("no released section: nothing to release")
    for newer, older in zip(sections, sections[1:]):
        if newer.key <= older.key:
            raise ChangelogError(
                f"line {newer.line}: {newer.version} is listed above {older.version}; "
                "the newest version comes first, and each appears once"
            )
        if newer.date < older.date:
            raise ChangelogError(
                f"line {newer.line}: {newer.version} is dated before {older.version}"
            )
    for section in sections:
        # A day's slack: a section dated in Cairo can be a day ahead of the runner's UTC.
        if section.date > today + timedelta(days=1):
            raise ChangelogError(
                f"line {section.line}: {section.version} is dated {section.date}, in the future"
            )
        first = section.body.splitlines()[0] if section.body else ""
        if not _HEADLINE.match(first):
            raise ChangelogError(
                f"line {section.line}: {section.version} must open with a one-line bold headline"
            )


def find(sections: list[Section], version: str) -> Section:
    for section in sections:
        if section.version == version.removeprefix("v"):
            return section
    raise ChangelogError(f"{version} has no section in CHANGELOG.md")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("version")
    notes = commands.add_parser("notes")
    notes.add_argument("version")
    commands.add_parser("check")
    parser.add_argument("--file", type=Path, default=CHANGELOG)
    args = parser.parse_args(argv)

    try:
        sections = parse(args.file.read_text(encoding="utf-8"))
        check(sections, date.today())
        if args.command == "version":
            print(sections[0].version)
        elif args.command == "notes":
            print(find(sections, args.version).body)
        else:
            print(f"CHANGELOG.md ok: {sections[0].version} is the newest of {len(sections)}")
    except ChangelogError as exc:
        print(f"CHANGELOG.md: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
