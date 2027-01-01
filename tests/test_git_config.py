from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from dotfiles_setup.errors import LinkError
from dotfiles_setup.links import link_config
from tests.configuration_home import copy_configuration
from tests.interactive_git import check_git

REPO = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("delta", [False, True])
def test_git_diff_and_add_patch_in_a_terminal(tmp_path: Path, delta: bool) -> None:
    home = tmp_path / "home"
    link_config(REPO, role="minimal", environ={"HOME": str(home)}, output=lambda _: None)
    binaries = tmp_path / "bin"
    binaries.mkdir()
    cat = shutil.which("cat")
    git = shutil.which("git")
    assert cat and git
    (binaries / "cat").symlink_to(cat)
    if delta:
        tool = binaries / "delta"
        tool.write_text('#!/bin/sh\necho "delta $*" >> "$HOME/delta.log"\nexec cat\n')
        tool.chmod(0o755)
    check_git(home, Path(git), str(binaries))
    if delta:
        invocations = (home / "delta.log").read_text().splitlines()
        assert "delta " in invocations
        assert "delta --color-only" in invocations


def test_global_writes_and_identity_remain_local(tmp_path: Path) -> None:
    # Exercise real writes only against a disposable copy, even on regression.
    repo = copy_configuration(tmp_path)
    home = tmp_path / "home"
    directory = home / ".config/git"
    directory.mkdir(parents=True)
    local = directory / "config"
    local.write_bytes(b"# local settings\r\n[core]\r\n    editor = custom\r\n")
    identity = directory / "config.local"
    identity.write_text("[user]\n    name = Test User\n")
    env = {"HOME": str(home), "GIT_CONFIG_NOSYSTEM": "1"}
    git = shutil.which("git")
    assert git

    def config(*args: str) -> str:
        return subprocess.check_output([git, "config", *args], env=env, cwd=home, text=True).strip()

    originals = {p: p.read_bytes() for p in (repo / "config/git").iterdir() if p.is_file()}
    link_config(repo, environ=env, role="minimal", output=lambda _: None)
    assert config("core.editor") == "custom"
    assert config("user.name") == "Test User"
    assert config("alias.s") == "status -sb"
    config("--global", "example.local", "true")
    assert config("example.local") == "true"
    assert b"# local settings\r\n" in local.read_bytes()
    before = local.stat().st_ino
    link_config(repo, environ=env, role="minimal", output=lambda _: None)
    assert before == local.stat().st_ino
    assert config("--get-all", "alias.s") == "status -sb"
    assert {p: p.read_bytes() for p in originals} == originals
    assert not (repo / "config/git/config.local").exists()


def test_partial_and_reformatted_includes_are_not_duplicated(tmp_path: Path) -> None:
    home = tmp_path / "home"
    local = home / ".config/git/config"
    local.parent.mkdir(parents=True)
    original = b'# personal\n[Include]\n\tpath = "config.local" # identity\n'
    local.write_bytes(original)
    logs: list[str] = []
    env = {"HOME": str(home)}
    link_config(REPO, role="minimal", environ=env, dry_run=True, output=logs.append)
    assert "+ include config.shared" in "".join(logs)
    assert "+ include config.local" not in "".join(logs)
    link_config(REPO, role="minimal", environ=env, output=logs.append)
    link_config(REPO, role="minimal", environ=env, output=logs.append)
    assert local.read_bytes() == b"[include]\n    path = config.shared\n" + original
    local.write_bytes(b"[broken settings")
    with pytest.raises(LinkError, match="Cannot parse Git configuration"):
        link_config(REPO, role="minimal", environ=env, dry_run=True)


def test_global_writes_through_old_link_only_migrate_into_the_owning_home(tmp_path: Path) -> None:
    repo = copy_configuration(tmp_path)
    git = repo / "config/git"
    shim = git / "config"
    initial = shim.read_bytes()
    shim.write_bytes(initial + b"[user]\n    name = Private Identity\n")
    old = tmp_path / "old"
    (old / ".config").mkdir(parents=True)
    (old / ".config/git").symlink_to(git)
    other = tmp_path / "new"
    for home in (old, other):
        link_config(repo, role="minimal", environ={"HOME": str(home)}, output=lambda _: None)
    assert (old / ".config/git/config").read_bytes() == shim.read_bytes()
    assert (other / ".config/git/config").read_bytes() == initial
