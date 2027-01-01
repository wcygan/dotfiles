"""Run the macOS acceptance flow locally in an isolated HOME tree.

This mirrors .github/workflows/macos.yml: the installer writes only under a
temporary HOME/XDG/CODEX/RUSTUP/CARGO tree, so the host's real configuration
and Nix profile are untouched.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep", action="store_true", help="keep the isolated tree")
    parser.add_argument(
        "--reuse-rustup",
        action="store_true",
        help="reuse the host RUSTUP_HOME/CARGO_HOME instead of downloading",
    )
    parser.add_argument(
        "--skip-tests",
        action="store_true",
        help="skip make test-syntax and make test-pre",
    )
    return parser.parse_args(argv)


def isolated_environment(root: Path, *, reuse_rustup: bool) -> dict[str, str]:
    environment = dict(os.environ)
    if reuse_rustup:
        environment.setdefault(
            "RUSTUP_HOME", str(Path(environment.get("HOME", "~")).expanduser() / ".rustup")
        )
        environment.setdefault(
            "CARGO_HOME", str(Path(environment.get("HOME", "~")).expanduser() / ".cargo")
        )
    home = root / "home"
    environment.update(
        HOME=str(home),
        XDG_CONFIG_HOME=str(home / ".config"),
        XDG_CACHE_HOME=str(home / ".cache"),
        XDG_STATE_HOME=str(home / ".local/state"),
        CODEX_HOME=str(home / ".codex"),
        T3CODE_HOME=str(home / ".t3"),
    )
    if not reuse_rustup:
        environment["RUSTUP_HOME"] = str(home / ".rustup")
        environment["CARGO_HOME"] = str(home / ".cargo")
    home.mkdir(parents=True, exist_ok=True)
    return environment


def run(command: Sequence[str], *, environment: dict[str, str]) -> None:
    print("+", " ".join(command), flush=True)
    subprocess.run(command, cwd=REPO_ROOT, env=environment, check=True)


def check_settings_drift(environment: dict[str, str]) -> None:
    """A previously green workstation must expose drift before another install."""

    path = Path(environment["T3CODE_HOME"]) / "userdata/settings.json"
    expected = json.loads(path.read_bytes())
    if "defaultRuntimeMode" in expected:
        raise RuntimeError("An ordinary workstation install changed agent permissions")
    expected["defaultRuntimeMode"] = "approval-required"
    expected["storageCleanup"]["local"] = True
    changed = json.loads(json.dumps(expected))
    del changed["storageCleanup"]["worktreeKeepWhen"]
    path.write_text(json.dumps(changed))
    for command, code in (("plan", 0), ("verify", 1)):
        result = subprocess.run(
            ["./bootstrap.sh", command],
            cwd=REPO_ROOT,
            env=environment,
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != code or "+ storageCleanup.worktreeKeepWhen" not in result.stdout:
            raise RuntimeError(f"{command} did not report the missing T3 setting")
        if "defaultRuntimeMode" in result.stdout or json.loads(path.read_bytes()) != changed:
            raise RuntimeError(f"{command} exposed or changed local settings")
    run(["./bootstrap.sh", "install"], environment=environment)
    if json.loads(path.read_bytes()) != expected:
        raise RuntimeError("Install did not repair exactly the missing T3 setting")
    print("T3 settings drift detected and repaired without changing local choices", flush=True)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if platform.system() != "Darwin":
        print("macOS acceptance only runs on macOS.", file=sys.stderr)
        return 2
    root = Path(tempfile.mkdtemp(prefix="dotfiles-macos-e2e-"))
    locks = ("flake.lock", "uv.lock", "rust-toolchain.toml", "agent-skills.lock.toml")
    baseline = {name: (REPO_ROOT / name).read_bytes() for name in locks}
    environment = isolated_environment(root, reuse_rustup=args.reuse_rustup)
    print(f"isolated home: {environment['HOME']}", flush=True)
    try:
        if not args.skip_tests:
            run(["make", "test-syntax"], environment=environment)
            run(["make", "test-pre"], environment=environment)
        run(["./bootstrap.sh", "plan"], environment=environment)
        run(["./bootstrap.sh", "install"], environment=environment)
        current = Path(environment["XDG_STATE_HOME"]) / "dotfiles/current"
        initial = current.readlink()
        run(["./bootstrap.sh", "install"], environment=environment)
        if current.readlink() != initial:
            raise RuntimeError("Unchanged install switched generations")
        run(
            [str(current / "bin/python3"), "tests/interactive_git.py", "--with-delta"],
            environment=environment,
        )
        check_settings_drift(environment)
        for role in ("minimal", "server"):
            run(["./bootstrap.sh", "install", "--role", role], environment=environment)
            selected = current.readlink()
            if role == "minimal":
                run(
                    [str(current / "bin/python3"), "tests/interactive_git.py"],
                    environment=environment,
                )
            if selected == initial or not current.resolve().name.endswith(f"-dotfiles-{role}"):
                raise RuntimeError(f"Failed to switch to {role}")
            run(["./bootstrap.sh", "install"], environment=environment)
            if current.readlink() != selected:
                raise RuntimeError(f"Lost saved {role} selection")
            run(["./bootstrap.sh", "verify"], environment=environment)
            run(["./bootstrap.sh", "rollback"], environment=environment)
            if current.readlink() != initial:
                raise RuntimeError("Rollback did not restore the original generation")
        run(["./bootstrap.sh", "doctor"], environment=environment)
        run(["./bootstrap.sh", "verify"], environment=environment)
        for name, contents in baseline.items():
            if (REPO_ROOT / name).read_bytes() != contents:
                raise RuntimeError(f"Acceptance changed {name}")
    finally:
        if args.keep:
            print(f"kept isolated tree: {root}")
        else:
            shutil.rmtree(root)
    print("macOS isolated acceptance passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
