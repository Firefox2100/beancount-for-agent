import datetime as dt
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

SAMPLE = """# Changelog

## [Unreleased]

### Added
- Something new.

## [0.9.0] - 2026-01-01

### Fixed
- An old bug.

[Unreleased]: https://example.test/compare/v0.9.0...HEAD
[0.9.0]: https://example.test/releases/v0.9.0
"""


def load():
    spec = importlib.util.spec_from_file_location("changelog", ROOT / "scripts" / "changelog.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_section_is_found_by_version_without_the_link_definitions():
    module = load()
    assert module.notes("0.9.0", SAMPLE) == "### Fixed\n- An old bug."
    assert module.notes("Unreleased", SAMPLE) == "### Added\n- Something new."
    with pytest.raises(SystemExit, match="no section for 2.0.0"):
        module.notes("2.0.0", SAMPLE)


def test_releasing_dates_the_unreleased_section_and_leaves_a_fresh_one(tmp_path, monkeypatch):
    module = load()
    file = tmp_path / "CHANGELOG.md"
    file.write_text(SAMPLE)
    monkeypatch.setattr(module, "CHANGELOG", file)
    file.write_text(module.release("1.0.0", dt.date(2026, 12, 1)))
    text = file.read_text()
    assert "## [Unreleased]\n\n## [1.0.0] - 2026-12-01\n\n### Added" in text
    assert module.notes("1.0.0") == "### Added\n- Something new."
    assert module.sections(text)["Unreleased"] == ""
    with pytest.raises(SystemExit, match="already has"):
        module.release("1.0.0")
    with pytest.raises(SystemExit, match="Unreleased section is empty"):
        module.release("1.0.1")


def test_the_real_changelog_has_an_unreleased_heading_and_every_released_section_has_notes():
    module = load()
    found = module.sections((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
    assert "Unreleased" in found
    for name, body in found.items():
        if name != "Unreleased":
            assert module.notes(name), name
