from __future__ import annotations

from pathlib import Path

import pytest

from dotfiles_setup import cli
from dotfiles_setup import scoped_file_input as scoped_file_input_module
from dotfiles_setup import shell_handoff as shell_handoff_module
from dotfiles_setup.manifest import OperationJournal
from dotfiles_setup.recovery import run_recovery
from dotfiles_setup.shell_handoff import (
    ShellHandoffError,
    ShellHandoffResult,
    configure_shell_handoff,
)


def test_configures_temp_home_with_legacy_markers_and_bash_login_blocks(tmp_path: Path) -> None:
    result = configure_shell_handoff(home=tmp_path, shell="/bin/bash", backup_timestamp=42)

    bashrc = (tmp_path / ".bashrc").read_text()
    assert 'source "$HOME/.config/shell-nix.sh" 2>/dev/null || true' in bashrc
    assert "if case $- in *i*) true;; *) false;; esac && [ -t 1 ]; then" in bashrc
    assert "DOTFILES:NIX_SHELL_HELPERS" in bashrc
    assert "DOTFILES:EXEC_FISH" in bashrc

    bash_profile = (tmp_path / ".bash_profile").read_text()
    assert "DOTFILES:BASH_PROFILE_SOURCE_BASHRC" in bash_profile
    assert "DOTFILES:BASH_PROFILE_SOURCE_PROFILE" in bash_profile
    assert (tmp_path / ".zshrc") in result.updated_files
    assert (tmp_path / ".zshenv").read_text().count("DOTFILES:NIX_PATH") == 1
    assert result.backups == ()


def test_zsh_shell_does_not_create_bash_profile(tmp_path: Path) -> None:
    configure_shell_handoff(home=tmp_path, shell="/bin/zsh", backup_timestamp=42)

    assert not (tmp_path / ".bash_profile").exists()
    assert "[[ -o interactive && -t 1 ]]" in (tmp_path / ".zshrc").read_text()


def test_symlink_home_is_normalized_before_shell_file_traversal(tmp_path: Path) -> None:
    physical_home = tmp_path / "physical-home"
    physical_home.mkdir()
    visible_home = tmp_path / "home"
    visible_home.symlink_to(physical_home, target_is_directory=True)

    result = configure_shell_handoff(
        home=visible_home,
        shell="/bin/zsh",
        backup_timestamp=42,
    )

    assert set(result.updated_files) == {
        physical_home / ".bashrc",
        physical_home / ".zshrc",
        physical_home / ".zshenv",
    }
    assert "DOTFILES:EXEC_FISH" in (physical_home / ".bashrc").read_text()
    assert visible_home.is_symlink()


def test_rerunning_is_idempotent_and_does_not_create_new_backups(tmp_path: Path) -> None:
    first = configure_shell_handoff(home=tmp_path, shell="bash", backup_timestamp=42)
    second = configure_shell_handoff(home=tmp_path, shell="bash", backup_timestamp=99)

    assert first.updated_files
    assert second.updated_files == ()
    assert second.backups == ()
    assert (tmp_path / ".bashrc").read_text().count("DOTFILES:EXEC_FISH") == 1
    assert not list(tmp_path.glob(".*.backup.*"))


def test_existing_regular_files_are_backed_up_once_before_multiple_blocks(tmp_path: Path) -> None:
    bashrc = tmp_path / ".bashrc"
    bashrc.write_text("export PROJECT_VALUE=original\n")

    result = configure_shell_handoff(home=tmp_path, shell="/bin/zsh", backup_timestamp=42)

    backup = tmp_path / ".bashrc.backup.42"
    assert result.backups == (backup,)
    assert backup.read_text() == "export PROJECT_VALUE=original\n"
    assert "DOTFILES:NIX_SHELL_HELPERS" in bashrc.read_text()
    assert "DOTFILES:EXEC_FISH" in bashrc.read_text()


def test_existing_backup_name_is_never_overwritten(tmp_path: Path) -> None:
    bashrc = tmp_path / ".bashrc"
    bashrc.write_text("original\n")
    collision = tmp_path / ".bashrc.backup.42"
    collision.write_text("preserve collision\n")

    result = configure_shell_handoff(home=tmp_path, shell="/bin/zsh", backup_timestamp=42)

    backup = tmp_path / ".bashrc.backup.42.1"
    assert collision.read_text() == "preserve collision\n"
    assert backup in result.backups
    assert backup.read_text() == "original\n"


def test_existing_symlink_is_preserved_and_referent_is_backed_up(tmp_path: Path) -> None:
    target = tmp_path / "bashrc-target"
    target.write_text("export PROJECT_VALUE=original\n")
    (tmp_path / ".bashrc").symlink_to(target)

    result = configure_shell_handoff(home=tmp_path, shell="/bin/zsh", backup_timestamp=42)

    assert result.backups == (tmp_path / "bashrc-target.backup.42",)
    assert result.backups[0].read_text() == "export PROJECT_VALUE=original\n"
    assert (tmp_path / ".bashrc").is_symlink()
    assert "DOTFILES:EXEC_FISH" in target.read_text()


def test_shell_handoff_refuses_user_edit_after_preparation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bashrc = tmp_path / ".bashrc"
    bashrc.write_text("export PROJECT_VALUE=original\n")
    execute_mutations = shell_handoff_module.execute_mutations

    def edit_before_execution(*args: object, **kwargs: object) -> object:
        bashrc.write_text("export PROJECT_VALUE=user-edit\n")
        return execute_mutations(*args, **kwargs)

    monkeypatch.setattr(shell_handoff_module, "execute_mutations", edit_before_execution)

    with pytest.raises(ShellHandoffError, match="atomically complete"):
        configure_shell_handoff(home=tmp_path, shell="/bin/zsh")

    assert bashrc.read_text() == "export PROJECT_VALUE=user-edit\n"
    assert not (tmp_path / ".zshrc").exists()
    assert not (tmp_path / ".zshenv").exists()


def test_shell_handoff_refuses_symlink_referent_outside_home(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    external = tmp_path / "external-bashrc"
    external.write_text("preserve\n")
    (home / ".bashrc").symlink_to(external)

    with pytest.raises(ShellHandoffError, match="outside HOME"):
        configure_shell_handoff(home=home, shell="/bin/zsh")

    assert external.read_text() == "preserve\n"


def test_shell_handoff_swap_to_external_symlink_is_not_read_or_planned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    bashrc = home / ".bashrc"
    bashrc.write_text("export PROJECT_VALUE=original\n")
    external = tmp_path / "external-bashrc"
    external.write_text("outside secret\n")
    original_read = scoped_file_input_module._read_regular_file_at
    reads: list[Path] = []
    executed = False

    def swap_before_read(path: Path, *args: object, **kwargs: object) -> tuple[bytes, int]:
        reads.append(path)
        if path == bashrc:
            bashrc.unlink()
            bashrc.symlink_to(external)
        return original_read(path, *args, **kwargs)

    def unexpected_execution(*args: object, **kwargs: object) -> tuple[object, ...]:
        nonlocal executed
        executed = True
        return ()

    monkeypatch.setattr(scoped_file_input_module, "_read_regular_file_at", swap_before_read)
    monkeypatch.setattr(shell_handoff_module, "execute_mutations", unexpected_execution)

    with pytest.raises(ShellHandoffError, match="file input changed during inspection"):
        configure_shell_handoff(home=home, shell="/bin/zsh")

    assert reads == [bashrc]
    assert external.read_text() == "outside secret\n"
    assert bashrc.is_symlink()
    assert not executed
    assert not (home / ".zshrc").exists()


def test_interrupted_shell_handoff_can_restore_all_changed_files(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    bashrc = home / ".bashrc"
    bashrc.write_text("original\n")
    values = {"HOME": str(home)}
    journal = OperationJournal("shell-handoff", Path.cwd(), environ=values)
    journal.transition("applying")

    configure_shell_handoff(
        home=home,
        shell="/bin/zsh",
        backup_timestamp=42,
        journal=journal,
    )
    assert "DOTFILES:EXEC_FISH" in bashrc.read_text()

    assert run_recovery(environ=values, apply=True, yes=True, output=lambda _: None) == 0
    assert bashrc.read_text() == "original\n"
    assert not (home / ".zshrc").exists()
    assert not (home / ".zshenv").exists()


def test_shell_handoff_cli_reports_updated_files(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    monkeypatch.setattr(
        cli,
        "configure_shell_handoff",
        lambda **_kwargs: ShellHandoffResult((Path(".bashrc"), Path(".zshrc")), ()),
    )

    assert cli.main(["shell-handoff"]) == 0
    assert "Updated 2" in capsys.readouterr().out


def test_stale_block_is_replaced(tmp_path: Path) -> None:
    bashrc = tmp_path / ".bashrc"
    bashrc.write_text(
        "# Added by dotfiles Python shell-handoff setup (DOTFILES:NIX_SHELL_HELPERS)\n"
        "source old-helpers\n"
    )

    configure_shell_handoff(home=tmp_path, shell="/bin/zsh", backup_timestamp=42)

    text = bashrc.read_text()
    assert "source old-helpers" not in text
    assert text.count("DOTFILES:NIX_SHELL_HELPERS") == 1
    assert 'source "$HOME/.config/shell-nix.sh" 2>/dev/null || true' in text


def test_block_state_distinguishes_absent_current_and_stale() -> None:
    from dotfiles_setup.shell_handoff import ShellBlockState, _block_header, _block_state

    marker = "DOTFILES:EXEC_FISH"
    content = "if command -v fish; then exec fish; fi\n"
    header = _block_header(marker)

    assert _block_state("", marker, content) is ShellBlockState.ABSENT
    assert (
        _block_state(f"{header}\n{content}", marker, content)
        is ShellBlockState.CURRENT
    )
    assert _block_state(f"{header}\nold\n", marker, content) is ShellBlockState.STALE


@pytest.mark.parametrize("custom", [False, True])
def test_ssh_path_precedes_early_return_without_changing_local_shell(
    tmp_path: Path, custom: bool,
) -> None:
    import subprocess

    rc = tmp_path / ".bashrc"
    original = 'case $- in *i*) ;; *) return ;; esac\necho interactive-only\n'
    rc.write_text(original)
    state = tmp_path / ("custom state" if custom else ".local/state")
    active = state / "dotfiles/current/bin"
    legacy = tmp_path / ".nix-profile/bin"
    legacy.mkdir(parents=True)
    (legacy / "rg").touch(mode=0o755)
    first = configure_shell_handoff(home=tmp_path, ssh_path_only=True, backup_timestamp=42)
    assert first.updated_files == (rc,)
    assert first.backups[0].read_text() == original
    assert rc.read_text().endswith(original)
    assert not configure_shell_handoff(home=tmp_path, ssh_path_only=True).updated_files

    def resolve(remote: bool) -> str:
        env = {"HOME": str(tmp_path), "PATH": f"{legacy}:/bin:/usr/bin"}
        if remote:
            env["SSH_CONNECTION"] = "test"
        env["XDG_STATE_HOME"] = str(state) if custom else "relative"
        result = subprocess.run(
            ["bash", "--norc", "-c", '. ~/.bashrc; . ~/.bashrc; command -v rg; echo "$PATH"'],
            env=env, capture_output=True, text=True, check=True,
        )
        assert not result.stderr
        return result.stdout

    fallback = f"{legacy}/rg\n{legacy}:/bin:/usr/bin\n"
    assert resolve(True) == fallback
    active.mkdir(parents=True)
    (active / "rg").touch(mode=0o755)
    assert resolve(False) == fallback
    assert resolve(True) == f"{active}/rg\n{active}:{legacy}:/bin:/usr/bin\n"
    configure_shell_handoff(home=tmp_path, shell="bash")
    assert rc.read_text().count("BEGIN DOTFILES:SSH_PATH") == 1
    assert resolve(True).startswith(f"{active}/rg\n")


def test_ssh_path_preserves_edited_prefix(tmp_path: Path) -> None:
    rc = tmp_path / ".bashrc"
    edited = "# BEGIN DOTFILES:SSH_PATH\necho customized\n"
    rc.write_text(edited)
    with pytest.raises(ShellHandoffError, match="Edited"):
        configure_shell_handoff(home=tmp_path, ssh_path_only=True)
    assert rc.read_text() == edited
