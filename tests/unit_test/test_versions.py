import importlib.util
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load():
    spec = importlib.util.spec_from_file_location("sync_versions", ROOT / "scripts" / "sync_versions.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_package_and_plugin_is_on_the_same_version():
    module = load()
    assert module.check(None) == []


def test_the_version_can_be_written_into_every_file_and_checked(tmp_path, monkeypatch):
    module = load()
    for path, _ in module.FILES:
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / path, target)
    monkeypatch.setattr(module, "ROOT", tmp_path)
    assert module.main(["1.2.3"]) == 0
    assert module.check("1.2.3") == []
    assert module.check("1.2.4") and "expected every file to be 1.2.4" in module.check("1.2.4")[0]
    (tmp_path / module.FILES[0][0]).write_text((tmp_path / module.FILES[0][0]).read_text().replace("1.2.3", "9.9.9"))
    assert "disagree" in module.check(None)[0]
    for bad in ("v1.2.3", "1.2", "latest"):
        assert module.main([bad]) == 2


def test_the_marketplace_files_state_no_version_of_their_own():
    for path in (".claude-plugin/marketplace.json", ".agents/plugins/marketplace.json"):
        assert '"version"' not in (ROOT / path).read_text(), f"{path} would disagree with the plugin's own version"


def test_the_formatting_of_a_manifest_survives_a_version_change(tmp_path, monkeypatch):
    module = load()
    path = module.FILES[4][0]
    target = tmp_path / path
    target.parent.mkdir(parents=True)
    shutil.copy(ROOT / path, target)
    monkeypatch.setattr(module, "ROOT", tmp_path)
    before = target.read_text()
    old = json.loads(before)["version"]
    module.write(path, "3.0.0")
    assert target.read_text() == before.replace(f'"version": "{old}"', '"version": "3.0.0"')
