"""Keep every released package on the one version of the main project.

The service takes its version from the git tag (hatch-vcs). The plugins, the npm packages and the docs carry the same
number in their own files, because an installer reads it from there, so a release first writes the tag's version into
all of them (even those whose code did not change) and only then commits and tags.

    uv run python scripts/sync_versions.py 1.0.0        write 1.0.0 into every file
    uv run python scripts/sync_versions.py --check      every file holds the same version
    uv run python scripts/sync_versions.py --check 1.0.0  ... and it is 1.0.0 (what a release workflow runs on the tag)
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEMVER = re.compile(r"^\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?(\+[0-9A-Za-z.-]+)?$")

#: Every file that states a released version, as (path, JSON key path). Marketplace files carry none: they read the plugin's.
FILES = [
    ("docs/package.json", ("version",)),
    ("integrations/client/package.json", ("version",)),
    ("integrations/dsh/package.json", ("version",)),
    ("integrations/claude-code/package.json", ("version",)),
    ("integrations/claude-code/.claude-plugin/plugin.json", ("version",)),
    ("integrations/codex/package.json", ("version",)),
    ("integrations/codex/.codex-plugin/plugin.json", ("version",)),
]


def read(path: str) -> str:
    node = json.loads((ROOT / path).read_text(encoding="utf-8"))
    for key in dict(FILES)[path]:
        node = node[key]
    return node


def write(path: str, version: str) -> None:
    file = ROOT / path
    text = file.read_text(encoding="utf-8")
    # A targeted replacement keeps the file's own formatting (key order, indentation, inline arrays).
    updated, count = re.subn(r'("version"\s*:\s*")[^"]*(")', rf"\g<1>{version}\g<2>", text, count=1)
    if count != 1:
        raise SystemExit(f"{path}: no version field to update")
    file.write_text(updated, encoding="utf-8")


def versions() -> dict[str, str]:
    return {path: read(path) for path, _ in FILES}


def check(expected: str | None) -> list[str]:
    found = versions()
    problems = []
    distinct = sorted(set(found.values()))
    if len(distinct) > 1:
        problems.append("the files disagree: " + "; ".join(f"{path} is {version}" for path, version in found.items()))
    if expected is not None and distinct != [expected]:
        problems.append(f"expected every file to be {expected}, found {', '.join(distinct)}")
    for path, version in found.items():
        if not SEMVER.match(version):
            problems.append(f"{path}: {version!r} is not a semantic version")
    return problems


def main(argv: list[str]) -> int:
    if argv and argv[0] == "--check":
        problems = check(argv[1] if len(argv) > 1 else None)
        for problem in problems:
            print(problem, file=sys.stderr)
        if not problems:
            print(f"all {len(FILES)} files are at {next(iter(versions().values()))}")
        return 1 if problems else 0
    if len(argv) != 1 or not SEMVER.match(argv[0]):
        print("usage: sync_versions.py VERSION | --check [VERSION]   (VERSION such as 1.0.0, without a leading v)", file=sys.stderr)
        return 2
    for path, _ in FILES:
        write(path, argv[0])
    print(f"wrote {argv[0]} into {len(FILES)} files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
