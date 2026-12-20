"""Build immutable role environments and switch a private, GC-rooted profile."""

from __future__ import annotations

import json
import os
import platform
import re
import subprocess
import time
import uuid
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dotfiles_setup.manifest import _atomic_json, _open_manifest_directory
from dotfiles_setup.nix_profile import NixProfileError, ProfileElement, _flake_fingerprint
from dotfiles_setup.paths import UserPathContext

STORE = Path("/nix/store")
ROLES = ("workstation", "server", "minimal")
MINIMAL_LIMIT = 2 * 1024**3
ESSENTIALS = (
    "python3",
    "uv",
    "fish",
    "starship",
    "direnv",
    "git",
    "rg",
    "nvim",
    "tmux",
)
CORE = ESSENTIALS + ("gh", "talosctl")
MINIMAL = ESSENTIALS + ("fzf", "zoxide")
RUST = ("rustc", "cargo", "rustfmt", "cargo-clippy", "rust-analyzer")
NIX = ["nix", "--extra-experimental-features", "nix-command flakes"]


def _memory_limit(root: Path) -> tuple[int, str] | None:
    """Use capacity, never transient free memory or swap, to select a role."""
    limits = []
    for name, source in (
        ("proc/meminfo", "RAM"),
        ("sys/fs/cgroup/memory.max", "cgroup limit"),
        ("sys/fs/cgroup/memory/memory.limit_in_bytes", "cgroup limit"),
    ):
        try:
            value = (root / name).read_text(encoding="ascii").strip()
        except (OSError, UnicodeError):
            continue
        if name == "proc/meminfo":
            match = re.search(r"^MemTotal:[ \t]+([0-9]+)[ \t]+kB$", value, re.MULTILINE)
            if not match:
                continue
            size = int(match[1]) * 1024
        elif value.isdecimal():
            size = int(value)
        else:
            continue
        if size > 0:
            limits.append((size, source))
    return min(limits, default=None)


def detect(system: str, release: str, root: Path = Path("/")) -> tuple[str, str]:
    """Use persistent evidence, independent of the invoking terminal."""
    if system == "Darwin":
        return "workstation", "macOS"
    if system != "Linux":
        raise NixProfileError(f"Unsupported host: {system}")
    limit = _memory_limit(root)
    if limit and limit[0] <= MINIMAL_LIMIT:
        return "minimal", f"{limit[0] // 1024**2} MiB {limit[1]} (at most 2 GiB)"
    if "microsoft" in release.lower() or (root / "proc/sys/fs/binfmt_misc/WSLInterop").exists():
        return "workstation", "WSL"
    desktop = (
        any(
            any((root / "usr/share" / name).glob("*.desktop"))
            for name in ("xsessions", "wayland-sessions")
        )
        or (root / "etc/systemd/system/display-manager.service").exists()
    )
    target = root / "etc/systemd/system/default.target"
    if desktop and target.resolve().name == "multi-user.target":
        raise NixProfileError("Desktop and server signals conflict. Specify --role.")
    if desktop:
        return "workstation", "desktop session or display manager"
    return "server", "headless Linux"


def required_tools(role: str) -> tuple[str, ...]:
    return {
        "minimal": MINIMAL,
        "server": CORE,
        "workstation": CORE + RUST + ("rustup", "node"),
    }[role]


def check_tools(path: Path, role: str) -> None:
    for name in required_tools(role):
        tool = path / "bin" / name
        if not tool.is_file() or not os.access(tool, os.X_OK):
            raise NixProfileError(f"Missing {name} in {path}")
    if role == "workstation":

        def probe(name: str) -> None:
            result = subprocess.run(
                [path / "bin" / name, "--version"], cwd="/", capture_output=True, timeout=10
            )
            if result.returncode:
                raise NixProfileError(f"{name} failed its version probe in {path}")

        with ThreadPoolExecutor(max_workers=len(RUST)) as pool:
            list(pool.map(probe, RUST))


class Generations:
    def __init__(self, repo: Path, environ: Mapping[str, str]):
        self.repo = repo.resolve()
        self.env = environ
        self.state = UserPathContext.from_environment(environ).state_directory
        self.current = self.state / "current"
        self.pending = self.state / "switch.json"
        self.history = self.state / "generations"
        self.system = f"{platform.machine()}-{platform.system()}"

    def path(self, key: str) -> Path:
        if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{32}", key):
            raise NixProfileError("Invalid generation ID")
        return self.history / key / "profile"

    def active(self) -> str | None:
        if not self.current.is_symlink():
            if self.current.exists():
                raise NixProfileError(f"Unmanaged destination: {self.current}")
            return None
        target = self.current.readlink()
        key = target.parent.name
        if target != self.path(key):
            raise NixProfileError("Unexpected current profile link")
        return key

    def record(self, key: str) -> dict:
        path = self.path(key)
        receipt = path.with_name("receipt.json")
        if receipt.is_symlink() or path.parent.is_symlink() or self.history.is_symlink():
            raise NixProfileError("Unexpected link in generation metadata")
        record = json.loads(receipt.read_text())
        if (
            record["repo"] != str(self.repo)
            or record["system"] != self.system
            or record["role"] not in ROLES
            or record["store"] != str(path.resolve(strict=True))
            or not path.is_symlink()
            or path.resolve().parent != STORE
        ):
            raise NixProfileError("Generation origin, system or store path changed")
        return record

    def select(self, override: str | None = None) -> tuple[str, str]:
        if override:
            if override not in ROLES:
                raise NixProfileError("Unknown role")
            return override, "explicit override"
        key = self.active()
        if key:
            saved = self.record(key)
            return saved["role"], "saved generation"
        selected, reason = detect(platform.system(), platform.release())
        home = UserPathContext.from_environment(self.env).home
        if selected == "server" and (home / ".nix-profile/bin/zed").exists():
            raise NixProfileError("Existing workstation on headless Linux. Specify --role.")
        return selected, reason

    def plan(self, override: str | None = None) -> tuple[str, str, bool]:
        role, reason = self.select(override)
        return role, reason, not self.matches(role)

    def identity(self, repo: Path | None = None) -> str:
        fingerprint = _flake_fingerprint(repo or self.repo)
        if not fingerprint:
            raise NixProfileError("Missing Nix source or lock")
        return fingerprint

    def matches(self, role: str) -> bool:
        key = self.active()
        if not key:
            return False
        record = self.record(key)
        return record["role"] == role and record["source"] == self.identity()

    def element(self) -> ProfileElement:
        key = self.active()
        if not key:
            raise NixProfileError("No active generation")
        record = self.record(key)
        return ProfileElement(record["role"], self.repo.as_uri(), (Path(record["store"]),), True)

    def build(self, role: str, reason: str, *, source: Path | None = None, run=None) -> str:
        repo = source or self.repo
        before = self.identity(repo)
        key = uuid.uuid4().hex
        path = self.path(key)

        with _open_manifest_directory(self.history, create=True) as fd:
            os.mkdir(key, mode=0o700, dir_fd=fd)
        args = [*NIX, "build", "--no-update-lock-file"]
        if role == "minimal":
            args[:0] = ["bash", str(Path(__file__).with_name("constrained-build.sh"))]
            args.extend(["--max-jobs", "1", "--cores", "1"])
            args.extend(["--option", "max-substitution-jobs", "1"])
        args.extend(["--out-link", str(path), f".#{role}"])
        if run:
            run(args, repo)
        else:
            for attempt in range(3):
                result = subprocess.run(
                    args, cwd=repo, env=self.env, text=True, stderr=subprocess.PIPE
                )
                if not result.returncode:
                    break
                if attempt == 2 or not re.search(
                    "timed out|connection reset|temporary failure|HTTP error 50[234]",
                    result.stderr,
                    re.I,
                ):
                    raise NixProfileError(result.stderr.strip())
                time.sleep(2**attempt)
        if before != self.identity(repo):
            raise NixProfileError("Inputs changed while building")
        check_tools(path, role)
        revision = (
            subprocess.run(
                [path / "bin/git", "rev-parse", "HEAD"],
                cwd=self.repo,
                text=True,
                capture_output=True,
            ).stdout.strip()
            if (self.repo / ".git").exists()
            else ""
        )
        _atomic_json(
            path.with_name("receipt.json"),
            {
                "role": role,
                "system": self.system,
                "repo": str(self.repo),
                "reason": reason,
                "store": str(path.resolve(strict=True)),
                "source": before,
                "revision": revision,
                "previous": self.active(),
                "verified": False,
                "created": time.time_ns(),
            },
        )
        return key

    def _switch(self, old: str | None, new: str | None) -> None:
        if self.active() != old:
            raise NixProfileError("Active profile changed during switch")
        if new:
            self.record(new)
            temp = self.state / f".current-{uuid.uuid4().hex}"
            temp.symlink_to(self.path(new))
            temp.replace(self.current)
        elif old:
            self.current.unlink()

    def bind_candidate(self, key: str, fingerprint: str) -> None:
        """Rebind a tested temporary checkout after the identical lock is applied."""
        record = self.record(key)
        if record["verified"] or self.identity() != fingerprint:
            raise NixProfileError("Staged inputs differ from installed inputs")
        record["source"] = fingerprint
        _atomic_json(self.path(key).with_name("receipt.json"), record)

    def activate(self, key: str, *, rollback: bool = False) -> None:
        record = self.record(key)
        if self.pending.is_symlink() or self.pending.exists():
            raise NixProfileError("An earlier activation needs recovery")
        old = self.active()
        if rollback:
            if not record["verified"]:
                raise NixProfileError("Rollback requires a verified generation")
        elif record["previous"] != old or record["source"] != self.identity():
            raise NixProfileError("Activation plan changed")
        _atomic_json(self.pending, {"old": old, "new": key, "repo": str(self.repo)})
        self._switch(old, key)

    def finish(self, key: str) -> None:
        record = self.record(key)
        if self.active() != key or json.loads(self.pending.read_text())["new"] != key:
            raise NixProfileError("Activation changed during verification")
        record["verified"] = True
        _atomic_json(self.path(key).with_name("receipt.json"), record)
        self.pending.unlink()

    def restore(self) -> None:
        if self.pending.is_symlink():
            raise NixProfileError("Unexpected link in switch journal")
        if not self.pending.exists():
            return
        transaction = json.loads(self.pending.read_text())
        old, new = transaction["old"], transaction["new"]
        if transaction["repo"] != str(self.repo) or self.active() not in (old, new):
            raise NixProfileError("Conflicting activation. Inspect current and switch.json.")
        if old:
            record = self.record(old)
            if not record["verified"]:
                raise NixProfileError("Previous generation is unverified")
            check_tools(self.path(old), record["role"])
        if self.active() == new:
            self.record(new)
            self._switch(new, old)
        self.pending.unlink()
