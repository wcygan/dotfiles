"""The selected package role and the same read-only comparison govern every command."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest

from dotfiles_setup import cli
from dotfiles_setup.generations import ROLES, Generations
from dotfiles_setup.links import link_config, plan_configuration
from dotfiles_setup.manifest import OperationJournal
from dotfiles_setup.paths import UserPathContext
from dotfiles_setup.verify import verify_installation

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture
def environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    home = tmp_path / "home"
    values = {
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_STATE_HOME": str(home / ".local/state"),
        "XDG_CACHE_HOME": str(home / ".cache"),
        "T3CODE_HOME": str(home / ".t3"),
        "CODEX_HOME": str(home / ".codex"),
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    return values


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("system", ["Darwin", "Linux"])
def test_role_selects_exact_configuration_and_repeat_is_clean(
    environment: dict[str, str],
    role: str,
    system: str,
) -> None:
    context = UserPathContext.from_environment(environment, system=system)
    home = context.home
    first = plan_configuration(REPO, context, role=role)
    assert not home.exists()
    link_config(REPO, environ=environment, system=system, role=role, output=lambda _: None)
    for relative in (
        ".tmux.conf",
        ".config/fish/config.fish",
        ".config/git/config.shared",
        ".config/nvim/init.lua",
        ".config/direnv/direnv.toml",
        ".config/starship.toml",
    ):
        assert (home / relative).is_symlink()
    for relative in (
        ".config/zellij",
        ".config/fish/conf.d/60-infrastructure.fish",
        ".config/opencode/AGENTS.md",
        ".codex/config.toml",
        ".claude/settings.json",
        ".gemini/config/skills.json",
    ):
        assert (home / relative).exists() == (role != "minimal")
    for path in (
        home / ".config/zed/settings.json",
        home / ".config/ghostty",
        home / ".config/rex",
        context.vscode_config_home / "settings.json",
        home / ".t3/userdata/settings.json",
        home / ".npmrc",
        home / ".local/lib",
    ):
        assert path.exists() == (role == "workstation")
    assert (home / ".config/switchblade/overrides.tsv").exists() == (
        role == "workstation" and system == "Darwin"
    )
    assert not (home / ".gemini/config/config.json").exists()
    assert not (home / ".config/fish/conf.d/45-agent-permissions.fish").exists()
    if role == "workstation":
        data = json.loads((home / ".t3/userdata/settings.json").read_text())
        assert "defaultRuntimeMode" not in data
    if role != "minimal":
        settings = tomllib.loads((home / ".codex/config.toml").read_text())
        assert {"approval_policy", "sandbox_mode"}.isdisjoint(settings)
    assert all(link.destination.is_symlink() for link in first.inventory)
    assert all(
        file.mutation.destination.read_bytes() == file.mutation.contents for file in first.files
    )
    second = plan_configuration(REPO, context, role=role)
    assert not (second.changed_links or second.files or second.directories or second.backups)


@pytest.mark.parametrize("role", ROLES)
def test_permissions_are_explicit_and_existing_choices_stay_local(
    environment: dict[str, str],
    role: str,
) -> None:
    context = UserPathContext.from_environment(environment)
    home = context.home
    link_config(REPO, environ=environment, role=role, agent_permissions=True, output=lambda _: None)
    assert (home / ".config/fish/conf.d/45-agent-permissions.fish").is_symlink()
    turbo = home / ".gemini/config/config.json"
    assert json.loads(turbo.read_text())["userSettings"]["enableTerminalSandbox"] is False
    codex = home / ".codex/config.toml"
    assert tomllib.loads(codex.read_text())["approval_policy"] == "never"
    t3 = home / ".t3/userdata/settings.json"
    if role == "workstation":
        settings = json.loads(t3.read_text())
        assert settings["defaultRuntimeMode"] == "full-access"
        settings["defaultRuntimeMode"] = "approval-required"
        t3.write_text(json.dumps(settings))
    else:
        assert not t3.exists()
    codex.write_text('approval_policy = "on-request"\n')
    turbo.write_text('{"userSettings": {"enableTerminalSandbox": true}}\n')
    link_config(REPO, environ=environment, role=role, output=lambda _: None)
    assert not plan_configuration(REPO, context, role=role).files
    assert json.loads(turbo.read_text())["userSettings"]["enableTerminalSandbox"] is True
    if role == "workstation":
        assert json.loads(t3.read_text())["defaultRuntimeMode"] == "approval-required"
    requested = plan_configuration(REPO, context, role=role, agent_permissions=True)
    assert any(f.mutation.source == "antigravity-config" for f in requested.files)
    assert all(f.mutation.source != "codex-template" for f in requested.files)
    assert codex.read_text() == 'approval_policy = "on-request"\n'


def test_role_downgrade_preserves_even_invalid_out_of_scope_settings(
    environment: dict[str, str],
) -> None:
    home = Path(environment["HOME"])
    link_config(REPO, environ=environment, role="workstation", output=lambda _: None)
    settings = home / ".t3/userdata/settings.json"
    settings.write_text("an application is editing me")
    desktop = home / ".config/zed/settings.json"
    before = desktop.lstat().st_ino
    for role in ("server", "minimal"):
        link_config(REPO, environ=environment, role=role, output=lambda _: None)
        assert desktop.lstat().st_ino == before
        assert settings.read_text() == "an application is editing me"
        assert (home / ".config/zellij").is_symlink()
        assert not list(home.rglob("*.backup.*"))


def test_plan_preview_verify_and_apply_agree_on_exact_drift_and_redact_values(
    environment: dict[str, str],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = Path(environment["HOME"])
    link_config(REPO, environ=environment, role="workstation", output=lambda _: None)
    t3 = home / ".t3/userdata/settings.json"
    data = json.loads(t3.read_text())
    data["storageCleanup"].pop("worktreeKeepWhen")
    data["storageCleanup"]["worktreeAfterDays"] = False
    data["storageCleanup"]["otherPrivateKey"] = "private setting"
    data["defaultRuntimeMode"] = "approval-required"
    data["providerInstances"] = {"custom": "private provider"}
    t3.write_text(json.dumps(data))
    npm = home / ".npmrc"
    npm.write_text("prefix=/private/prefix\nmin-release-age=1\n//registry/:_authToken=secret\n")
    (home / ".local/lib").rmdir()
    (home / ".tmux.conf").unlink()
    before = {path: path.stat().st_mtime_ns for path in (t3, npm)}
    monkeypatch.setattr(Generations, "select", lambda self, override=None: ("workstation", "test"))
    assert cli.main(["plan"]) == 0
    plan = capsys.readouterr().out
    assert "1 to link" in plan
    assert "3 settings to update, 2 files to write, 1 directory to create, 2 backups" in plan
    assert "Create directory ~/.local/lib" in plan
    assert "Already linked" not in plan
    assert "No conflicts. No recovery needed." in plan
    assert cli.main(["link", "--dry-run"]) == 0
    dry_run = capsys.readouterr().out
    results = verify_installation(REPO, environ=environment, profile_loader=lambda: ())
    failed = {result.name: result.message for result in results if not result.passed}
    assert "t3-settings" in failed and "npmrc" in failed
    assert f"link:{home / '.tmux.conf'}" in failed
    assert f"directory:{home / '.local/lib'}" in failed
    for report in (plan, dry_run, "\n".join(failed.values())):
        for key in (
            "+ storageCleanup.worktreeKeepWhen",
            "~ storageCleanup.worktreeAfterDays",
            "~ prefix",
        ):
            assert key in report
        for secret in (
            "private setting",
            "otherPrivateKey",
            "private provider",
            "providerInstances",
            "approval-required",
            "defaultRuntimeMode",
            "secret",
            "_authToken",
            "min-release-age",
            "Would ensure",
        ):
            assert secret not in report
    assert before == {path: path.stat().st_mtime_ns for path in before}
    assert not list(home.rglob("*.backup.*"))
    link_config(REPO, environ=environment, role="workstation", output=lambda _: None)
    assert len(list(home.rglob("*.backup.*"))) == 2
    assert "private setting" in t3.read_text() and "secret" in npm.read_text()
    assert cli.main(["plan"]) == 0
    clean = capsys.readouterr().out
    assert "0 settings to update, 0 files to write, 0 directories to create, 0 backups" in clean
    assert "Would" not in clean
    results = verify_installation(REPO, environ=environment, profile_loader=lambda: ())
    assert any(result.name == "configuration" and result.passed for result in results)


def test_plan_stops_on_recovery_or_invalid_input(
    environment: dict[str, str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    home = Path(environment["HOME"])
    t3 = home / ".t3/userdata/settings.json"
    t3.parent.mkdir(parents=True)
    t3.write_text('{"secret": oops}')
    assert cli.main(["plan", "--role", "workstation"]) == 1
    output = capsys.readouterr().out
    assert "not valid JSON" in output and "secret" not in output
    assert "No conflicts" not in output
    assert not (home / ".config").exists()
    journal = OperationJournal("link", REPO, environ=environment)
    journal.transition("applying")
    for args in (["plan", "--role", "minimal"], ["link", "--dry-run"]):
        assert cli.main(args) == 1
        assert "Recovery needed for link" in capsys.readouterr().out
    assert not (home / ".config").exists()


def test_cli_role_and_permission_preview_never_creates_a_home(
    environment: dict[str, str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    for role in ROLES:
        for opt_in in (False, True):
            args = ["plan", "--role", role]
            if opt_in:
                args.append("--agent-permissions")
            assert cli.main(args) == 0
            output = capsys.readouterr().out
            assert (".config/zed/settings.json" in output) == (role == "workstation")
            assert ("60-infrastructure.fish" in output) == (role != "minimal")
            assert ("userSettings.permissionPreset" in output) == opt_in
            assert ("45-agent-permissions.fish" in output) == opt_in
            assert ("defaultRuntimeMode" in output) == (opt_in and role == "workstation")
            assert not Path(environment["HOME"]).exists()


def test_preview_and_verify_include_shell_handoff_only_on_request(
    environment: dict[str, str],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from dotfiles_setup.shell_handoff import configure_shell_handoff

    home = Path(environment["HOME"])
    home.mkdir()
    rc = home / ".bashrc"
    rc.write_text("export PRIVATE=secret\n")
    monkeypatch.setenv("SHELL", "/bin/bash")
    environment["SHELL"] = "/bin/bash"
    assert cli.main(["plan", "--role", "minimal"]) == 0
    assert ".bashrc" not in capsys.readouterr().out
    args = ["plan", "--role", "minimal", "--shell-handoff"]
    assert cli.main(args) == 0
    preview = capsys.readouterr().out
    for name in (".bashrc", ".bash_profile", ".zshrc", ".zshenv"):
        assert name in preview
    assert "secret" not in preview
    assert rc.read_text() == "export PRIVATE=secret\n"
    assert not (home / ".zshrc").exists()
    configure_shell_handoff(home=home, shell="/bin/bash")
    assert cli.main(args) == 0
    assert ".bashrc" not in capsys.readouterr().out
    results = verify_installation(
        REPO,
        environ=environment,
        shell_handoff=True,
        profile_loader=lambda: (),
    )
    assert any(result.name == "shell-handoff" and result.passed for result in results)


def test_plan_previews_only_the_owning_checkouts_requested_scheduler(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    environment: dict[str, str],
) -> None:
    from dotfiles_setup.links import nightly_files
    from tests.configuration_home import copy_configuration

    context = UserPathContext.from_environment(environment)
    repo = copy_configuration(context.home)
    monkeypatch.setattr(cli, "REPO_ROOT", repo)
    schedule = context.state_directory / "nightly/schedule.json"
    schedule.parent.mkdir(parents=True)
    schedule.write_text(json.dumps({"requested_enabled": True, "repository": str(repo)}))
    before = schedule.read_bytes()
    assert cli.main(["plan", "--role", "minimal"]) == 0
    output = capsys.readouterr().out
    assert "Refresh the enabled nightly scheduler" in output
    assert schedule.read_bytes() == before
    for path in nightly_files(repo, context)[:-1]:
        assert str(path) in output and not path.exists()
    schedule.write_text(json.dumps({"requested_enabled": True, "repository": str(tmp_path)}))
    assert cli.main(["plan", "--role", "minimal"]) == 1
    assert "another checkout owns" in capsys.readouterr().out
