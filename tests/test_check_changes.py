import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/check_changes.py"
FULL = {"quality", "evaluation", "native", "ubuntu", "fedora", "docs", "config"}


def classify(repo, *args):
    output = subprocess.check_output([sys.executable, SCRIPT, *args], cwd=repo)
    return json.loads(output)["checks"]


def test_local_comparison_covers_index_worktree_untracked_and_rename(tmp_path):
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True)

    git("init", "-q")
    (tmp_path / "README.md").touch()
    (tmp_path / "flake.nix").touch()
    git("add", ".")
    git("-c", "user.name=test", "-c", "user.email=test@example.org", "commit", "-qm", "base")
    git("mv", "README.md", "agent-skills.lock.toml")
    (tmp_path / "flake.nix").unlink()
    (tmp_path / "unknown").touch()
    checks = classify(tmp_path, "--base", "HEAD")
    assert set(checks) == FULL
    assert set(checks["docs"]) == {"README.md", "unknown"}
    assert set(checks["native"]) == {"flake.nix", "unknown"}
    assert "agent-skills.lock.toml" in checks["quality"]
    assert classify(tmp_path, "--base", "HEAD", "--head", "HEAD") == {}


def test_empty_or_unknown_base_selects_every_check(tmp_path):
    for base in ("", "unavailable"):
        assert set(classify(tmp_path, "--base", base)) == FULL


def test_classifier_changes_select_every_check(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=test",
            "-c",
            "user.email=test@example.org",
            "commit",
            "--allow-empty",
            "-qm",
            "base",
        ],
        cwd=tmp_path,
        check=True,
    )
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts/check_changes.py").touch()
    assert set(classify(tmp_path, "--base", "HEAD")) == FULL


def test_config_routing_distinguishes_app_content_from_link_inventory(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPT.parent))
    from check_changes import classify

    assert classify("config/zed/settings.json", "M") == {"config"}
    assert classify("config/zed/settings.json", "D") == FULL
    assert classify("config/zed/settings.json", "T") == FULL
    for source in ("git/config", "git/config.shared", "t3/settings.json", "codex/permissions.toml"):
        assert classify("config/" + source, "M") >= {"config", "quality", "native"}
    assert classify("config/fish/config.fish", "M") == {"shell", "ubuntu", "fedora"}
    assert classify("scripts/config_checks.py", "M") == FULL
    assert classify(".agents/skills/starship-config/scripts/test-config.sh", "M") == {
        "quality",
        "config",
    }


def test_opencode_edits_run_config_and_policy_but_inventory_changes_run_all(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPT.parent))
    from check_changes import classify

    for root in ("config/opencode", ".opencode"):
        for name in (
            "opencode.jsonc",
            "presets/muse-glimmer.json",
            "commands/swarm.md",
            "agents/worker.md",
        ):
            path = f"{root}/{name}"
            for status in ("A", "M"):
                assert classify(path, status) == {"config", "quality"}
            for status in ("D", "T"):
                assert classify(path, status) == FULL
