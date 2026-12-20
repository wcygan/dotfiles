"""Measure each role in a disposable home with optional machine-specific budgets."""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import pty
import select
import signal
import statistics
import subprocess
import tempfile
import time
from contextlib import suppress
from functools import partial
from pathlib import Path

from macos_e2e import REPO_ROOT, isolated_environment


def first_prompt_ms(fish: str, env: dict[str, str]) -> float:
    """Measure an interactive login including bindings, prompt events and rendering."""
    start = time.perf_counter()
    pid, terminal = pty.fork()
    if pid == 0:
        try:
            os.chdir(env["HOME"])
            os.execve(fish, [fish, "--private", "-il"], env)
        finally:
            os._exit(127)
    output = bytearray()
    try:
        # Fish emits OSC 133 B when it finishes painting the prompt.
        while b"\x1b]133;B" not in output:
            remaining = 10 - (time.perf_counter() - start)
            if remaining <= 0 or not select.select([terminal], [], [], remaining)[0]:
                raise TimeoutError("Fish did not finish drawing the prompt")
            chunk = os.read(terminal, 8192)
            if not chunk:
                raise RuntimeError("Fish exited during startup")
            output.extend(chunk)
            if b"\x1b[0c" in output:
                os.write(terminal, b"\x1b[?1;2c")
                output = output.replace(b"\x1b[0c", b"")
        elapsed = time.perf_counter() - start
        if "→".encode() not in output:
            raise RuntimeError("Expected the configured Starship prompt")
        return elapsed * 1000
    finally:
        os.close(terminal)
        with suppress(ProcessLookupError):
            os.kill(pid, signal.SIGKILL)
        os.waitpid(pid, 0)


def benchmark(role: str, runs: int) -> dict:
    with tempfile.TemporaryDirectory(prefix="dotfiles-benchmark-") as folder:
        env = isolated_environment(Path(folder), reuse_rustup=False)
        env["TERM"] = "xterm-256color"
        current = Path(env["XDG_STATE_HOME"]) / "dotfiles/current"
        setup = str(REPO_ROOT / "bootstrap.sh")

        def measure(*cmd: str) -> float:
            start = time.perf_counter()
            subprocess.run(cmd, check=True, env=env, cwd=env["HOME"], stdout=subprocess.DEVNULL)
            return (time.perf_counter() - start) * 1000

        first = measure(setup, "install", "--role", role)
        original = current.readlink()
        env["NIX_CONFIG"] = env.get("NIX_CONFIG", "") + "\nsubstituters =\n"
        metrics = {"first_install_ms": round(first, 2)}
        cases = {
            "install": (setup, "install"),
            "verify": (setup, "verify"),
            "status": (setup, "status"),
            "recover": (setup, "recover"),
            "fish": (str(current / "bin/fish"),),
        }
        env.pop("STARSHIP_CONFIG", None)
        for name, args in cases.items():
            sample = (
                partial(first_prompt_ms, args[0], env)
                if name == "fish"
                else partial(measure, *args)
            )
            sample()
            samples = sorted(sample() for _ in range(runs))
            metrics[name] = {
                "median_ms": round(statistics.median(samples), 2),
                "p95_ms": round(samples[math.ceil(runs * 0.95) - 1], 2),
            }
        if current.readlink() != original:
            raise RuntimeError("Repeated installation changed the active generation")
        return metrics


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--role", choices=("workstation", "server", "minimal"), required=True)
    parser.add_argument("--runs", type=int, default=20)
    parser.add_argument("--budgets", type=Path, help="JSON p95 limits in milliseconds by host/role")
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("runs must be positive")
    key = f"{platform.system()}-{platform.machine()}-{args.role}"
    results = benchmark(args.role, args.runs)
    print(json.dumps({key: results}, indent=2))
    if args.budgets:
        budgets = json.loads(args.budgets.read_text())[key]
        for name, limit in budgets.items():
            if results[name]["p95_ms"] > limit:
                raise SystemExit(f"{name} exceeded {limit} ms on {key}")
