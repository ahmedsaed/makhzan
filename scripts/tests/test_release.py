"""scripts/release.py: the changelog the Release workflow cuts releases from."""

import importlib.util
import sys
from datetime import date
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parent.parent / "release.py"
_spec = importlib.util.spec_from_file_location("release", _PATH)
release = importlib.util.module_from_spec(_spec)
sys.modules["release"] = release  # a dataclass looks its module up there
_spec.loader.exec_module(release)

TODAY = date(2026, 12, 8)

GOOD = """# Changelog

Intro, with a [link](x) and **bold** words.

## [Unreleased]

### Added

- Something not released yet.

## [1.1.0] — 2026-12-08

**Shops can claim their listings.**

### Added

- A claim form.

## [1.0.0] - 2026-11-30

**The first release.**
"""


def sections(text=GOOD):
    found = release.parse(text)
    release.check(found, TODAY)
    return found


def test_the_version_is_the_newest_dated_section_not_unreleased():
    assert [s.version for s in sections()] == ["1.1.0", "1.0.0"]


def test_the_notes_are_the_section_body():
    notes = release.find(sections(), "v1.1.0").body
    assert notes == "**Shops can claim their listings.**\n\n### Added\n\n- A claim form."


def test_the_real_changelog_can_be_released():
    found = release.parse(release.CHANGELOG.read_text(encoding="utf-8"))
    release.check(found, date.today())
    assert found[-1].version == "1.0.0"


@pytest.mark.parametrize(
    ("text", "error"),
    [
        (GOOD.replace("## [1.1.0] — 2026-12-08", "## 1.1.0 — 2026-12-08"), "neither"),
        (GOOD.replace("2026-12-08", "2026-13-08"), "not a date"),
        (GOOD.replace("[1.1.0]", "[0.9.0]"), "listed above"),
        (GOOD.replace("[1.1.0]", "[1.0.0]"), "listed above"),
        (GOOD.replace("2026-12-08", "2026-11-01"), "dated before"),
        (GOOD.replace("2026-12-08", "2026-12-10"), "in the future"),
        (GOOD.replace("**Shops can claim their listings.**\n\n", ""), "headline"),
        ("# Changelog\n\n## [Unreleased]\n", "nothing to release"),
    ],
)
def test_a_changelog_that_cannot_be_released_is_refused(text, error):
    with pytest.raises(release.ChangelogError, match=error):
        sections(text)


def test_a_day_ahead_is_allowed_for_cairo():
    sections(GOOD.replace("2026-12-08", "2026-12-09"))


def test_an_unknown_version_has_no_notes():
    with pytest.raises(release.ChangelogError, match="2.0.0"):
        release.find(sections(), "2.0.0")


def test_the_command_line(capsys, tmp_path):
    changelog = tmp_path / "CHANGELOG.md"
    changelog.write_text(GOOD.replace("2026-12-08", str(date.today())), encoding="utf-8")
    assert release.main(["--file", str(changelog), "version"]) == 0
    assert capsys.readouterr().out == "1.1.0\n"
    changelog.write_text("# Changelog\n", encoding="utf-8")
    assert release.main(["--file", str(changelog), "check"]) == 1
    assert "nothing to release" in capsys.readouterr().err
