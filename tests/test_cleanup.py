from __future__ import annotations

from pathlib import Path

import pytest

from dotfiles_setup import cleanup as cleanup_module
from dotfiles_setup import cli
from dotfiles_setup.cleanup import cleanup_links
from dotfiles_setup.errors import CleanupError
from dotfiles_setup.links import link_config


def environment(home: Path, codex: Path) -> dict[str, str]:
    return {"HOME": str(home), "CODEX_HOME": str(codex)}


def test_cleanup_removes_only_managed_links_and_preserves_local_state(tmp_path: Path) -> None:
    repo = Path.cwd()
    home = tmp_path / "home"
    codex = tmp_path / "codex"
    values = environment(home, codex)
    link_config(repo, environ=values, system="Linux")
    backup = home / ".tmux.conf.backup.1"
    backup.write_text("keep me")
    shared_skill = home / ".agents" / "skills" / "keep" / "SKILL.md"
    shared_skill.parent.mkdir(parents=True)
    shared_skill.write_text("keep shared skill")
    (codex / "config.toml").write_text("local Codex state")
    (home / ".npmrc").write_text("local npm state")
    unmanaged = home / ".config/zed/extensions/blood"
    unmanaged.unlink()
    unrelated_source = tmp_path / "unrelated-zed"
    unrelated_source.mkdir()
    unmanaged.symlink_to(unrelated_source)

    cleanup_links(repo, environ=values, system="Linux")

    assert not (home / ".config/git/config.shared").is_symlink()
    assert (home / ".config/git/config").is_file()
    assert not (home / ".agents" / "AGENTS.md").exists()
    assert not (codex / "AGENTS.md").exists()
    assert shared_skill.read_text() == "keep shared skill"
    assert unmanaged.is_symlink()
    assert backup.read_text() == "keep me"
    assert (codex / "config.toml").read_text() == "local Codex state"
    assert (home / ".npmrc").read_text() == "local npm state"


def test_cleanup_dry_run_preserves_managed_link(tmp_path: Path) -> None:
    home = tmp_path / "home"
    codex = tmp_path / "codex"
    values = environment(home, codex)
    link_config(Path.cwd(), environ=values, system="Darwin")
    settings = home / "Library" / "Application Support" / "Code" / "User" / "settings.json"

    cleanup_links(Path.cwd(), environ=values, system="Darwin", dry_run=True)

    assert settings.is_file() and not settings.is_symlink()
    assert (home / ".tmux.conf").is_symlink()


def test_cleanup_preserves_a_link_changed_after_inventory_selection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = Path.cwd()
    home = tmp_path / "home"
    codex = tmp_path / "codex"
    values = environment(home, codex)
    link_config(repo, environ=values, system="Linux")
    destination = home / ".config/git/config.shared"
    unrelated = tmp_path / "unrelated"
    unrelated.mkdir()
    real_execute = cleanup_module.execute_mutations

    def swap_then_execute(*args: object, **kwargs: object) -> object:
        destination.unlink()
        destination.symlink_to(unrelated)
        return real_execute(*args, **kwargs)

    monkeypatch.setattr(cleanup_module, "execute_mutations", swap_then_execute)

    with pytest.raises(CleanupError, match="no longer managed"):
        cleanup_links(repo, environ=values, system="Linux")

    assert destination.is_symlink()
    assert destination.resolve() == unrelated


def test_uninstall_requires_confirmation(monkeypatch: pytest.MonkeyPatch) -> None:
    called = False

    def record_cleanup(_: Path, *, dry_run: bool) -> None:
        nonlocal called
        called = True

    monkeypatch.setattr(cli, "cleanup_links", record_cleanup)
    monkeypatch.setattr("builtins.input", lambda _: "n")

    assert cli.main(["uninstall"]) == 0
    assert called is False


def test_uninstall_yes_skips_confirmation(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls: list[tuple[Path, bool, object]] = []
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    monkeypatch.setattr(
        cli,
        "cleanup_links",
        lambda repo_root, *, dry_run, journal: calls.append((repo_root, dry_run, journal)),
    )

    assert cli.main(["uninstall", "--yes"]) == 0
    assert len(calls) == 1
    assert calls[0][:2] == (cli.REPO_ROOT, False)
