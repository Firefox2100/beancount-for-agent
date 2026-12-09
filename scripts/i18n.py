"""Maintain the web interface's translations (Babel is a development dependency; the service reads the compiled `.mo`).

    uv run python scripts/i18n.py extract    # find the strings in the templates and code, update every language's .po
    uv run python scripts/i18n.py compile    # write the .mo files the service reads
    uv run python scripts/i18n.py check      # fail if a .mo is stale or a string has no translation

Translate by editing `src/beancount_mcp/ui/locale/<language>/LC_MESSAGES/messages.po`, then compile and commit both files.
"""

import subprocess
import sys
import tempfile
import tomllib
from io import BytesIO
from pathlib import Path

from babel.messages.mofile import write_mo
from babel.messages.pofile import read_po

ROOT = Path(__file__).resolve().parent.parent
LOCALE = ROOT / "src" / "beancount_mcp" / "ui" / "locale"
POT = LOCALE / "messages.pot"
LANGUAGES = ("zh_Hans",)
KEYWORDS = ("-k", "_", "-k", "_N", "-k", "gettext_", "-k", "ngettext_:1,2", "-k", "say")
SOURCE = ROOT / "src" / "beancount_mcp"


def babel(*args: str) -> None:
    subprocess.run([sys.executable, "-m", "babel.messages.frontend", *args], cwd=ROOT, check=True)


def data_texts() -> list[str]:
    """Prose that lives in data files (the tax rates' caveats), which the extractor cannot read; the service registers it with `messages.static`."""
    found: list[str] = []
    for path in sorted(SOURCE.rglob("*.toml")):
        for year in tomllib.loads(path.read_text(encoding="utf-8")).get("years", {}).values():
            found += year.get("unverified", [])
    return found


def extract() -> None:
    """Messages from the templates and every module that writes text for a person (`say`), plus the data files' prose."""
    with tempfile.TemporaryDirectory() as folder:
        shutil_target = Path(folder) / "data_messages.py"
        shutil_target.write_text("".join(f"say({text!r})\n" for text in sorted(set(data_texts()))), encoding="utf-8", newline="\n")
        babel("extract", "-F", "babel.cfg", *KEYWORDS, "--no-location", "--sort-output", "-o", str(POT), str(SOURCE), folder)
    for language in LANGUAGES:
        target = LOCALE / language / "LC_MESSAGES" / "messages.po"
        if target.exists():
            babel("update", "-i", str(POT), "-d", str(LOCALE), "-l", language, "--no-fuzzy-matching")
        else:
            babel("init", "-i", str(POT), "-d", str(LOCALE), "-l", language)


def compiled(language: str) -> bytes:
    with (LOCALE / language / "LC_MESSAGES" / "messages.po").open("rb") as handle:
        catalogue = read_po(handle, locale=language)
    out = BytesIO()
    write_mo(out, catalogue)
    return out.getvalue()


def compile_all() -> None:
    for language in LANGUAGES:
        (LOCALE / language / "LC_MESSAGES" / "messages.mo").write_bytes(compiled(language))
        print(f"compiled {language}")


def missing(language: str) -> list[str]:
    with (LOCALE / language / "LC_MESSAGES" / "messages.po").open("rb") as handle:
        catalogue = read_po(handle, locale=language)
    return [m.id if isinstance(m.id, str) else m.id[0] for m in catalogue if m.id and (not m.string or m.fuzzy or (isinstance(m.string, (list, tuple)) and not all(m.string)))]


def check() -> int:
    bad = 0
    for language in LANGUAGES:
        mo = LOCALE / language / "LC_MESSAGES" / "messages.mo"
        if not mo.exists() or mo.read_bytes() != compiled(language):
            print(f"{language}: messages.mo is stale; run `scripts/i18n.py compile`")
            bad = 1
        for message in missing(language):
            print(f"{language}: not translated: {message[:80]!r}")
            bad = 1
    return bad


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) == 2 else ""
    if command == "extract":
        extract()
    elif command == "compile":
        compile_all()
    elif command == "check":
        raise SystemExit(check())
    else:
        print(__doc__, file=sys.stderr)
        raise SystemExit(2)
