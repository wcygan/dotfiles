"""Upgrades keep local data available without importing it on other machines."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from dotfiles_setup import links
from dotfiles_setup.cleanup import cleanup_links
from dotfiles_setup.errors import LinkError, RecoveryError
from dotfiles_setup.git_user import GitUserError, configure_git_user
from dotfiles_setup.links import (
    editor_templates,
    legacy_directory_links,
    legacy_editor_links,
    link_config,
    plan_configuration,
)
from dotfiles_setup.manifest import ManifestRepository, OperationJournal
from dotfiles_setup.paths import UserPathContext
from dotfiles_setup.recovery import run_recovery
from tests.configuration_home import copy_configuration

PRIVATE = {
    "git/config.local": b"[user]\n    name = Private Identity\n",
    "fish/fish_variables": b"# private variable\n",
    "zed/prompts/local.txt": b"private prompt",
    "zed/conversations/nested/item.json": b'{"example": "local"}',
}


def legacy_home(root: Path) -> tuple[Path, Path, dict[str, str]]:
    repo = copy_configuration(root)
    home = root / "home"
    xdg = home / ".config"
    xdg.mkdir(parents=True)
    for link in legacy_directory_links(repo, xdg):
        link.destination.symlink_to(link.source)
    for relative, contents in PRIVATE.items():
        path = repo / "config" / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(contents)
    (repo / "config/zed/themes").mkdir()
    return repo, xdg, {"HOME": str(home), "XDG_STATE_HOME": str(root / "state")}


def test_migrate_legacy_directories_preserves_private_files_and_is_idempotent(
    tmp_path: Path,
) -> None:
    repo, xdg, env = legacy_home(tmp_path)
    logs: list[str] = []
    with pytest.raises(GitUserError, match="local configuration"):
        configure_git_user(environ=env, name="Example", email="user@example.org")
    link_config(repo, environ=env, dry_run=True, output=logs.append)
    assert not (tmp_path / "state").exists()
    for link in legacy_directory_links(repo, xdg):
        assert link.destination.is_symlink()
        assert any(f"migrate: {link.destination}" in line for line in logs)
    link_config(repo, environ=env, output=logs.append, now=lambda: 701)
    for link in legacy_directory_links(repo, xdg):
        assert link.destination.is_dir() and not link.destination.is_symlink()
        (backup,) = xdg.glob(f"{link.destination.name}.backup.701.*")
        assert backup.readlink() == link.source
    assert (xdg / "zed/themes").is_dir()
    local_lock = xdg / "nvim/lazy-lock.json"
    assert local_lock.read_bytes() == (repo / "config/nvim/lazy-lock.json").read_bytes()
    assert not local_lock.is_symlink()
    for relative, contents in PRIVATE.items():
        path = xdg / relative
        assert path.read_bytes() == contents
        assert not path.samefile(repo / "config" / relative)
        assert path.stat().st_mode & 0o777 == 0o600
        path.write_bytes(b"edited locally")
    local_lock.write_text('{"new": "plugin"}')
    link_config(repo, environ=env, output=logs.append, now=lambda: 702)
    assert not list(xdg.rglob("*.backup.702*"))
    assert local_lock.read_text() == '{"new": "plugin"}'
    journal = ManifestRepository.from_environment(env).completed_path.read_text()
    for relative, contents in PRIVATE.items():
        assert (xdg / relative).read_bytes() == b"edited locally"
        assert (repo / "config" / relative).read_bytes() == contents
        assert contents.decode() not in "\n".join(logs) + journal

    # A new home must never receive another installation's private state.
    other = tmp_path / "other"
    link_config(repo, environ={"HOME": str(other)}, output=lambda _: None)
    for relative in PRIVATE:
        assert not (other / ".config" / relative).exists()


@pytest.mark.parametrize(
    "relative", ["git/config.local", "zed/prompts/new.txt", "zed/settings.json"]
)
def test_app_save_during_migration_is_recoverable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, relative: str,
) -> None:
    repo, xdg, env = legacy_home(tmp_path)
    execute = links.execute_mutations
    saved = xdg / relative

    def save_before_detach(mutations, **kwargs):
        saved.write_bytes(b"new private data")
        return execute(mutations, **kwargs)

    monkeypatch.setattr(links, "execute_mutations", save_before_detach)
    with pytest.raises(LinkError, match="local state changed during migration"):
        link_config(repo, environ=env, output=lambda _: None)
    assert ManifestRepository.from_environment(env).pending()
    assert not saved.exists()
    assert run_recovery(environ=env, apply=True, yes=True, output=lambda _: None) == 0
    assert saved.read_bytes() == b"new private data"
    assert not ManifestRepository.from_environment(env).pending()


def test_recovery_preserves_an_edit_and_can_resume_after_other_links_are_restored(
    tmp_path: Path,
) -> None:
    repo, xdg, env = legacy_home(tmp_path)
    journal = OperationJournal("link", repo, environ=env)
    journal.transition("applying")
    link_config(repo, environ=env, journal=journal, output=lambda _: None)
    edited = xdg / "git/config.local"
    original = edited.read_bytes()
    edited.write_text("user change")
    with pytest.raises(RecoveryError, match="incomplete"):
        run_recovery(environ=env, apply=True, yes=True, output=lambda _: None)
    assert edited.read_text() == "user change"
    assert not edited.parent.is_symlink()
    assert (xdg / "fish").is_symlink()
    assert (xdg / "zed").is_symlink()
    assert (repo / "config/git/config.local").read_bytes() == original
    assert run_recovery(environ=env, output=lambda _: None) == 0
    edited.write_bytes(original)
    assert run_recovery(environ=env, apply=True, yes=True, output=lambda _: None) == 0
    assert not ManifestRepository.from_environment(env).pending()
    for link in legacy_directory_links(repo, xdg):
        assert link.destination.readlink() == link.source


def test_existing_git_file_restored_byte_for_byte_after_interruption(tmp_path: Path) -> None:
    repo = copy_configuration(tmp_path)
    home = tmp_path / "home"
    env = {"HOME": str(home)}
    git = home / ".config/git/config"
    git.parent.mkdir(parents=True)
    original = b"\xef\xbb\xbf# untouched\r\n[branch]\r\n    sort = -committerdate\r\n"
    git.write_bytes(original)
    git.chmod(0o640)
    journal = OperationJournal("link", repo, environ=env)
    journal.transition("applying")
    link_config(repo, environ=env, role="minimal", journal=journal, output=lambda _: None)
    assert git.read_bytes().startswith(b"\xef\xbb\xbf[include]")
    assert git.stat().st_mode & 0o777 == 0o640
    run_recovery(environ=env, apply=True, yes=True, output=lambda _: None)
    assert git.read_bytes() == original
    assert git.stat().st_mode & 0o777 == 0o640


@pytest.mark.parametrize("dry_run", [True, False])
@pytest.mark.parametrize("conflict", ["foreign-root", "private-symlink", "bad-settings"])
def test_migration_preflights_every_input_before_detaching_anything(
    tmp_path: Path,
    dry_run: bool,
    conflict: str,
) -> None:
    repo, xdg, env = legacy_home(tmp_path)
    if conflict == "foreign-root":
        (xdg / "fish").unlink()
        (xdg / "fish").symlink_to(tmp_path / "other")
    elif conflict == "private-symlink":
        (repo / "config/zed/themes/external").symlink_to(tmp_path / "external")
    else:
        t3 = Path(env["HOME"]) / ".t3/userdata/settings.json"
        t3.parent.mkdir(parents=True)
        t3.write_text("{bad json")
    with pytest.raises(LinkError):
        link_config(repo, environ=env, dry_run=dry_run, output=lambda _: None)
    assert not (tmp_path / "state").exists()
    assert not list(xdg.glob("*.backup.*"))
    assert all(link.destination.is_symlink() for link in legacy_directory_links(repo, xdg))


def test_uninstall_recognizes_legacy_links_and_never_descends_into_them(tmp_path: Path) -> None:
    repo, xdg, env = legacy_home(tmp_path)
    cleanup_links(repo, environ=env, system=os.uname().sysname, output=lambda _: None)
    for link in legacy_directory_links(repo, xdg):
        assert not link.destination.is_symlink()
        assert link.source.is_dir()
    for relative, contents in PRIVATE.items():
        assert (repo / "config" / relative).read_bytes() == contents


@pytest.mark.parametrize("system", ["Linux", "Darwin"])
def test_editor_templates_follow_source_until_locally_edited(tmp_path: Path, system: str) -> None:
    repo = copy_configuration(tmp_path)
    home = tmp_path / "home"
    env = {"HOME": str(home), "XDG_STATE_HOME": str(tmp_path / "state")}
    context = UserPathContext.from_environment(env, system=system)
    paths = editor_templates(context)
    local = paths["zed/keymap.json"]
    local.parent.mkdir(parents=True)
    local.write_text("already customized")
    link_config(repo, environ=env, system=system, output=lambda _: None)
    assert local.read_text() == "already customized"
    for name, path in paths.items():
        if path != local:
            assert path.is_file() and not path.is_symlink()
            assert not path.samefile(repo / "config" / name)
            assert path.read_bytes() == (repo / "config" / name).read_bytes()

    edited = paths["vscode/settings.json"]
    edited.write_text('{"local":true}')
    for name in paths:
        (repo / "config" / name).write_text('{"new":true}')
    plan = plan_configuration(repo, context, role="workstation")
    refreshed = {
        f.mutation.destination for f in plan.files if f.mutation.source == "editor-template"
    }
    assert refreshed == {paths["zed/settings.json"], paths["vscode/keybindings.json"]}
    link_config(repo, environ=env, system=system, output=lambda _: None)
    for path in refreshed:
        assert path.read_text() == '{"new":true}'
    assert local.read_text() == "already customized"
    assert edited.read_text() == '{"local":true}'
    assert not plan_configuration(repo, context, role="workstation").files
    receipt = (context.state_directory / "editor-templates.json").read_text()
    assert "already customized" not in receipt and "local" not in receipt


def test_legacy_vscode_links_and_editor_receipt_recover_together(tmp_path: Path) -> None:
    repo, xdg, env = legacy_home(tmp_path)
    context = UserPathContext.from_environment(env)
    links = legacy_editor_links(repo, context)
    context.vscode_config_home.mkdir(parents=True)
    for link in links:
        link.destination.symlink_to(link.source)
    journal = OperationJournal("link", repo, environ=env)
    journal.transition("applying")
    link_config(repo, environ=env, journal=journal, output=lambda _: None)
    for link in links:
        assert not link.destination.is_symlink()
        assert link.destination.read_bytes() == link.source.read_bytes()
    receipt = context.state_directory / "editor-templates.json"
    assert receipt.is_file()
    run_recovery(environ=env, apply=True, yes=True, output=lambda _: None)
    assert not receipt.exists()
    assert (xdg / "zed").is_symlink()
    assert all(link.destination.readlink() == link.source for link in links)
