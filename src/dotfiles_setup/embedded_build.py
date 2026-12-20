"""Assemble a relocatable ARM64 Linux kit using Nix on the build machine.

Requires flakes and access to a substituter carrying the locked aarch64-linux
packages (or a suitable Nix builder). Only host patchelf executes here. The
target uses /bin/sh and the bundled glibc loader, never a target Nix store.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from dotfiles_setup.generations import NIX

_TOOLS = ("fish", "rg", "starship")
_LOADER = "ld-linux-aarch64.so.1"
_WRAPPER = """#!/bin/sh
set -eu
root=${0%/*}/..
tool=${0##*/}
unset LD_LIBRARY_PATH LD_PRELOAD LD_AUDIT
if [ "$tool" = fish ]; then
    TERMINFO="$root/share/terminfo"
    export TERMINFO
fi
exec "$root/lib/ld-linux-aarch64.so.1" --inhibit-cache --library-path "$root/lib" \\
    --argv0 "$0" "$root/libexec/$tool" "$@"
"""


def _packages(repo: Path, scratch: Path) -> list[Path]:
    host = subprocess.check_output(
        [*NIX, "eval", "--impure", "--raw", "--expr", "builtins.currentSystem"],
        cwd=repo,
        text=True,
    )
    # Keep temporary GC roots alive until all dependencies have been copied.
    subprocess.run(
        [
            *NIX,
            "build",
            "--no-update-lock-file",
            "--out-link",
            str(scratch / "pkg"),
            f".#legacyPackages.{host}.embedded-tools.patchelf.out",
            *(
                f".#legacyPackages.aarch64-linux.embedded-tools.{name}.out"
                for name in ("fish", "ripgrep", "starship", "ncurses")
            ),
        ],
        cwd=repo,
        check=True,
    )
    return [link.resolve(strict=True) for link in scratch.glob("pkg*")]


def _one(choices: set[Path], name: str) -> Path:
    matches = {path.resolve() for path in choices if path.is_file()}
    if len(matches) != 1:
        raise ValueError(f"Expected exactly one embedded dependency for {name}: {matches}")
    return matches.pop()


def _assemble(packages: list[Path], root: Path) -> None:
    def binary(name: str) -> Path:
        return _one({pkg / "bin" / name for pkg in packages}, name)

    patchelf = binary("patchelf")

    def inspect(flag: str, elf: Path) -> str:
        return subprocess.check_output([patchelf, flag, elf], text=True).strip()

    for directory in ("bin", "lib", "libexec", "share/terminfo/x"):
        (root / directory).mkdir(parents=True)

    # Nix on case-insensitive macOS may suffix the 'x' directory to avoid 'X'.
    term = "xterm-256color"
    sources = {f for pkg in packages for f in pkg.glob(f"share/terminfo/*/{term}")}
    shutil.copyfile(_one(sources, term), root / "share/terminfo/x" / term)

    programs = {name: binary(name) for name in _TOOLS}
    loaders = {Path(inspect("--print-interpreter", elf)) for elf in programs.values()}
    loader = _one(loaders, _LOADER)
    if loader.name != _LOADER:
        raise ValueError(f"Expected an ARM64 Linux interpreter, found {loader}")

    # Collect the transitive ELF dependencies from Nix search paths only.
    # Flatten them into a single directory and reject ambiguous sonames.
    libraries = {_LOADER: loader}
    pending = [*programs.values(), loader]
    while pending:
        elf = pending.pop()
        paths = {Path(p) for p in inspect("--print-rpath", elf).split(":") if p}
        paths.add(loader.parent)
        if any(not path.is_relative_to("/nix/store") for path in paths):
            raise ValueError(f"Unexpected library path in {elf}")
        for name in inspect("--print-needed", elf).splitlines():
            if Path(name).name != name:
                raise ValueError(f"Non-relocatable dependency {name} in {elf}")
            lib = _one({path / name for path in paths}, name)
            if name not in libraries:
                libraries[name] = lib
                pending.append(lib)
            elif libraries[name] != lib:
                raise ValueError(f"Conflicting embedded library {name}")

    for name, path in libraries.items():
        shutil.copy(path, root / "lib" / name)
    for name, path in programs.items():
        shutil.copy(path, root / "libexec" / name)
        wrapper = root / "bin" / name
        wrapper.write_text(_WRAPPER)
        wrapper.chmod(0o755)


def build(repo: Path, output: Path) -> None:
    """Create a new payload directory, leaving existing outputs untouched."""
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        scratch = Path(tmp)
        _assemble(_packages(repo, scratch), scratch / "payload")
        (scratch / "payload").rename(output)
