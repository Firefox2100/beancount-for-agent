import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "generate_docs.py"
ROOT = SCRIPT.parent.parent


def test_generated_reference_pages_are_current():
    spec = importlib.util.spec_from_file_location("generate_docs", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.main(["--check"]) == 0, "run `uv run python scripts/generate_docs.py` and commit the result"


def test_simplified_chinese_docs_cover_every_english_page():
    english = ROOT / "docs" / "docs"
    chinese = ROOT / "docs" / "i18n" / "zh-Hans" / "docusaurus-plugin-content-docs" / "current"
    english_pages = {path.relative_to(english) for path in english.rglob("*.md")}
    chinese_pages = {path.relative_to(chinese) for path in chinese.rglob("*.md")}
    assert chinese_pages == english_pages
