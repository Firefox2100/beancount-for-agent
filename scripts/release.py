"""Prepare a release: put one version into every package and the changelog. It commits and tags nothing.

    uv run python scripts/release.py 1.0.0

Afterwards review the diff, commit it, and push the tag `v1.0.0` when you want the release workflow to run. The tag is the
only trigger, and CI does not gate it.
"""

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    version = argv[0].removeprefix("v")
    for script, *args in (("sync_versions.py", version), ("changelog.py", "release", version), ("sync_versions.py", "--check", version), ("changelog.py", "check", version)):
        done = subprocess.run([sys.executable, str(HERE / script), *args], check=False)
        if done.returncode != 0:
            return done.returncode
    print(f"\nReady. Review `git diff`, commit, then: git tag v{version} && git push origin v{version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
