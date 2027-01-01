"""Isolated generation, drift and rollback scenarios. Never contact Nix."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from dotfiles_setup import generations, installer
from dotfiles_setup.generations import Generations, detect
from dotfiles_setup.nix_profile import NixProfileError, _flake_fingerprint


@pytest.mark.parametrize(
    ("system", "release", "role"),
    [
        ("Darwin", "25", "workstation"),
        ("Linux", "microsoft-standard-WSL2", "workstation"),
        ("Linux", "generic", "server"),
    ],
)
def test_detect(tmp_path, system, release, role):
    assert detect(system, release, tmp_path)[0] == role


def test_desktop_over_ssh_and_conflict(tmp_path):
    session = tmp_path / "usr/share/wayland-sessions/desktop.desktop"
    session.parent.mkdir(parents=True)
    session.touch()
    assert detect("Linux", "generic", tmp_path)[0] == "workstation"
    target = tmp_path / "etc/systemd/system/default.target"
    target.parent.mkdir(parents=True)
    target.symlink_to("multi-user.target")
    with pytest.raises(NixProfileError, match="conflict"):
        detect("Linux", "generic", tmp_path)


@pytest.mark.parametrize("release", ["generic", "microsoft-standard-WSL2"])
@pytest.mark.parametrize("desktop", [False, True])
def test_low_memory_precedes_desktop_and_wsl(tmp_path, release, desktop):
    (tmp_path / "proc").mkdir()
    memory = tmp_path / "proc/meminfo"
    if desktop:
        manager = tmp_path / "etc/systemd/system/display-manager.service"
        manager.parent.mkdir(parents=True)
        manager.touch()
    for kib in (907 * 1024, 2 * 1024**2):
        memory.write_text(f"MemTotal:       {kib} kB\nMemFree: 123 kB\n")
        role, reason = detect("Linux", release, tmp_path)
        assert role == "minimal" and f"{kib // 1024} MiB RAM" in reason
    assert detect("Darwin", "25", tmp_path)[0] == "workstation"
    expected = "workstation" if desktop or release != "generic" else "server"
    for total in ("2097153 kB", "0 kB", "unavailable"):
        memory.write_text(f"MemTotal: {total}\nMemAvailable: 1 kB\n")
        assert detect("Linux", release, tmp_path)[0] == expected


@pytest.mark.parametrize("filename", ["memory.max", "memory/memory.limit_in_bytes"])
def test_container_capacity(tmp_path, filename):
    (tmp_path / "proc").mkdir()
    (tmp_path / "proc/meminfo").write_text("MemTotal: 8388608 kB\n")
    limit = tmp_path / "sys/fs/cgroup" / filename
    limit.parent.mkdir(parents=True)
    limit.write_text("max\n")
    assert detect("Linux", "generic", tmp_path)[0] == "server"
    limit.write_text("1073741824\n")
    role, reason = detect("Linux", "generic", tmp_path)
    assert role == "minimal" and "cgroup" in reason


def test_source_identity(tmp_path):
    for name in ("flake.nix", "flake.lock"):
        (tmp_path / name).touch()
    module = tmp_path / "nix/sub/role.nix"
    module.parent.mkdir(parents=True)
    before = _flake_fingerprint(tmp_path)
    module.touch()
    after = _flake_fingerprint(tmp_path)
    assert before != after
    module.write_text("changed")
    assert _flake_fingerprint(tmp_path) != after
    module.unlink()
    assert _flake_fingerprint(tmp_path) == before


@pytest.fixture
def profiles(tmp_path, monkeypatch):
    env = dict(HOME=str(tmp_path), PATH=os.environ["PATH"])
    repo = tmp_path / "repo"
    repo.mkdir()
    for name in ("flake.nix", "flake.lock"):
        (repo / name).touch()
    store = tmp_path / "store"
    monkeypatch.setattr(generations, "STORE", store)
    for role in generations.ROLES:
        folder = store / role / "bin"
        folder.mkdir(parents=True)
        for tool in generations.required_tools(role):
            (folder / tool).symlink_to("/usr/bin/true")
    original = subprocess.run

    def run(args, **options):
        if args[0] == "bash" and args[1].endswith("/constrained-build.sh"):
            args = args[2:]
        if args[0] != "nix":
            return original(args, **options)
        Path(args[-2]).symlink_to(store / args[-1][2:])
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(subprocess, "run", run)
    return Generations(repo, env)


def deploy(p, role="server"):
    key = p.build(role, "test")
    p.activate(key)
    p.finish(key)
    return key


def test_minimal_selection_and_tools(profiles, monkeypatch):
    monkeypatch.setattr(generations, "detect", lambda *_: ("minimal", "low RAM"))
    assert profiles.plan() == ("minimal", "low RAM", True)
    assert profiles.select("workstation")[0] == "workstation"
    original = deploy(profiles)
    assert profiles.select()[0] == "server"
    assert profiles.plan("minimal")[2]
    deploy(profiles, "minimal")
    assert profiles.plan() == ("minimal", "saved generation", False)
    (generations.STORE / "minimal/bin/zoxide").unlink()
    with pytest.raises(NixProfileError, match="zoxide"):
        profiles.build("minimal", "test")
    profiles.activate(original, rollback=True)
    profiles.finish(original)
    assert profiles.matches("server")


def test_minimal_build_limits_also_apply_to_nightly(profiles):
    def run(args, repo):
        assert args[0] == "bash" and args[1].endswith("/constrained-build.sh")
        assert args[-1] == ".#minimal"
        for flag in ("--max-jobs", "--cores", "max-substitution-jobs"):
            assert args[args.index(flag) + 1] == "1"
        Path(args[-2]).symlink_to(generations.STORE / "minimal")

    profiles.build("minimal", "nightly", source=profiles.repo, run=run)


def test_interruption_and_rollback(profiles):
    p = profiles
    initial = deploy(p)
    new = p.build("workstation", "test")
    p.activate(new)
    assert p.active() == new
    p.restore()
    p.restore()
    assert p.active() == initial and p.matches("server")
    assert p.select()[0] == "server"
    assert p.select("workstation")[0] == "workstation"
    p.activate(new)
    p.finish(new)
    p.activate(initial, rollback=True)
    p.finish(initial)
    assert p.active() == initial


def test_later_user_change_blocks_recovery(profiles):
    p = profiles
    p.activate(p.build("server", "test"))
    p.current.unlink()
    p.current.write_text("user data")
    with pytest.raises(NixProfileError, match="Unmanaged"):
        p.restore()
    assert p.current.read_text() == "user data" and p.pending.exists()


def test_refuse_stale_candidate(profiles):
    key = profiles.build("server", "test")
    (profiles.repo / "flake.lock").write_text("changed")
    with pytest.raises(NixProfileError, match="plan changed"):
        profiles.activate(key)
    assert not profiles.active()


def test_missing_analyzer_blocks_activation(profiles):
    (generations.STORE / "workstation/bin/rust-analyzer").unlink()
    with pytest.raises(NixProfileError, match="rust-analyzer"):
        profiles.build("workstation", "test")
    assert not profiles.active()


def test_real_installer_reuses_and_restores(profiles, monkeypatch):
    p = profiles
    monkeypatch.setattr(installer, "link_config", lambda *a, **kw: None)
    monkeypatch.setattr(installer, "run_verify", lambda *a, **kw: 0)

    def install(role):
        return installer.run_install(p.repo, role=role, environ=p.env)

    assert install("server") == 0
    key = p.active()
    assert key and install("auto") == 0
    assert p.active() == key
    monkeypatch.setattr(installer, "run_verify", lambda *a, **kw: 1)
    assert install("workstation") == 1
    assert p.active() == key and not p.pending.exists()


def test_first_install_recovery(profiles):
    p = profiles
    p.activate(p.build("server", "test"))
    p.restore()
    assert p.active() is None


@pytest.mark.parametrize("fault", ["interrupt", "verification"])
def test_link_failure_recovers_and_retries(profiles, monkeypatch, fault):
    p = profiles
    (p.repo / "config").symlink_to(Path(__file__).resolve().parents[1] / "config")
    original = installer.OperationJournal.mark_applied

    def interrupt(journal, index):
        original(journal, index)
        if index == 2:
            raise KeyboardInterrupt

    def install():
        return installer.run_install(p.repo, role="server", environ=p.env)

    with monkeypatch.context() as patch:
        if fault == "interrupt":
            patch.setattr(installer.OperationJournal, "mark_applied", interrupt)
            with pytest.raises(KeyboardInterrupt):
                install()
        else:
            patch.setattr(installer, "run_verify", lambda *a, **kw: 1)
            assert install() == 1
    assert p.active() is None
    assert not (Path(p.env["HOME"]) / ".config/fish/config.fish").is_symlink()
    assert not installer.ManifestRepository.from_environment(p.env).pending()
    monkeypatch.setattr(installer, "run_verify", lambda *a, **kw: 0)
    assert install() == 0
    assert (Path(p.env["HOME"]) / ".config/fish/config.fish").is_symlink()


def test_retry_after_hard_stop(profiles, monkeypatch):
    p = profiles
    key = p.build("server", "test")
    journal = installer.OperationJournal("install", p.repo, environ=p.env)
    journal.data.update(role="server", target=p.identity())
    journal.transition("applying")
    p.activate(key)
    monkeypatch.setattr(installer, "link_config", lambda *a, **kw: None)
    monkeypatch.setattr(installer, "run_verify", lambda *a, **kw: 0)
    assert installer.run_install(p.repo, role="auto", environ=p.env) == 0
    assert p.matches("server")
    assert p.record(p.active())["verified"]
    assert not p.pending.exists()


def test_verify_rejects_interrupted_activation(profiles, monkeypatch):
    from dotfiles_setup import cli

    p = profiles
    monkeypatch.setattr(cli, "REPO_ROOT", p.repo)
    monkeypatch.setenv("HOME", p.env["HOME"])
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    monkeypatch.setattr(cli, "run_verify", lambda *args, **kwargs: 0)
    candidate = p.build("server", "test")
    p.activate(candidate)
    assert cli.main(["verify"]) == 1
    assert cli.main(["verify", "--candidate", candidate]) == 0
    p.finish(candidate)
    assert cli.main(["verify"]) == 0
