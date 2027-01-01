"""Keep writable files beside portable links, including on upgrades from directory links."""

from __future__ import annotations

import codecs
import hashlib
import json
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from dotfiles_setup.destinations import DestinationState, classify
from dotfiles_setup.errors import LinkError
from dotfiles_setup.mutations import (
    DirectoryMutation,
    FileInputState,
    FileMutation,
    capture_file_input,
)
from dotfiles_setup.paths import UserPathContext

LOCAL_DIRECTORIES = ("git", "fish", "nvim", "zed")
LOCAL_FILES = {
    "git-includes": "git/config",
    "git-identity": "git/config.local",
    "fish-variables": "fish/fish_variables",
    "nvim-lock": "nvim/lazy-lock.json",
}
ZED_STATE = ("prompts", "conversations", "themes")
ABSENT = FileInputState(kind="absent")


@dataclass(frozen=True)
class PreparedFile:
    """A guarded write, with display text that never contains local setting values."""

    mutation: FileMutation
    success_message: str
    changes: tuple[str, ...] = ()
    label: str = ""

    @property
    def description(self) -> str:
        action = "create" if self.mutation.precondition == ABSENT else "update"
        details = ", ".join(self.changes)
        suffix = f" ({details})" if details else ""
        label = f"{self.label} in " if self.label else ""
        return f"{action} {label}{self.mutation.visible_destination}{suffix}"


def _local_file(
    destination: Path,
    source: str,
    contents: bytes,
    *,
    prior: FileInputState = ABSENT,
    changes: tuple[str, ...] = (),
) -> PreparedFile:
    mutation = FileMutation(
        destination=destination,
        visible_destination=destination,
        source=source,
        contents=contents,
        mode=prior.mode if prior.kind == "file" else 0o600,
        precondition=prior,
    )
    return PreparedFile(mutation, f"-> Prepared local {destination}", changes)


GIT_INCLUDES = ("config.shared", "config.local")


def _git_header(paths: tuple[str, ...]) -> bytes:
    if not paths:
        return b""
    return ("[include]\n" + "".join(f"    path = {path}\n" for path in paths)).encode()


def _missing_git_includes(body: bytes, destination: Path) -> tuple[str, ...]:
    if not body:
        return GIT_INCLUDES
    if body.replace(b"\r\n", b"\n") == _git_header(GIT_INCLUDES):
        return ()
    # Ask Git about the captured bytes. This handles quoted paths, comments and
    # repeated sections without following includes or revealing private values.
    result = subprocess.run(
        ["git", "config", "--no-includes", "-z", "--file", "-", "--get-all", "include.path"],
        input=body, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    )
    if result.returncode not in (0, 1):
        raise LinkError(f"Cannot parse Git configuration at {destination}")
    includes = result.stdout.split(b"\0")
    return tuple(path for path in GIT_INCLUDES if path.encode() not in includes)


def _git_config(config: Path, xdg: Path, migrating: bool) -> PreparedFile | None:
    # The checkout's compatibility file may contain writes from git --global
    # through a legacy directory link. Never seed those into a different home.
    destination = xdg / "git/config"
    if migrating:
        prior = ABSENT
        contents = _read_state(config / "git/config")
    else:
        if destination.is_symlink():
            raise LinkError(
                f"Git needs a writable local file. Inspect the symlink at {destination}"
            )
        captured = capture_file_input(destination)
        prior, contents = captured.state, captured.contents or b""
    bom = codecs.BOM_UTF8 if contents.startswith(codecs.BOM_UTF8) else b""
    body = contents.removeprefix(bom)
    missing = _missing_git_includes(body, destination)
    if not migrating and not missing:
        return None
    # Prepend defaults so local settings override them. Preserve the original
    # encoding, comments, line endings and optional byte order mark.
    return _local_file(
        destination,
        "git-includes",
        bom + _git_header(missing) + body,
        prior=prior,
        changes=tuple(f"+ include {path}" for path in missing),
    )


def _read_state(source: Path) -> bytes:
    if source.is_symlink() or not source.is_file():
        raise LinkError(f"Cannot migrate non-regular local state at {source}")
    captured = capture_file_input(source)
    if captured.state.kind != "file" or captured.contents is None:
        raise LinkError(f"Local state changed while reading {source}")
    return captured.contents


def _copy_state(source: Path, destination: Path, label: str) -> PreparedFile:
    return _local_file(destination, label, _read_state(source))


@dataclass(frozen=True)
class LocalState:
    """One snapshot of the local files and directories to seed or migrate."""

    files: tuple[PreparedFile, ...]
    directories: tuple[DirectoryMutation, ...]


def prepare_local_state(
    config: Path,
    context: UserPathContext,
    selected: set[str],
    *,
    migrating: bool,
    templates: Mapping[str, Path],
    output: Callable[[str], None] = lambda _: None,
) -> LocalState:
    """Seed local files once. Only import private data from this home's old links."""

    xdg = context.config_home
    files: list[PreparedFile] = []
    directories: list[DirectoryMutation] = []
    if "git" in selected:
        git_config = _git_config(config, xdg, migrating)
        if git_config is not None:
            files.append(git_config)
    if "nvim" in selected:
        relative = LOCAL_FILES["nvim-lock"]
        lock = xdg / relative
        if migrating or (not lock.is_symlink() and not lock.exists()):
            files.append(_copy_state(config / relative, lock, "nvim-lock"))
        elif lock.is_symlink() or not lock.is_file():
            raise LinkError(f"Neovim needs a regular local plugin lock at {lock}")

    for label in ("git-identity", "fish-variables"):
        relative = Path(LOCAL_FILES[label])
        source = config / relative
        if relative.parts[0] not in selected:
            continue
        if migrating:
            if source.exists() or source.is_symlink():
                files.append(_copy_state(source, xdg / relative, label))
        elif (xdg / relative).is_symlink():
            raise LinkError(f"Expected local state, found symlink at {xdg / relative}")

    if "zed" in selected:
        files.extend(_prepare_editor_templates(
            config, context.state_directory, templates, {xdg / "zed"} if migrating else set(),
            output,
        ))
    if "zed" in selected and migrating:
        for name in ZED_STATE:
            root = config / "zed" / name
            if not root.exists() and not root.is_symlink():
                continue
            if root.is_symlink() or not root.is_dir():
                raise LinkError(f"Cannot migrate non-directory Zed state at {root}")
            # Never follow a link in a private tree, or write through the old one.
            for source in (root, *sorted(root.rglob("*"))):
                destination = xdg / source.relative_to(config)
                if not source.is_symlink() and source.is_dir():
                    directories.append(DirectoryMutation(destination=destination, mode=0o700))
                else:
                    files.append(_copy_state(source, destination, "zed-state"))

    return LocalState(tuple(files), tuple(directories))


def _prepare_editor_templates(
    config: Path,
    state: Path,
    templates: Mapping[str, Path],
    detached: set[Path],
    output: Callable[[str], None],
) -> list[PreparedFile]:
    """Refresh only copies whose contents still match the last installed template."""

    receipt = state / "editor-templates.json"
    if receipt.is_symlink():
        raise LinkError(f"Expected a regular editor template receipt at {receipt}")
    captured = capture_file_input(receipt)
    try:
        previous = json.loads(captured.contents) if captured.contents is not None else {}
    except ValueError as error:
        raise LinkError(f"Invalid editor template receipt at {receipt}") from error
    if not isinstance(previous, dict) or not all(isinstance(v, str) for v in previous.values()):
        raise LinkError(f"Invalid editor template receipt at {receipt}")
    updated = dict(previous)
    files = []
    for name, destination in templates.items():
        source = config / name
        prior = ABSENT
        if destination.parent not in detached:
            if (
                destination.is_symlink()
                and classify(destination, source).state is not DestinationState.CORRECT
            ):
                raise LinkError(f"Cannot migrate an unrelated editor symlink at {destination}")
            prior = capture_file_input(destination).state
            if prior.kind == "file" and prior.content_hash != previous.get(name):
                output(f"-> Preserved local editor settings in {destination}")
                continue
        contents = source.read_bytes()
        digest = hashlib.sha256(contents).hexdigest()
        if prior.kind == "file" and prior.content_hash == digest:
            continue
        files.append(_local_file(destination, "editor-template", contents, prior=prior))
        updated[name] = digest
    if updated != previous:
        files.append(
            _local_file(
                receipt,
                "editor-receipt",
                (json.dumps(updated, sort_keys=True) + "\n").encode(),
                prior=captured.state,
            )
        )
    return files
