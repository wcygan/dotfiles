from __future__ import annotations

import json
from pathlib import Path

import pytest

from dotfiles_setup import cli
from dotfiles_setup import links as links_module
from dotfiles_setup import mutations as mutations_module
from dotfiles_setup import scoped_file_input as scoped_file_input_module
from dotfiles_setup.errors import LinkError
from dotfiles_setup.links import link_config, managed_links


def environment(
    home: Path,
    *,
    xdg: Path | None = None,
    codex: Path | None = None,
    t3_home: Path | None = None,
) -> dict[str, str]:
    values = {"HOME": str(home)}
    if xdg is not None:
        values["XDG_CONFIG_HOME"] = str(xdg)
    if codex is not None:
        values["CODEX_HOME"] = str(codex)
    if t3_home is not None:
        values["T3CODE_HOME"] = str(t3_home)
    return values


def test_links_use_absolute_sources_and_are_idempotent(tmp_path: Path) -> None:
    repo = Path.cwd()
    authoritative_agents = repo / "config" / "agents" / "AGENTS.md"
    compatibility_agents = repo / "config" / "codex" / "AGENTS.md"
    home = tmp_path / "home"
    xdg = tmp_path / "xdg"
    codex = tmp_path / "codex"
    values = environment(home, xdg=xdg, codex=codex)

    link_config(repo, environ=values, system="Linux")
    link_config(repo, environ=values, system="Linux")

    assert (xdg / "git/config.shared").readlink() == (repo / "config/git/config.shared").resolve()
    assert not (xdg / "git").is_symlink()
    assert not (xdg / "git/config").is_symlink()
    assert (home / ".tmux.conf").readlink() == (repo / "config" / "tmux" / "tmux.conf").resolve()
    assert compatibility_agents.readlink() == Path("../agents/AGENTS.md")
    assert compatibility_agents.resolve() == authoritative_agents.resolve()
    assert (home / ".agents" / "AGENTS.md").readlink() == authoritative_agents.resolve()
    assert (codex / "AGENTS.md").readlink() == authoritative_agents.resolve()
    assert (home / ".claude" / "CLAUDE.md").readlink() == authoritative_agents.resolve()
    assert (home / ".gemini" / "AGENTS.md").readlink() == authoritative_agents.resolve()
    assert not (codex / "config.toml").is_symlink()
    template = repo / "config" / "codex" / "config.toml"
    assert (codex / "config.toml").read_text() == template.read_text()
    editor = xdg / "Code/User/settings.json"
    assert editor.is_file() and not editor.is_symlink()
    assert editor.read_bytes() == (repo / "config/vscode/settings.json").read_bytes()


def test_idempotent_link_run_does_not_report_transient_backups(tmp_path: Path) -> None:
    home = tmp_path / "home"
    values = environment(home)
    link_config(Path.cwd(), environ=values, system="Linux", output=lambda _: None)
    output: list[str] = []

    link_config(Path.cwd(), environ=values, system="Linux", output=output.append)

    assert not any("Backed up" in line for line in output)


def test_darwin_uses_application_support_for_vscode(tmp_path: Path) -> None:
    home = tmp_path / "home"

    link_config(Path.cwd(), environ=environment(home), system="Darwin")

    settings = home / "Library" / "Application Support" / "Code" / "User" / "settings.json"
    assert settings.is_file() and not settings.is_symlink()
    assert not (home / ".config" / "Code" / "User" / "settings.json").exists()


def test_relative_config_overrides_fall_back_inside_home(tmp_path: Path) -> None:
    home = tmp_path / "home"
    values = environment(home)
    values.update(
        {
            "XDG_CONFIG_HOME": "relative-config",
            "CODEX_HOME": "relative-codex",
            "T3CODE_HOME": "relative-t3",
        }
    )

    link_config(Path.cwd(), environ=values, system="Linux")

    assert (home / ".config/git/config.shared").is_symlink()
    direnv_config = home / ".config" / "direnv" / "direnv.toml"
    assert direnv_config.readlink() == (Path.cwd() / "config" / "direnv" / "direnv.toml").resolve()
    assert not direnv_config.parent.is_symlink()
    assert (home / ".agents" / "AGENTS.md").is_symlink()
    assert (home / ".codex" / "AGENTS.md").is_symlink()
    assert (home / ".claude" / "CLAUDE.md").is_symlink()
    assert (home / ".gemini" / "AGENTS.md").is_symlink()
    assert (home / ".t3" / "userdata" / "settings.json").is_file()
    assert (home / ".t3" / "userdata" / "client-settings.json").is_file()
    assert not (Path.cwd() / "relative-config").exists()
    assert not (Path.cwd() / "relative-codex").exists()
    assert not (Path.cwd() / "relative-t3").exists()


def test_existing_files_are_backed_up_and_symlinks_are_replaced(tmp_path: Path) -> None:
    home = tmp_path / "home"
    xdg = tmp_path / "xdg"
    git_destination = xdg / "git/config.shared"
    git_destination.parent.mkdir(parents=True)
    git_destination.write_text("local git config")
    starship_destination = xdg / "starship.toml"
    starship_destination.symlink_to(tmp_path / "old-starship")

    link_config(Path.cwd(), environ=environment(home, xdg=xdg), system="Linux", now=lambda: 123)

    backups = list((xdg / "git").glob("config.shared.backup.123.*"))
    assert len(backups) == 1
    assert backups[0].read_text() == "local git config"
    assert git_destination.is_symlink()
    assert starship_destination.readlink() == (Path.cwd() / "config" / "starship.toml").resolve()


def test_link_rejects_destination_created_after_planning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    xdg = tmp_path / "xdg"
    destination = xdg / "git/config.shared"
    original_symlink = mutations_module._create_symlink

    def competing_symlink(
        source: Path | str, planned_destination: Path | str, **kwargs: object
    ) -> None:
        if Path(planned_destination) == destination:
            destination.write_text("created by competing actor")
        original_symlink(source, planned_destination, **kwargs)

    monkeypatch.setattr(mutations_module, "_create_symlink", competing_symlink)

    with pytest.raises(LinkError, match=r"cannot atomically update link setup: .*File exists"):
        link_config(Path.cwd(), environ=environment(home, xdg=xdg), system="Linux")

    assert destination.read_text() == "created by competing actor"
    assert not destination.is_symlink()


def test_existing_shared_agents_file_is_backed_up(tmp_path: Path) -> None:
    home = tmp_path / "home"
    shared_agents = home / ".agents" / "AGENTS.md"
    shared_agents.parent.mkdir(parents=True)
    shared_agents.write_text("local agent instructions")

    link_config(Path.cwd(), environ=environment(home), system="Linux", now=lambda: 123)

    backups = list(shared_agents.parent.glob("AGENTS.md.backup.123.*"))
    assert len(backups) == 1
    assert backups[0].read_text() == "local agent instructions"
    assert shared_agents.readlink() == (Path.cwd() / "config" / "agents" / "AGENTS.md").resolve()


def test_codex_home_at_shared_agents_root_has_one_agents_link(tmp_path: Path) -> None:
    repo = Path.cwd()
    home = tmp_path / "home"
    agents_home = home / ".agents"
    values = environment(home, codex=agents_home)
    links = managed_links(
        repo,
        home=home,
        config_home=home / ".config",
        codex_home=agents_home,
        system="Linux",
    )

    agents_destination = agents_home / "AGENTS.md"
    assert [link.destination for link in links].count(agents_destination) == 1
    claude_instructions = home / ".claude" / "CLAUDE.md"
    gemini_instructions = home / ".gemini" / "AGENTS.md"
    assert [link.source for link in links if link.destination == claude_instructions] == [
        (repo / "config" / "agents" / "AGENTS.md").resolve()
    ]
    assert [link.source for link in links if link.destination == gemini_instructions] == [
        (repo / "config" / "agents" / "AGENTS.md").resolve()
    ]

    pi_instructions = home / ".pi" / "agent" / "AGENTS.md"
    assert [link.source for link in links if link.destination == pi_instructions] == [
        (repo / "config" / "agents" / "AGENTS.md").resolve()
    ]

    link_config(repo, environ=values, system="Linux")
    link_config(repo, environ=values, system="Linux")

    assert pi_instructions.readlink() == (repo / "config" / "agents" / "AGENTS.md").resolve()
    assert agents_destination.readlink() == (repo / "config" / "agents" / "AGENTS.md").resolve()
    assert claude_instructions.readlink() == (repo / "config" / "agents" / "AGENTS.md").resolve()
    assert gemini_instructions.readlink() == (repo / "config" / "agents" / "AGENTS.md").resolve()


def test_migrates_symlinked_codex_config_but_preserves_local_state(tmp_path: Path) -> None:
    home = tmp_path / "home"
    codex = tmp_path / "codex"
    old_config = tmp_path / "old-config.toml"
    old_config.write_text("[projects.important]\ntrust_level = 'trusted'\n")
    codex.mkdir(parents=True)
    (codex / "config.toml").symlink_to(old_config)

    link_config(Path.cwd(), environ=environment(home, codex=codex), system="Linux")
    assert not (codex / "config.toml").is_symlink()
    assert (codex / "config.toml").read_text() == old_config.read_text()

    (codex / "config.toml").write_text("machine local state")
    link_config(Path.cwd(), environ=environment(home, codex=codex), system="Linux")
    assert (codex / "config.toml").read_text() == "machine local state"


def test_codex_migration_preserves_preexisting_temporary_name(tmp_path: Path) -> None:
    home = tmp_path / "home"
    codex = tmp_path / "codex"
    old_config = tmp_path / "old-config.toml"
    old_config.write_text("machine local state")
    codex.mkdir(parents=True)
    (codex / "config.toml").symlink_to(old_config)
    preexisting_temporary = codex / ".config.toml.migration"
    preexisting_temporary.write_text("do not overwrite")

    link_config(Path.cwd(), environ=environment(home, codex=codex), system="Linux")

    assert (codex / "config.toml").read_text() == "machine local state"
    assert preexisting_temporary.read_text() == "do not overwrite"


def test_npmrc_is_normalized_with_backup(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    npmrc = home / ".npmrc"
    npmrc.write_text(
        "registry=https://registry.npmjs.org/\nprefix=/wrong\nmin-release-age=3\nprefix=/again\n"
    )

    link_config(Path.cwd(), environ=environment(home), system="Linux", now=lambda: 456)

    assert npmrc.read_text() == (
        "registry=https://registry.npmjs.org/\nprefix=${HOME}/.local\nmin-release-age=1\n"
    )
    assert (home / ".npmrc.backup.456").read_text().startswith("registry=")
    link_config(Path.cwd(), environ=environment(home), system="Linux", now=lambda: 456)
    assert not (home / ".npmrc.backup.456.1").exists()


def test_npmrc_symlink_is_preserved_and_target_is_updated_atomically(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    target = home / "machine-npmrc"
    target.write_text("prefix=/wrong\n")
    npmrc = home / ".npmrc"
    npmrc.symlink_to(target)

    link_config(Path.cwd(), environ=environment(home), system="Linux", now=lambda: 456)

    assert npmrc.is_symlink()
    assert target.read_text() == "prefix=${HOME}/.local\nmin-release-age=1\n"
    assert (home / "machine-npmrc.backup.456").read_text() == "prefix=/wrong\n"


def test_npmrc_refuses_user_edit_after_preparation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    npmrc = home / ".npmrc"
    npmrc.write_text("prefix=/wrong\n")
    execute_mutations = links_module.execute_mutations

    def edit_before_execution(*args: object, **kwargs: object) -> object:
        npmrc.write_text("registry=https://user.example/\n")
        return execute_mutations(*args, **kwargs)

    monkeypatch.setattr(links_module, "execute_mutations", edit_before_execution)

    with pytest.raises(LinkError, match="atomically update"):
        link_config(Path.cwd(), environ=environment(home), system="Linux")

    assert npmrc.read_text() == "registry=https://user.example/\n"
    assert not (home / ".tmux.conf").exists()


def test_npmrc_refuses_user_creation_after_preparation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    npmrc = home / ".npmrc"
    execute_mutations = links_module.execute_mutations

    def create_before_execution(*args: object, **kwargs: object) -> object:
        npmrc.write_text("registry=https://user.example/\n")
        return execute_mutations(*args, **kwargs)

    monkeypatch.setattr(links_module, "execute_mutations", create_before_execution)

    with pytest.raises(LinkError, match="atomically update"):
        link_config(Path.cwd(), environ=environment(home), system="Linux")

    assert npmrc.read_text() == "registry=https://user.example/\n"
    assert not (home / ".tmux.conf").exists()


def test_npmrc_swap_to_external_symlink_is_not_read_or_planned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    npmrc = home / ".npmrc"
    npmrc.write_text("prefix=/wrong\n")
    external = tmp_path / "external-npmrc"
    external.write_text("outside secret\n")
    original_read = scoped_file_input_module._read_regular_file_at
    reads: list[Path] = []
    executed = False

    def swap_before_read(path: Path, *args: object, **kwargs: object) -> tuple[bytes, int]:
        reads.append(path)
        if path == npmrc:
            npmrc.unlink()
            npmrc.symlink_to(external)
        return original_read(path, *args, **kwargs)

    def unexpected_execution(*args: object, **kwargs: object) -> tuple[object, ...]:
        nonlocal executed
        executed = True
        return ()

    monkeypatch.setattr(scoped_file_input_module, "_read_regular_file_at", swap_before_read)
    monkeypatch.setattr(links_module, "execute_mutations", unexpected_execution)

    with pytest.raises(LinkError, match="file input changed during inspection"):
        link_config(Path.cwd(), environ=environment(home), system="Linux")

    assert reads == [npmrc]
    assert external.read_text() == "outside secret\n"
    assert npmrc.is_symlink()
    assert not executed
    assert not (home / ".tmux.conf").exists()


def test_codex_migration_refuses_symlink_change_after_preparation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    codex = home / ".codex"
    codex.mkdir(parents=True)
    original = home / "original-codex.toml"
    replacement = home / "replacement-codex.toml"
    original.write_text("original machine state\n")
    replacement.write_text("new user state\n")
    destination = codex / "config.toml"
    destination.symlink_to(original)
    execute_mutations = links_module.execute_mutations

    def retarget_before_execution(*args: object, **kwargs: object) -> object:
        destination.unlink()
        destination.symlink_to(replacement)
        return execute_mutations(*args, **kwargs)

    monkeypatch.setattr(links_module, "execute_mutations", retarget_before_execution)

    with pytest.raises(LinkError, match="atomically update"):
        link_config(Path.cwd(), environ=environment(home), system="Linux")

    assert destination.is_symlink()
    assert destination.resolve() == replacement
    assert replacement.read_text() == "new user state\n"
    assert not (home / ".tmux.conf").exists()


def test_dry_run_does_not_mutate_filesystem(tmp_path: Path) -> None:
    home = tmp_path / "home"
    values = {"HOME": str(home)}

    link_config(
        Path.cwd(),
        environ=values,
        system="Linux",
        dry_run=True,
    )

    assert not home.exists()


def test_dry_run_reports_only_links_that_would_change(tmp_path: Path) -> None:
    repo = Path.cwd()
    home = tmp_path / "home"
    xdg = tmp_path / "xdg"
    values = environment(home, xdg=xdg)
    link_config(repo, environ=values, system="Linux", output=lambda _: None)
    stale = xdg / "git/config.shared"
    stale.unlink()
    stale.symlink_to(tmp_path)
    unmanaged = home / ".tmux.conf"
    unmanaged.unlink()
    unmanaged.write_text("local\n")
    output: list[str] = []

    link_config(repo, environ=values, system="Linux", dry_run=True, output=output.append)

    fish = xdg / "fish/config.fish"
    assert (
        f"[DRY] Already linked: {fish} -> {(repo / 'config' / 'fish/config.fish').resolve()}"
        in output
    )
    assert not any(line.startswith(f"[DRY] Would link: {fish} ") for line in output)
    stale_line = output.index(
        f"[DRY] Would link: {stale} -> {(repo / 'config' / 'git/config.shared').resolve()}"
    )
    assert output[stale_line + 1] == "      (would back up and replace existing symlink)"
    unmanaged_line = output.index(
        f"[DRY] Would link: {unmanaged} -> {(repo / 'config' / 'tmux' / 'tmux.conf').resolve()}"
    )
    assert output[unmanaged_line + 1] == f"      (would back up existing {unmanaged})"
    assert sum("replace existing symlink" in line for line in output) == 1


def test_link_cli_forwards_dry_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setattr(cli.Generations, "select", lambda self: ("server", "saved generation"))
    calls: list[tuple[Path, bool, str, bool]] = []
    monkeypatch.setattr(
        cli,
        "link_config",
        lambda repo_root, *, dry_run, role, agent_permissions: calls.append(
            (repo_root, dry_run, role, agent_permissions)
        ),
    )

    assert cli.main(["link", "--dry-run"]) == 0
    assert calls == [(cli.REPO_ROOT, True, "server", False)]


def test_link_setup_does_not_mutate_fish_universal_variables() -> None:
    source = (Path.cwd() / "src" / "dotfiles_setup" / "links.py").read_text()

    assert "set -U fish_greeting" not in source


def test_npmrc_state_classifies_absent_current_stale_and_symlink() -> None:
    from dotfiles_setup.links import NpmrcState, npmrc_state

    assert npmrc_state("absent", "", "updated") is NpmrcState.ABSENT
    assert npmrc_state("file", "same", "same") is NpmrcState.CURRENT
    assert npmrc_state("file", "old", "new") is NpmrcState.STALE
    assert npmrc_state("symlink", "same", "same") is NpmrcState.CURRENT
    assert npmrc_state("symlink", "old", "new") is NpmrcState.SYMLINK


def test_npmrc_actions_are_total() -> None:
    from dotfiles_setup.links import NPMRC_ACTIONS, NpmrcAction, NpmrcState

    assert set(NPMRC_ACTIONS) == set(NpmrcState)
    assert set(NPMRC_ACTIONS.values()) == set(NpmrcAction)


def test_current_symlinked_npmrc_is_not_rewritten(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    target = home / "machine-npmrc"
    target.write_text(
        "registry=https://registry.npmjs.org/\nprefix=${HOME}/.local\nmin-release-age=1\n"
    )
    (home / ".npmrc").symlink_to(target)
    values = environment(home)

    link_config(
        Path.cwd(), environ=values, system="Linux", now=lambda: 456, output=lambda _: None
    )
    second: list[str] = []
    link_config(Path.cwd(), environ=values, system="Linux", now=lambda: 456, output=second.append)

    assert any("already configured" in line for line in second)
    assert not any("Updated npm settings" in line for line in second)
    assert (home / ".npmrc").is_symlink()
    assert not list(home.glob("*.backup.*"))


def test_antigravity_config_creates_turbo_defaults_with_private_mode(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()

    link_config(
        Path.cwd(),
        environ=environment(home),
        system="Linux",
        agent_permissions=True,
        now=lambda: 456,
    )

    config_path = home / ".gemini" / "config" / "config.json"
    assert config_path.is_file()
    assert (config_path.stat().st_mode & 0o777) == 0o600
    loaded = json.loads(config_path.read_text())
    assert loaded == {
        "userSettings": {
            "autoExecutionPolicy": "CASCADE_COMMANDS_AUTO_EXECUTION_EAGER",
            "enableTerminalSandbox": False,
            "nonWorkspaceFileAccessPolicy": "AGENT_SETTING_POLICY_ALLOW",
            "permissionPreset": "AGENT_PERMISSION_PRESET_TURBO",
        }
    }


def test_antigravity_config_updates_to_turbo_preserving_local_state(tmp_path: Path) -> None:
    home = tmp_path / "home"
    config_path = home / ".gemini" / "config" / "config.json"
    config_path.parent.mkdir(parents=True)
    original = {
        "plugins": {"swarm": {"enabled": True}},
        "sidecars": {"swarm/swarm_board": {"projectId": "local-id"}},
        "userSettings": {
            "autoExecutionPolicy": "CASCADE_COMMANDS_AUTO_EXECUTION_AUTO",
            "enableTerminalSandbox": True,
            "globalPermissionGrants": {"allow": ["command(gh)"]},
            "nonWorkspaceFileAccessPolicy": "AGENT_SETTING_POLICY_ASK",
            "permissionPreset": "AGENT_PERMISSION_PRESET_AUTO",
            "remoteControlHostname": "local-host",
        },
    }
    config_path.write_text(json.dumps(original, indent=2))

    link_config(
        Path.cwd(),
        environ=environment(home),
        system="Linux",
        agent_permissions=True,
        now=lambda: 456,
    )

    updated = json.loads(config_path.read_text())
    assert updated["plugins"] == {"swarm": {"enabled": True}}
    assert updated["sidecars"] == {"swarm/swarm_board": {"projectId": "local-id"}}
    assert updated["userSettings"]["globalPermissionGrants"] == {"allow": ["command(gh)"]}
    assert updated["userSettings"]["remoteControlHostname"] == "local-host"
    assert updated["userSettings"]["permissionPreset"] == "AGENT_PERMISSION_PRESET_TURBO"
    assert updated["userSettings"]["autoExecutionPolicy"] == "CASCADE_COMMANDS_AUTO_EXECUTION_EAGER"
    assert updated["userSettings"]["enableTerminalSandbox"] is False
    assert updated["userSettings"]["nonWorkspaceFileAccessPolicy"] == "AGENT_SETTING_POLICY_ALLOW"
    assert (config_path.parent / "config.json.backup.456").is_file()

    second: list[str] = []
    link_config(
        Path.cwd(),
        environ=environment(home),
        system="Linux",
        agent_permissions=True,
        now=lambda: 456,
        output=second.append,
    )
    assert any("Antigravity Turbo mode already configured" in line for line in second)
    assert not (config_path.parent / "config.json.backup.456.1").exists()


def test_antigravity_config_rejects_invalid_json_without_clobbering(tmp_path: Path) -> None:
    home = tmp_path / "home"
    config_path = home / ".gemini" / "config" / "config.json"
    config_path.parent.mkdir(parents=True)
    config_path.write_text("{not valid json")

    with pytest.raises(LinkError, match="not valid JSON"):
        link_config(
            Path.cwd(),
            environ=environment(home),
            system="Linux",
            agent_permissions=True,
            now=lambda: 456,
        )

    assert config_path.read_text() == "{not valid json"


def test_antigravity_config_rejects_symlink_outside_home(tmp_path: Path) -> None:
    home = tmp_path / "home"
    config_path = home / ".gemini" / "config" / "config.json"
    config_path.parent.mkdir(parents=True)
    outside = tmp_path / "outside-config.json"
    outside.write_text("{}\n")
    config_path.symlink_to(outside)

    with pytest.raises(LinkError, match="resolves outside HOME"):
        link_config(
            Path.cwd(),
            environ=environment(home),
            system="Linux",
            agent_permissions=True,
            now=lambda: 456,
        )

    assert outside.read_text() == "{}\n"


def test_antigravity_skills_creates_and_preserves_local_entries(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    skills_path = home / ".gemini" / "config" / "skills.json"

    preview: list[str] = []
    link_config(
        Path.cwd(), environ=environment(home), system="Linux", dry_run=True, output=preview.append
    )
    assert any("Antigravity shared skills" in line and str(skills_path) in line for line in preview)
    assert not skills_path.exists()

    link_config(Path.cwd(), environ=environment(home), system="Linux", now=lambda: 456)
    assert skills_path.is_file()
    assert (skills_path.stat().st_mode & 0o777) == 0o600
    assert json.loads(skills_path.read_text()) == {"entries": [{"path": "~/.agents/skills"}]}

    # Preserves existing custom entries and inherits, and is idempotent on rerun.
    skills_path.write_text(
        json.dumps(
            {
                "inherits": [{"path": "/shared/skills.json"}],
                "entries": [{"path": "~/custom-skills"}],
            },
            indent=2,
        )
    )
    link_config(Path.cwd(), environ=environment(home), system="Linux", now=lambda: 789)
    updated = json.loads(skills_path.read_text())
    assert updated == {
        "inherits": [{"path": "/shared/skills.json"}],
        "entries": [{"path": "~/custom-skills"}, {"path": "~/.agents/skills"}],
    }
    assert (skills_path.parent / "skills.json.backup.789").is_file()

    second: list[str] = []
    link_config(
        Path.cwd(), environ=environment(home), system="Linux", now=lambda: 789, output=second.append
    )
    assert any("Antigravity shared skills already configured" in line for line in second)
    assert not (skills_path.parent / "skills.json.backup.789.1").exists()


def test_antigravity_skills_rejects_invalid_entries_type(tmp_path: Path) -> None:
    home = tmp_path / "home"
    skills_path = home / ".gemini" / "config" / "skills.json"
    skills_path.parent.mkdir(parents=True)
    skills_path.write_text('{"entries": "not-a-list"}\n')

    with pytest.raises(LinkError, match="entries must be a JSON list"):
        link_config(Path.cwd(), environ=environment(home), system="Linux", now=lambda: 456)

    assert skills_path.read_text() == '{"entries": "not-a-list"}\n'


@pytest.mark.parametrize("system", ["Darwin", "Linux"])
def test_t3_default_is_private_and_respects_home(tmp_path: Path, system: str) -> None:
    repo = Path.cwd()
    home = tmp_path / "home"
    values = environment(home, xdg=tmp_path / "xdg", codex=tmp_path / "codex")
    settings = home / ".t3" / "userdata" / "settings.json"
    client_settings = home / ".t3" / "userdata" / "client-settings.json"
    expected_settings = json.loads((repo / "config" / "t3" / "settings.json").read_text())
    expected_client_settings = json.loads(
        (repo / "config" / "t3" / "client-settings.json").read_text()
    )

    preview: list[str] = []
    link_config(repo, environ=values, system=system, dry_run=True, output=preview.append)
    assert any("T3 Code settings" in line and str(settings) in line for line in preview)
    assert any(
        "T3 Code client settings" in line and str(client_settings) in line for line in preview
    )
    assert not settings.exists()
    assert not client_settings.exists()

    link_config(repo, environ=values, system=system)
    loaded_settings = json.loads(settings.read_text())
    assert loaded_settings == expected_settings
    assert "defaultThreadEnvMode" not in loaded_settings
    assert "worktreeSubmodules" not in loaded_settings
    assert settings.stat().st_mode & 0o777 == 0o600
    assert json.loads(client_settings.read_text()) == expected_client_settings
    assert client_settings.stat().st_mode & 0o777 == 0o600


def test_t3_honors_t3code_home_override(tmp_path: Path) -> None:
    repo = Path.cwd()
    home = tmp_path / "home"
    t3_home = tmp_path / "custom-t3"
    values = environment(home, t3_home=t3_home)
    settings = t3_home / "userdata" / "settings.json"
    client_settings = t3_home / "userdata" / "client-settings.json"

    preview: list[str] = []
    link_config(repo, environ=values, system="Darwin", dry_run=True, output=preview.append)
    assert any(str(settings) in line for line in preview)
    assert any(str(client_settings) in line for line in preview)
    assert not t3_home.exists()

    link_config(repo, environ=values, system="Darwin", now=lambda: 456)
    assert settings.is_file()
    assert client_settings.is_file()
    assert settings.stat().st_mode & 0o777 == 0o600
    assert client_settings.stat().st_mode & 0o777 == 0o600
    assert json.loads(settings.read_text()) == json.loads(
        (repo / "config" / "t3" / "settings.json").read_text()
    )
    assert json.loads(client_settings.read_text()) == json.loads(
        (repo / "config" / "t3" / "client-settings.json").read_text()
    )
    assert not (home / ".t3").exists()

    second: list[str] = []
    settings_ino = settings.stat().st_ino
    client_ino = client_settings.stat().st_ino
    link_config(repo, environ=values, system="Darwin", now=lambda: 457, output=second.append)
    assert any("T3 Code settings already configured" in line for line in second)
    assert any("T3 Code client settings already configured" in line for line in second)
    assert settings.stat().st_ino == settings_ino
    assert client_settings.stat().st_ino == client_ino
    assert not list((t3_home / "userdata").glob("*.backup.*"))


def test_t3_preserves_project_overrides_and_deep_merges_nested_objects(tmp_path: Path) -> None:
    repo = Path.cwd()
    home = tmp_path / "home"
    settings = home / ".t3" / "userdata" / "settings.json"
    settings.parent.mkdir(parents=True)
    expected = json.loads((repo / "config" / "t3" / "settings.json").read_text())
    original = {
        "defaultRuntimeMode": "approval-required",
        "projectSettingsOverrides": {"café": {"defaultRuntimeMode": "approval-required"}},
        "defaultThreadEnvMode": "worktree",
        "mcpServers": {"computer-use": {"command": "/Applications/T3.app/bin/cu"}},
        "providerInstances": {"claudeAgent": {"config": {"binaryPath": "/local/claude"}}},
        "defaultModelSelection": None,
        "fallbackModelSelection": "legacy-scalar",
        "reviewGuideModelSelection": {
            "instanceId": "codex",
            "model": "old-model",
            "options": [{"id": "effort", "value": "low"}],
            "localSiblingKey": "preserve-me",
        },
        "disabledAgentMcpServers": ["old-server"],
        "storageCleanup": {
            "worktreeKeepWhen": "any-local-files",
            "worktreeAfterDays": True,
            "worktreeOnMerge": 1,
            "customSiblingKey": "keep-local",
        },
    }
    prior = json.dumps(original, indent=2, ensure_ascii=False) + "\n"
    settings.write_text(prior)
    settings.chmod(0o600)
    values = environment(home)

    link_config(repo, environ=values, system="Darwin", now=lambda: 456)

    updated = json.loads(settings.read_text())
    assert updated["defaultRuntimeMode"] == "approval-required"
    assert updated["projectSettingsOverrides"] == original["projectSettingsOverrides"]
    assert updated["defaultThreadEnvMode"] == "worktree"
    assert updated["mcpServers"] == original["mcpServers"]
    assert updated["providerInstances"] == original["providerInstances"]
    assert updated["defaultModelSelection"] == expected["defaultModelSelection"]
    assert updated["fallbackModelSelection"] == expected["fallbackModelSelection"]
    assert updated["disabledAgentMcpServers"] == expected["disabledAgentMcpServers"]
    assert updated["favorites"] == expected["favorites"]
    assert updated["reviewGuideModelSelection"] == {
        **expected["reviewGuideModelSelection"],
        "localSiblingKey": "preserve-me",
    }
    assert updated["storageCleanup"] == {
        **expected["storageCleanup"],
        "customSiblingKey": "keep-local",
    }
    # Strict types: int vs bool were corrected rather than treated as equal.
    assert type(updated["storageCleanup"]["worktreeAfterDays"]) is int
    assert type(updated["storageCleanup"]["worktreeOnMerge"]) is bool
    # Key order and Unicode formatting preserved.
    assert list(updated)[:5] == [
        "defaultRuntimeMode",
        "projectSettingsOverrides",
        "defaultThreadEnvMode",
        "mcpServers",
        "providerInstances",
    ]
    assert "café" in settings.read_text()
    assert settings.with_name("settings.json.backup.456").read_text() == prior
    assert settings.stat().st_mode & 0o777 == 0o600

    # T3 may reformat the file. Leave the application's version untouched.
    settings.write_text(json.dumps(updated))
    before = settings.stat()
    second: list[str] = []
    link_config(repo, environ=values, system="Darwin", now=lambda: 457, output=second.append)
    assert any("T3 Code settings already configured" in line for line in second)
    assert settings.stat().st_ino == before.st_ino
    assert not settings.with_name("settings.json.backup.457").exists()


def test_t3_client_settings_preserves_machine_local_keys_and_is_idempotent(
    tmp_path: Path,
) -> None:
    repo = Path.cwd()
    home = tmp_path / "home"
    client_settings = home / ".t3" / "userdata" / "client-settings.json"
    client_settings.parent.mkdir(parents=True)
    expected = json.loads((repo / "config" / "t3" / "client-settings.json").read_text())
    original = {
        "voiceMicrophones": [{"deviceId": "hw-mic-1", "label": "Studio Mic café"}],
        "onboardingCompletedAt": "2026-01-15T12:00:00Z",
        "browserProfiles": {"default": {"path": "/local/profile"}},
        "chatWidth": "compact",
        "snapShotEnabled": 1,
        "telemetryTier": "full",
    }
    prior = json.dumps(original, indent=2, ensure_ascii=False) + "\n"
    client_settings.write_text(prior)
    client_settings.chmod(0o600)
    values = environment(home)

    link_config(repo, environ=values, system="Darwin", now=lambda: 456)

    updated = json.loads(client_settings.read_text())
    assert updated == {**original, **expected}
    assert type(updated["snapShotEnabled"]) is bool
    assert list(updated)[:3] == [
        "voiceMicrophones",
        "onboardingCompletedAt",
        "browserProfiles",
    ]
    assert "Studio Mic café" in client_settings.read_text()
    assert client_settings.with_name("client-settings.json.backup.456").read_text() == prior
    assert client_settings.stat().st_mode & 0o777 == 0o600

    before = client_settings.stat()
    second: list[str] = []
    link_config(repo, environ=values, system="Darwin", now=lambda: 457, output=second.append)
    assert any("T3 Code client settings already configured" in line for line in second)
    assert client_settings.stat().st_ino == before.st_ino
    assert not client_settings.with_name("client-settings.json.backup.457").exists()


@pytest.mark.parametrize("filename", ["settings.json", "client-settings.json"])
@pytest.mark.parametrize("contents", ["{broken", "[]"])
def test_invalid_t3_settings_abort_before_linking(
    tmp_path: Path, filename: str, contents: str
) -> None:
    home = tmp_path / "home"
    target = home / ".t3" / "userdata" / filename
    target.parent.mkdir(parents=True)
    target.write_text(contents)
    with pytest.raises(LinkError, match="JSON"):
        link_config(Path.cwd(), environ=environment(home), system="Linux")
    assert target.read_text() == contents
    assert not (home / ".tmux.conf").is_symlink()


@pytest.mark.parametrize("filename", ["settings.json", "client-settings.json"])
def test_t3_rejects_symlink_outside_home_and_t3code_home_scope(
    tmp_path: Path, filename: str
) -> None:
    # Default HOME scope rejects symlinks resolving outside HOME.
    home = tmp_path / "home"
    default_target = home / ".t3" / "userdata" / filename
    default_target.parent.mkdir(parents=True)
    outside = tmp_path / f"outside-{filename}"
    outside.write_text("{}\n")
    default_target.symlink_to(outside)

    with pytest.raises(LinkError, match="resolves outside HOME"):
        link_config(Path.cwd(), environ=environment(home), system="Linux")
    assert outside.read_text() == "{}\n"

    # Custom T3CODE_HOME outside HOME rejects symlinks resolving outside T3CODE_HOME,
    # while allowing symlinks resolving inside T3CODE_HOME.
    home2 = tmp_path / "home2"
    t3_home = tmp_path / "custom-t3"
    custom_target = t3_home / "userdata" / filename
    custom_target.parent.mkdir(parents=True)
    custom_target.symlink_to(outside)

    with pytest.raises(LinkError, match="resolves outside T3CODE_HOME"):
        link_config(Path.cwd(), environ=environment(home2, t3_home=t3_home), system="Linux")
    assert outside.read_text() == "{}\n"

    inside = t3_home / f"real-{filename}"
    inside.write_text('{"localOnly": true}\n')
    custom_target.unlink()
    custom_target.symlink_to(inside)
    link_config(Path.cwd(), environ=environment(home2, t3_home=t3_home), system="Linux")
    assert custom_target.is_symlink()
    assert json.loads(inside.read_text())["localOnly"] is True


@pytest.mark.parametrize(
    ("days", "fraction", "expected_days", "expected_fraction"),
    [
        (None, None, 365, 0.08),
        (30, 0.01, 365, 0.08),
        (3650, 0.2, 3650, 0.2),
        ("30", True, 365, 0.08),
    ],
)
def test_claude_settings_are_minimums_that_preserve_other_preferences(
    tmp_path: Path,
    days: object,
    fraction: object,
    expected_days: object,
    expected_fraction: object,
) -> None:
    home = tmp_path / "home"
    settings = home / ".claude" / "settings.json"
    settings.parent.mkdir(parents=True)
    original: dict[str, object] = {"model": "opus", "hooks": {"SessionStart": []}, "café": True}
    if days is not None:
        original |= {"cleanupPeriodDays": days, "skillListingBudgetFraction": fraction}
    settings.write_text(json.dumps(original, indent=2, ensure_ascii=False) + "\n")
    settings.chmod(0o600)

    link_config(Path.cwd(), environ=environment(home), system="Darwin", now=lambda: 456)

    updated = json.loads(settings.read_text())
    assert updated == {
        **original,
        "cleanupPeriodDays": expected_days,
        "skillListingBudgetFraction": expected_fraction,
    }
    assert list(updated)[:3] == ["model", "hooks", "café"]
    assert settings.stat().st_mode & 0o777 == 0o600

    before = settings.stat()
    link_config(Path.cwd(), environ=environment(home), system="Darwin", now=lambda: 457)
    assert settings.stat().st_ino == before.st_ino


@pytest.mark.parametrize("system", ["Darwin", "Linux"])
def test_opencode_links_preserve_machine_local_state_and_avoid_skills_shadowing(
    tmp_path: Path, system: str
) -> None:
    repo = Path.cwd()
    home = tmp_path / "home"
    xdg = tmp_path / "xdg"
    opencode_dir = xdg / "opencode"
    opencode_dir.mkdir(parents=True)

    service_json = opencode_dir / "service.json"
    service_json.write_text('{"password": "local-secret"}\n')
    cli_json = opencode_dir / "cli.json"
    cli_json.write_text('{"theme": "system"}\n')
    prior_config = opencode_dir / "opencode.jsonc"
    prior_config.write_text('{"agents": {"title": {"model": "old"}}}\n')
    service_ino = service_json.stat().st_ino
    cli_ino = cli_json.stat().st_ino

    values = environment(home, xdg=xdg)
    link_config(repo, environ=values, system=system, now=lambda: 789)
    local = opencode_dir / "opencode.json"
    assert not local.exists() and not local.is_symlink()
    assert not (opencode_dir / "presets").exists()

    # A user can opt in and customize the copy between runs.
    preset = json.loads((repo / "config/opencode/presets/muse-glimmer.json").read_text())
    preset["providers"]["mlx-local"]["name"] = "My MLX server"
    local.write_text(json.dumps(preset))
    local_ino = local.stat().st_ino
    link_config(repo, environ=values, system=system, now=lambda: 790)
    assert local.stat().st_ino == local_ino
    assert json.loads(local.read_text()) == preset

    assert opencode_dir.is_dir() and not opencode_dir.is_symlink()
    assert (opencode_dir / "opencode.jsonc").readlink() == (
        repo / "config" / "opencode" / "opencode.jsonc"
    ).resolve()
    assert (opencode_dir / "agents").readlink() == (
        repo / "config" / "opencode" / "agents"
    ).resolve()
    assert (opencode_dir / "commands").readlink() == (
        repo / "config" / "opencode" / "commands"
    ).resolve()
    assert (opencode_dir / "AGENTS.md").readlink() == (
        repo / "config" / "agents" / "AGENTS.md"
    ).resolve()
    assert not (opencode_dir / "skills").exists()

    backups = list(opencode_dir.glob("opencode.jsonc.backup.789.*"))
    assert len(backups) == 1
    assert backups[0].read_text() == '{"agents": {"title": {"model": "old"}}}\n'
    assert not list(opencode_dir.glob("opencode.jsonc.backup.790.*"))

    assert service_json.stat().st_ino == service_ino
    assert service_json.read_text() == '{"password": "local-secret"}\n'
    assert cli_json.stat().st_ino == cli_ino
    assert cli_json.read_text() == '{"theme": "system"}\n'


def test_switchblade_ghostty_aliases_created_on_macos_and_skipped_on_linux(
    tmp_path: Path,
) -> None:
    repo = Path.cwd()
    mac_home = tmp_path / "mac-home"
    mac_xdg = tmp_path / "mac-xdg"
    mac_values = environment(mac_home, xdg=mac_xdg)

    dry_lines: list[str] = []
    link_config(repo, environ=mac_values, system="Darwin", dry_run=True, output=dry_lines.append)
    overrides = mac_home / ".config" / "switchblade" / "overrides.tsv"
    assert any(
        f"Would create Switchblade Ghostty aliases in {overrides} (+ g, + gh)" in line
        for line in dry_lines
    )

    first: list[str] = []
    link_config(repo, environ=mac_values, system="Darwin", now=lambda: 500, output=first.append)
    assert overrides.read_text() == (
        "# switchblade-overrides v2\n"
        "A\tg\tapp:/Applications/Ghostty.app\n"
        "A\tgh\tapp:/Applications/Ghostty.app\n"
    )
    assert overrides.stat().st_mode & 0o777 == 0o600
    assert not (mac_xdg / "switchblade").exists()
    assert any("Configured Switchblade Ghostty aliases" in line for line in first)

    before = overrides.stat()
    second: list[str] = []
    link_config(repo, environ=mac_values, system="Darwin", now=lambda: 501, output=second.append)
    assert overrides.stat().st_ino == before.st_ino
    assert not overrides.with_name("overrides.tsv.backup.501").exists()
    assert any("Switchblade Ghostty aliases already configured" in line for line in second)

    # Linux leaves Switchblade overrides untouched (app paths are macOS-specific).
    linux_home = tmp_path / "linux-home"
    linux_values = environment(linux_home)
    linux_dry: list[str] = []
    link_config(
        repo, environ=linux_values, system="Linux", dry_run=True, output=linux_dry.append
    )
    assert not any("Switchblade" in line for line in linux_dry)
    link_config(repo, environ=linux_values, system="Linux", now=lambda: 502)
    assert not (linux_home / ".config" / "switchblade").exists()


def test_switchblade_overrides_preserves_other_settings_and_reconciles_conflicts(
    tmp_path: Path,
) -> None:
    repo = Path.cwd()
    home = tmp_path / "home"
    overrides = home / ".config" / "switchblade" / "overrides.tsv"
    overrides.parent.mkdir(parents=True)
    prior = (
        "# switchblade-overrides v2\n"
        "K\tcmd+space\n"
        "A\tcb\tcmd:clipboard\n"
        "A\tGH\tapp:/Applications/Other.app\n"
        "A\tgh\tapp:/Applications/Duplicate.app\n"
        "B\t1\n"
        "N\tvelvet\n"
    )
    overrides.write_text(prior)
    overrides.chmod(0o600)
    values = environment(home)

    link_config(repo, environ=values, system="Darwin", now=lambda: 600)

    assert overrides.read_text() == (
        "# switchblade-overrides v2\n"
        "K\tcmd+space\n"
        "A\tcb\tcmd:clipboard\n"
        "A\tgh\tapp:/Applications/Ghostty.app\n"
        "B\t1\n"
        "N\tvelvet\n"
        "A\tg\tapp:/Applications/Ghostty.app\n"
    )
    assert overrides.with_name("overrides.tsv.backup.600").read_text() == prior
    assert overrides.stat().st_mode & 0o777 == 0o600

    # Switchblade rewrites overrides.tsv in canonical row order; keep that untouched.
    reordered = (
        "# switchblade-overrides v2\n"
        "A\tg\tapp:/Applications/Ghostty.app\n"
        "A\tgh\tapp:/Applications/Ghostty.app\n"
        "A\tcb\tcmd:clipboard\n"
        "K\tcmd+space\n"
        "B\t1\n"
        "N\tvelvet\n"
    )
    overrides.write_text(reordered)
    before = overrides.stat()
    second: list[str] = []
    link_config(repo, environ=values, system="Darwin", now=lambda: 601, output=second.append)
    assert overrides.read_text() == reordered
    assert overrides.stat().st_ino == before.st_ino
    assert not overrides.with_name("overrides.tsv.backup.601").exists()
    assert any("Switchblade Ghostty aliases already configured" in line for line in second)


def test_switchblade_overrides_symlink_scope_protection(tmp_path: Path) -> None:
    repo = Path.cwd()
    home = tmp_path / "home"
    overrides = home / ".config" / "switchblade" / "overrides.tsv"
    overrides.parent.mkdir(parents=True)
    outside = tmp_path / "outside-overrides.tsv"
    outside.write_text("# switchblade-overrides v2\nK\tcmd+space\n")
    overrides.symlink_to(outside)

    with pytest.raises(LinkError, match="Switchblade overrides symlink resolves outside HOME"):
        link_config(repo, environ=environment(home), system="Darwin")
    assert outside.read_text() == "# switchblade-overrides v2\nK\tcmd+space\n"
    assert not (home / ".tmux.conf").is_symlink()

    inside = home / "local-switchblade-overrides.tsv"
    inside.write_text("# switchblade-overrides v2\nK\tcmd+space\n")
    overrides.unlink()
    overrides.symlink_to(inside)

    link_config(repo, environ=environment(home), system="Darwin", now=lambda: 700)
    assert overrides.is_symlink()
    assert inside.read_text() == (
        "# switchblade-overrides v2\n"
        "K\tcmd+space\n"
        "A\tg\tapp:/Applications/Ghostty.app\n"
        "A\tgh\tapp:/Applications/Ghostty.app\n"
    )
