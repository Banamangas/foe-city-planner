from pathlib import Path

from scripts.release_notes import main, section

ROOT = Path(__file__).resolve().parent.parent

LOG = """# Changelog

## v1.0.1

- new thing

## v1.0.0

- first
"""


def test_section_returns_only_that_version():
    assert section(LOG, "v1.0.1") == "- new thing"
    assert section(LOG, "v1.0.0") == "- first"


def test_missing_or_empty_section_is_none():
    assert section(LOG, "v2.0.0") is None
    assert section(LOG, "v1.0") is None              # no prefix match
    assert section("## v3.0.0\n\n## v1.0.0\nx\n", "v3.0.0") is None


def test_main_fails_without_a_section(tmp_path, capsys):
    log = tmp_path / "CHANGELOG.md"
    log.write_text(LOG, encoding="utf-8")
    assert main(["v1.0.1", str(log)]) == 0
    assert capsys.readouterr().out.strip() == "- new thing"
    assert main(["v9.9.9", str(log)]) == 1


def test_repo_changelog_covers_the_released_versions():
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    for tag in ("v1.0.0", "v1.0.1"):
        assert section(text, tag)
