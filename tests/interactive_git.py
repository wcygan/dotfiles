"""Exercise terminal paging and patch selection using an installed Git configuration."""

from __future__ import annotations

import argparse
import os
import pty
import select
import shutil
import subprocess
import tempfile
import termios
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def check_git(home: Path, git: Path, search_path: str) -> None:
    """Keep all project/index changes inside a disposable repository."""

    env = {
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "PATH": search_path,
        "GIT_CONFIG_NOSYSTEM": "1",
        "TERM": "xterm-256color",
        "DELTA_PAGER": "cat",  # Avoid a nested interactive less in the test terminal.
        "LC_ALL": "C",
    }
    with tempfile.TemporaryDirectory(prefix="dotfiles-terminal-git-") as temp:
        project = Path(temp)

        def run(*args: str, terminal: bool = False, answer: bytes = b"") -> bytes:
            command = [git, *args]
            if not terminal:
                return subprocess.check_output(command, cwd=project, env=env, timeout=10)
            master, slave = pty.openpty()
            try:
                termios.tcsetwinsize(slave, (48, 100))
                # Drain the terminal as Git writes. A colorized diff can fill
                # the PTY buffer before the child exits, especially on macOS.
                output = bytearray()
                with ThreadPoolExecutor(max_workers=1) as pool:
                    child = pool.submit(
                        subprocess.run,
                        command,
                        cwd=project,
                        env=env,
                        input=answer,
                        stdout=slave,
                        stderr=slave,
                        timeout=10,
                        check=False,
                    )
                    while not child.done() or select.select([master], [], [], 0)[0]:
                        if select.select([master], [], [], 0.05)[0]:
                            output.extend(os.read(master, 4096))
                    result = child.result()
                if result.returncode:
                    raise RuntimeError(f"git {args} failed in a terminal: {bytes(output)!r}")
                return bytes(output)
            finally:
                os.close(slave)
                os.close(master)

        run("init", "-q")
        if run("config", "alias.s").strip() != b"status -sb":
            raise RuntimeError("Git did not read the portable settings")
        path = project / "demo"
        path.write_text("before\n")
        run("add", "demo")
        path.write_text("after\n")
        diff = run("diff", terminal=True)
        if b"before" not in diff or b"after" not in diff:
            raise RuntimeError("Terminal diff did not show the change")
        run("add", "-p", terminal=True, answer=b"y\n")
        if run("show", ":demo") != path.read_bytes():
            raise RuntimeError("Interactive patch selection did not stage the change")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--with-delta", action="store_true")
    args = parser.parse_args()
    home = Path.home()
    profile = home / ".local/state/dotfiles/current/bin"
    search_path = f"{profile}:/bin:/usr/bin"
    if bool(shutil.which("delta", path=search_path)) != args.with_delta:
        raise RuntimeError("Unexpected Delta availability in the selected profile")
    check_git(home, profile / "git", search_path)
    mode = "with Delta" if args.with_delta else "without Delta"
    print(f"Git terminal diff and patch selection passed {mode}")
