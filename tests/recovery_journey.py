"""Exercise interrupted and failed installs, recovery, and retry in a temp HOME.

The real `install` and `recover` CLI entry points, link step, journal, and
recovery run against a throwaway HOME/XDG/CODEX tree. The Nix profile, rustup,
and strict verify steps are replaced with stubs so a failure can be injected at
each boundary without touching the host profile or the network.

Run inside the dev environment:

    ./bootstrap.sh --run env PYTHONPATH=src uv run --locked python tests/recovery_journey.py
"""

from __future__ import annotations

import argparse
import contextlib
import io
import os
import shutil
import tempfile
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path

from dotfiles_setup import cli
from dotfiles_setup import installer as installer_module
from dotfiles_setup.manifest import OperationJournal, read_manifest, state_directory

Step = Callable[..., object]
failures: list[str] = []


def check(label: str, passed: bool, detail: str = "") -> None:
    print(f"[{'PASS' if passed else 'FAIL'}] {label}{f': {detail}' if detail else ''}")
    if not passed:
        failures.append(label)


def ready(*_args: object, **_kwargs: object) -> str:
    return "ready (stub)"


@contextlib.contextmanager
def isolated(root: Path) -> Iterator[dict[str, str]]:
    names = ("HOME", "XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME", "CODEX_HOME")
    saved = {name: os.environ.get(name) for name in names}
    values = {
        "HOME": str(root / "home"),
        "XDG_CONFIG_HOME": str(root / "home" / ".config"),
        "XDG_STATE_HOME": str(root / "home" / ".local" / "state"),
        "XDG_CACHE_HOME": str(root / "home" / ".cache"),
        "CODEX_HOME": str(root / "home" / ".codex"),
    }
    os.environ.update(values)
    try:
        yield values
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


@contextlib.contextmanager
def steps(*, profile: Step = ready, rustup: Step = ready) -> Iterator[None]:
    saved = (installer_module.ensure_profile, installer_module.setup_rustup,
             installer_module.run_verify)
    installer_module.ensure_profile = profile
    installer_module.setup_rustup = rustup
    installer_module.run_verify = lambda *_args, **_kwargs: 0
    try:
        yield
    finally:
        (installer_module.ensure_profile, installer_module.setup_rustup,
         installer_module.run_verify) = saved


def command(argv: Sequence[str]) -> tuple[int | str, str]:
    """Run one CLI command and return its exit code (or exception name) and output."""

    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        try:
            code: int | str = cli.main(list(argv))
        except KeyboardInterrupt:
            code = "KeyboardInterrupt"
    return code, buffer.getvalue()


def journal_state(values: dict[str, str]) -> str:
    directory = state_directory(values)
    for name in ("recovery-needed.json", "current.json"):
        path = directory / name
        if path.exists():
            state = read_manifest(path)["state"]
            if name == "current.json" or state == "recovery-needed":
                return str(state)
    return "none"


def interrupted_profile(root: Path) -> None:
    print("== Ctrl-C during the profile step, nothing changed")
    with isolated(root) as values:
        def interrupt(*_args: object, **_kwargs: object) -> str:
            raise KeyboardInterrupt

        with steps(profile=interrupt):
            code, output = command(["install"])
        check("install is interrupted", code == "KeyboardInterrupt", str(code))
        check("install says nothing needs recovery", "nothing needs recovery" in output)
        check("journal is failed", journal_state(values) == "failed", journal_state(values))
        code, output = command(["recover"])
        check("recover finds nothing", "No interrupted dotfiles operation" in output)
        with steps():
            code, _ = command(["install"])
        check("rerun install succeeds", code == 0, str(code))


def failed_rustup(root: Path) -> None:
    print("== rustup fails after links applied on a fresh HOME")
    with isolated(root) as values:
        def network_error(*_args: object, **_kwargs: object) -> str:
            raise RuntimeError("network unreachable (injected)")

        with steps(rustup=network_error):
            code, output = command(["install"])
        fish = Path(values["XDG_CONFIG_HOME"]) / "fish"
        check("install fails", code == 1, str(code))
        check("links step passed", "[PASS] links: complete" in output)
        check("links are kept", fish.is_symlink())
        check("journal is failed", journal_state(values) == "failed", journal_state(values))
        code, output = command(["recover"])
        check("recover finds nothing", "No interrupted dotfiles operation" in output)
        with steps():
            code, _ = command(["install"])
        check("rerun install succeeds", code == 0, str(code))
        check("links are still in place", fish.is_symlink())


def interrupted_links(root: Path) -> None:
    print("== Ctrl-C in the middle of the link batch")
    with isolated(root) as values:
        original = OperationJournal.mark_applied
        calls = [0]

        def interrupt_on_third(self: OperationJournal, index: int) -> None:
            calls[0] += 1
            if calls[0] == 3:
                raise KeyboardInterrupt
            original(self, index)

        OperationJournal.mark_applied = interrupt_on_third  # type: ignore[method-assign]
        try:
            with steps():
                code, output = command(["install"])
        finally:
            OperationJournal.mark_applied = original  # type: ignore[method-assign]
        state = journal_state(values)
        check("install is interrupted", code == "KeyboardInterrupt", str(code))
        check("install asks for recovery", "run ./bootstrap.sh recover" in output)
        check("journal is recovery-needed", state == "recovery-needed", state)
        with steps():
            code, output = command(["install"])
        check("next install is refused", code == 1 and "recover" in output, str(code))
        code, output = command(["recover"])
        check("recover preview lists entries", "restore the prior" in output)
        code, output = command(["recover", "--apply", "--yes"])
        check("recover apply completes", code == 0 and "Recovery completed" in output, str(code))
        with steps():
            code, _ = command(["install"])
        check("install after recovery succeeds", code == 0, str(code))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--keep", action="store_true", help="retain the temp tree")
    args = parser.parse_args(argv)
    root = Path(tempfile.mkdtemp(prefix="dotfiles-recovery-journey-"))
    print(f"isolated root: {root}", flush=True)
    try:
        for index, journey in enumerate((interrupted_profile, failed_rustup, interrupted_links)):
            journey(root / str(index))
    finally:
        if args.keep:
            print(f"kept isolated tree: {root}")
        else:
            shutil.rmtree(root)
    if failures:
        print(f"recovery journey failed: {', '.join(failures)}")
        return 1
    print("recovery journey passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
