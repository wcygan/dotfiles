"""Build and rehearse a private webOS shell from the controller."""

from __future__ import annotations

import argparse
import hashlib
import io
import os
import pty
import re
import select
import shlex
import subprocess
import tarfile
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from dotfiles_setup import embedded_build

_ALPINE = "alpine@sha256:b5ac4df5e99669dffdfe70f57cf3002dc86c84de66424814811c8c035428ed4a"
_SCRIPT = Path(__file__).with_suffix(".sh")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class Bundle:
    release: str
    archive: bytes

    def args(self, expected: str) -> list[str]:
        required = (len(self.archive) + 1023) // 1024
        return ["deploy", expected, self.release, digest(self.archive), str(required)]


def pack(root: Path) -> Bundle:
    """Only send regular files created in our private build, never an external tar."""
    stream = io.BytesIO()
    manifest = bytearray()
    with tarfile.open(fileobj=stream, mode="w", format=tarfile.USTAR_FORMAT) as tar:

        def add(name: str, data: bytes, mode: int) -> None:
            entry = tarfile.TarInfo(name)
            entry.size, entry.mode = len(data), mode
            tar.addfile(entry, io.BytesIO(data))

        for path in sorted(root.rglob("*")):
            name = path.relative_to(root).as_posix()
            if path.is_symlink() or not re.fullmatch(r"[a-zA-Z0-9._/-]+", name):
                raise ValueError(f"Unexpected embedded path: {name}")
            if path.is_dir():
                continue
            if not path.is_file() or name == "SHA256SUMS":
                raise ValueError(f"Unexpected embedded file: {name}")
            data = path.read_bytes()
            manifest.extend(f"{digest(data)}  {name}\n".encode())
            add(name, data, 0o700 if path.stat().st_mode & 0o111 else 0o600)
        add("SHA256SUMS", manifest, 0o600)
    return Bundle(digest(manifest), stream.getvalue())


def assemble(repo: Path) -> Bundle:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory) / "payload"
        embedded_build.build(repo, root)
        for name in ("init.fish", "starship.toml"):
            (root / name).write_bytes((repo / "config/embedded" / name).read_bytes())
        return pack(root)


def script(args: list[str]) -> list[str]:
    return ["sh", "-c", _SCRIPT.read_text(), "embedded", *args]


def _terminal(container: str) -> None:
    master, slave = pty.openpty()
    cmd = ["docker", "exec", "-it", container, *script(["shell"])]
    try:
        with subprocess.Popen(cmd, stdin=slave, stdout=slave, stderr=slave) as proc:
            data = bytearray()
            sent = False
            deadline = time.monotonic() + 20
            try:
                while time.monotonic() < deadline:
                    if select.select([master], [], [], 0.2)[0]:
                        data.extend(os.read(master, 8192))
                        if not sent and "→".encode() in data:
                            os.write(master, b"echo got-''input | rg --color never input\rexit\r")
                            sent = True
                    elif proc.poll() is not None:
                        break
                if proc.poll() != 0 or b"got-input" not in data or b"Read-only file" in data:
                    raise ValueError(f"Interactive Fish failed: {data[-450:]!r}")
            finally:
                if proc.poll() is None:
                    proc.kill()
    finally:
        os.close(slave)
        os.close(master)


def rehearse(bundle: Bundle) -> None:
    """Run the very same transfer and selector protocol on an isolated ARM64 host."""
    container = subprocess.check_output(
        [
            "docker",
            "run",
            "--rm",
            "-d",
            "--platform",
            "linux/arm64",
            "--network",
            "none",
            "--hostname",
            "LGwebOSTV",
            "--read-only",
            "--memory",
            "256m",
            "--memory-swap",
            "256m",
            "--tmpfs",
            "/media:rw,exec,nosuid,nodev,size=224m,mode=0755",
            _ALPINE,
            "sleep",
            "300",
        ],
        text=True,
    ).strip()
    try:
        cmd = ["docker", "exec", "-i", container]

        def run(args: list[str], data: bytes = b"") -> str:
            return subprocess.check_output([*cmd, *script(args)], input=data, text=False).decode()

        def expect(active: str, previous: str) -> None:
            result = run(["inspect"])
            if f"active={active} previous={previous}" not in result or "lock present" in result:
                raise ValueError(f"Unexpected selector: {result}")

        def reject(args: list[str], reason: bytes, data: bytes = b"") -> None:
            result = subprocess.run([*cmd, *script(args)], input=data, capture_output=True)
            if not result.returncode or reason not in result.stderr:
                raise ValueError(f"Expected rejection {reason!r}, got {result.stderr[-200:]!r}")

        # Model the actual webOS permissions in the disposable container.
        subprocess.run([*cmd, "chmod", "777", "/media"], check=True)
        reject(["inspect"], b"unsafe parent directory")
        subprocess.run([*cmd, "chmod", "755", "/media"], check=True)
        release = bundle.release
        expect("-", "-")
        upload = bundle.args("-")
        reject(upload, b"incomplete transfer", b"truncated")
        expect("-", "-")
        print(run(upload, bundle.archive), end="")
        run(bundle.args(release))
        expect(release, "-")
        reject(["rollback", "-"], b"active release changed")
        # A complete, checksummed transfer with a broken executable must fail
        # before activation. Exercise this separately from transport corruption.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "bin").mkdir()
            bad = root / "bin/rg"
            bad.write_text("#!/bin/sh\necho broken-candidate >&2\nexit 1\n")
            bad.chmod(0o755)
            broken = pack(root)
            reject(broken.args(release), b"broken-candidate", broken.archive)
        expect(release, "-")
        run(["rollback", release])
        expect("-", release)
        run(["rollback", "-"])
        expect(release, "-")
        # Exercise the interactive shell through a real terminal, without a writable root.
        _terminal(container)
        print(
            "ARM64 rehearsal passed: transfer failure, retry, stale state, failed upgrade, "
            "rollback, reactivation and interactive Fish"
        )
    finally:
        subprocess.run(["docker", "rm", "-f", container], check=True, stdout=subprocess.DEVNULL)


def configure(parser: argparse.ArgumentParser) -> None:
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("rehearse", help="Build and test in Docker without contacting a device")
    for action in ("inspect", "deploy", "shell", "rollback"):
        command = actions.add_parser(action)
        command.add_argument(
            "--host", required=True, help="Trusted SSH alias with a known host key"
        )
        if action in ("deploy", "rollback"):
            command.add_argument("--expect", required=True, help="Current ID or 'none'")
            command.add_argument("--apply", action="store_true", required=True)
        if action == "deploy":
            command.add_argument("--release", required=True, help="Exact rehearsed release ID")


def run(repo: Path, args: argparse.Namespace) -> int:
    if args.action == "rehearse":
        bundle = assemble(repo)
        rehearse(bundle)
        print(f"release={bundle.release} bytes={len(bundle.archive)}")
        return 0

    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", args.host):
        raise ValueError("Use a plain SSH host alias")
    remote = [args.action]
    data = None
    if args.action in ("deploy", "rollback"):
        expected = "-" if args.expect == "none" else args.expect
        if not re.fullmatch(r"-|[0-9a-f]{64}", expected):
            raise ValueError("Invalid expected ID")
        if args.action == "deploy":
            bundle = assemble(repo)
            if bundle.release != args.release:
                raise ValueError("Payload changed. Rehearse the new release first.")
            remote = bundle.args(expected)
            data = b"" if expected == bundle.release else bundle.archive
        else:
            remote.append(expected)
    ssh = [
        "ssh",
        "-oBatchMode=yes",
        "-oStrictHostKeyChecking=yes",
        "-oConnectTimeout=10",
        "-t" if args.action == "shell" else "-T",
        args.host,
        shlex.join(script(remote)),
    ]
    return subprocess.run(ssh, input=data).returncode
