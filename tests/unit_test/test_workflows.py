import re
from pathlib import Path

import yaml

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"


def load(name):
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def triggers(workflow):
    return workflow.get("on") or workflow.get(True)  # YAML reads a bare `on` as the boolean True


def test_every_action_is_pinned_by_its_full_commit_hash_with_a_version_comment():
    for path in WORKFLOWS.glob("*.y*ml"):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            match = re.search(r"uses:\s*(\S+)", line)
            if match and not match.group(1).startswith("./"):
                assert re.search(r"@[0-9a-f]{40}\s+#\s*v?\d", line), f"{path.name}:{number}: {line.strip()} is not pinned by a full hash with a version comment"


def test_a_release_is_a_tag_and_nothing_else_starts_it():
    release = load("release.yml")
    on = triggers(release)
    assert on["push"] == {"tags": ["v*"]}
    assert set(on) == {"push", "workflow_dispatch"}, "no branch, schedule or workflow_run trigger"


def test_the_release_neither_waits_for_ci_nor_reads_its_result():
    text = (WORKFLOWS / "release.yml").read_text(encoding="utf-8")
    assert "workflow_run" not in text
    jobs = load("release.yml")["jobs"]
    assert "ci" not in jobs
    for name, job in jobs.items():
        needs = job.get("needs", [])
        needs = [needs] if isinstance(needs, str) else needs
        assert set(needs) <= {"prepare", "python", "dsh"}, f"{name} depends on {needs}"


def test_the_publishing_jobs_do_not_depend_on_each_other():
    jobs = load("release.yml")["jobs"]
    for name in ("image", "npm", "github-release"):
        needs = jobs[name]["needs"]
        needs = [needs] if isinstance(needs, str) else needs
        assert not {"image", "npm", "github-release"} & set(needs), f"{name} would be blocked by another publisher failing"
    assert jobs["image"]["strategy"]["fail-fast"] is False


def test_ci_does_not_publish_and_does_not_run_on_tags():
    ci = load("ci.yml")
    on = triggers(ci)
    assert "tags" not in on.get("push", {})
    text = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
    assert "push: true" not in text and "npm publish" not in text and "gh release" not in text


def test_npm_publishing_uses_a_trusted_publisher_and_no_token():
    release = (WORKFLOWS / "release.yml").read_text(encoding="utf-8")
    job = load("release.yml")["jobs"]["npm"]
    assert job["permissions"]["id-token"] == "write" and "environment" not in job, "no GitHub environment is needed"
    assert "NPM_TOKEN" not in release and "NODE_AUTH_TOKEN" not in release
    assert 'npm publish "./dsh-beancount-${VERSION}.tgz"' in release
    assert "if ! npm publish" not in release, "a registry rejection must fail the npm job visibly"
