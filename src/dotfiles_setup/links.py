"""Link repository-managed configuration into a user's home directory."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from dotfiles_setup.destinations import DestinationState, classify
from dotfiles_setup.errors import LinkError
from dotfiles_setup.generations import ROLES
from dotfiles_setup.local_state import (
    LOCAL_DIRECTORIES,
    LocalState,
    PreparedFile,
    prepare_local_state,
)
from dotfiles_setup.manifest import OperationJournal
from dotfiles_setup.mutations import (
    DirectoryMutation,
    FileMutation,
    Mutation,
    MutationExecutionError,
    MutationResult,
    SymlinkMutation,
    capture_file_input,
    execute_mutations,
    preview_mutations,
)
from dotfiles_setup.paths import UserPathContext
from dotfiles_setup.scoped_file_input import (
    FileInputOutsideScopeError,
    capture_scoped_file_input,
)

Output = Callable[[str], None]
Timestamp = Callable[[], int]


@dataclass(frozen=True)
class Link:
    """A repository source and the location where it is managed."""

    source: Path
    destination: Path


def editor_templates(context: UserPathContext) -> dict[str, Path]:
    """Writable JSON and JSONC documents edited by the applications themselves."""

    return {
        "zed/settings.json": context.config_home / "zed/settings.json",
        "zed/keymap.json": context.config_home / "zed/keymap.json",
        "vscode/settings.json": context.vscode_config_home / "settings.json",
        "vscode/keybindings.json": context.vscode_config_home / "keybindings.json",
    }


def legacy_editor_links(repo_root: Path, context: UserPathContext) -> tuple[Link, ...]:
    """The old VS Code file links can also appear in interrupted journals."""

    return tuple(
        Link(repo_root.resolve() / "config" / relative, destination)
        for relative, destination in editor_templates(context).items()
        if relative.startswith("vscode/")
    )


# Name only portable files. Fish also writes completions, functions and
# universal variables here. Never discover and publish those by globbing.
FISH_CORE = (
    "config.fish",
    "conf.d/00-ulimit.fish",
    "conf.d/10-nix.fish",
    "conf.d/20-direnv.fish",
    "conf.d/30-starship.fish",
    "conf.d/40-aliases.fish",
    "conf.d/50-keybindings.fish",
    "conf.d/fish_frozen_key_bindings.fish",
    "conf.d/fish_frozen_theme.fish",
    "functions/fish_user_key_bindings.fish",
    "functions/fix-paths.fish",
    "functions/nix-install.fish",
    "functions/nix-try.fish",
    "functions/which-version.fish",
)
FISH_INFRASTRUCTURE = (
    "conf.d/60-infrastructure.fish",
)
FISH_WORKSTATION = (
    "completions/blood.fish",
    "completions/orbctl.fish",
    "conf.d/05-homebrew.fish",
    "conf.d/elan.fish",
    "conf.d/java.fish",
    "functions/qmd.fish",
)


def legacy_directory_links(repo_root: Path, config_home: Path) -> tuple[Link, ...]:
    """Recognize earlier installs for migration, uninstall and interrupted journals."""

    return tuple(
        Link(repo_root.resolve() / "config" / name, config_home / name)
        for name in LOCAL_DIRECTORIES
    )


def managed_links(
    repo_root: Path,
    *,
    home: Path,
    config_home: Path,
    codex_home: Path,
    system: str,
    role: str = "workstation",
    agent_permissions: bool = False,
) -> tuple[Link, ...]:
    """Return the links owned by this role. A smaller role never prunes others."""

    if role not in ROLES:
        raise LinkError(f"unknown configuration role: {role}")
    config = repo_root.resolve() / "config"

    def portable(relative: str) -> Link:
        return Link(config / relative, config_home / relative)

    def fish(names: tuple[str, ...]) -> tuple[Link, ...]:
        return tuple(portable(f"fish/{name}") for name in names)

    links = [
        portable("starship.toml"),
        Link(config / "tmux" / "tmux.conf", home / ".tmux.conf"),
        portable("shell-nix.sh"),
        portable("direnv/direnv.toml"),
        portable("git/config.shared"),
        portable("git/ignore"),
        portable("nvim/init.lua"),
        portable("nvim/lua"),
        *fish(FISH_CORE),
    ]
    if role in {"server", "workstation"}:
        links.extend((portable("zellij"), *fish(FISH_INFRASTRUCTURE)))
        agents_source = config / "agents" / "AGENTS.md"
        # Some clients share the same directory. Link a shared destination once.
        instructions = dict.fromkeys(
            (
                home / ".agents" / "AGENTS.md",
                codex_home / "AGENTS.md",
                home / ".claude" / "CLAUDE.md",
                home / ".gemini" / "AGENTS.md",
                home / ".pi" / "agent" / "AGENTS.md",
                config_home / "opencode" / "AGENTS.md",
            )
        )
        links.extend(Link(agents_source, path) for path in instructions)
        # Leave OpenCode service state and the global skill catalog alone.
        links.extend(
            portable(f"opencode/{name}") for name in ("opencode.jsonc", "agents", "commands")
        )
    if role == "workstation":
        links.extend(
            (
                *fish(FISH_WORKSTATION),
                portable("zed/extensions/blood"),
                Link(config / "bunfig.toml", home / ".bunfig.toml"),
                Link(config / "bunfig.toml", config_home / ".bunfig.toml"),
                portable("ghostty"),
                portable("rex"),
            )
        )
    if agent_permissions:
        links.append(
            Link(
                config / "fish" / "agent-permissions.fish",
                config_home / "fish" / "conf.d" / "45-agent-permissions.fish",
            )
        )
    return tuple(links)


def _normalised_npmrc(contents: str) -> str:
    prefix = "prefix=${HOME}/.local"
    minimum_age = "min-release-age=1"
    lines: list[str] = []
    wrote_prefix = False
    wrote_minimum_age = False
    for line in contents.splitlines():
        key = line.lstrip().split("=", 1)[0].rstrip()
        if "=" in line and key == "prefix":
            if not wrote_prefix:
                lines.append(prefix)
                wrote_prefix = True
        elif "=" in line and key == "min-release-age":
            if not wrote_minimum_age:
                lines.append(minimum_age)
                wrote_minimum_age = True
        else:
            lines.append(line)
    if not wrote_prefix:
        lines.append(prefix)
    if not wrote_minimum_age:
        lines.append(minimum_age)
    return "\n".join(lines) + "\n"


class NpmrcState(StrEnum):
    """The lifecycle state of the local npmrc file."""

    ABSENT = "absent"
    CURRENT = "current"
    STALE = "stale"
    SYMLINK = "symlink"


class NpmrcAction(StrEnum):
    """What link setup must do for one npmrc state."""

    CREATE = "create"
    NOOP = "no-op"
    REWRITE = "rewrite"
    FOLLOW = "follow"


NPMRC_ACTIONS: Mapping[NpmrcState, NpmrcAction] = {
    NpmrcState.ABSENT: NpmrcAction.CREATE,
    NpmrcState.CURRENT: NpmrcAction.NOOP,
    NpmrcState.STALE: NpmrcAction.REWRITE,
    NpmrcState.SYMLINK: NpmrcAction.FOLLOW,
}


def npmrc_state(kind: str, original: str, updated: str) -> NpmrcState:
    """Return the one npmrc state for a captured file input.

    Matching content is CURRENT even through a symlink: the referent already
    holds the normalized settings, so a rewrite would create needless backups.
    A symlink is only SYMLINK when its referent still needs the update.
    """

    if kind == "absent":
        return NpmrcState.ABSENT
    if updated == original:
        return NpmrcState.CURRENT
    if kind == "symlink":
        return NpmrcState.SYMLINK
    return NpmrcState.STALE


def _prepare_npm(home: Path, *, output: Output) -> PreparedFile | None:
    npmrc = home / ".npmrc"
    try:
        selected = capture_scoped_file_input(npmrc, scope_root=home)
    except FileInputOutsideScopeError as error:
        raise LinkError(
            "npm config symlink resolves outside HOME: "
            f"{error.visible_path} -> {error.effective_path}; "
            "preserved without changes"
        ) from error
    effective_npmrc = selected.effective_path
    captured = selected.captured
    original = captured.contents.decode() if captured.contents is not None else ""
    updated = _normalised_npmrc(original)
    visible_kind = "symlink" if npmrc.is_symlink() else captured.state.kind
    state = npmrc_state(visible_kind, original, updated)
    action = NPMRC_ACTIONS[state]
    if action is NpmrcAction.NOOP:
        output(f"-> npm settings already configured in {npmrc}")
        return None
    mutation = FileMutation(
        destination=effective_npmrc,
        visible_destination=npmrc,
        source="npmrc",
        contents=updated.encode(),
        mode=captured.state.mode,
        precondition=captured.state,
    )
    label = "Configured" if action is NpmrcAction.CREATE else "Updated"
    changes = []
    for expected in ("prefix=${HOME}/.local", "min-release-age=1"):
        key = expected.split("=", 1)[0]
        matches = [
            line
            for line in original.splitlines()
            if "=" in line and line.split("=", 1)[0].strip() == key
        ]
        if matches != [expected]:
            changes.append(f"{'~' if matches else '+'} {key}")
    return PreparedFile(
        mutation, f"-> {label} npm settings in {npmrc}", tuple(changes) or ("~ line endings",)
    )


ANTIGRAVITY_TURBO_USER_SETTINGS: Mapping[str, str | bool] = {
    "permissionPreset": "AGENT_PERMISSION_PRESET_TURBO",
    "autoExecutionPolicy": "CASCADE_COMMANDS_AUTO_EXECUTION_EAGER",
    "enableTerminalSandbox": False,
    "nonWorkspaceFileAccessPolicy": "AGENT_SETTING_POLICY_ALLOW",
}


# Keep transcripts for a year, and leave room for every skill description.
# These are minimums. A larger local value stays.
CLAUDE_MINIMUM_SETTINGS: Mapping[str, float] = {
    "cleanupPeriodDays": 365,
    "skillListingBudgetFraction": 0.08,
}


# Only these settings are managed. The applications own the rest of each file.
def json_config_paths(context: UserPathContext) -> dict[str, tuple[Path, Path]]:
    """Return each managed JSON config destination and its symlink scope root."""

    t3_scope = context.home if context.t3_home.is_relative_to(context.home) else context.t3_home
    return {
        "claude-settings": (context.home / ".claude" / "settings.json", context.home),
        "antigravity-config": (
            context.home / ".gemini" / "config" / "config.json",
            context.home,
        ),
        "antigravity-skills": (
            context.home / ".gemini" / "config" / "skills.json",
            context.home,
        ),
        "t3-settings": (context.t3_home / "userdata" / "settings.json", t3_scope),
        "t3-client-settings": (
            context.t3_home / "userdata" / "client-settings.json",
            t3_scope,
        ),
    }


ANTIGRAVITY_SHARED_SKILLS_PATH = "~/.agents/skills"
SWITCHBLADE_OVERRIDES_HEADER = "# switchblade-overrides v2"
SWITCHBLADE_GHOSTTY_KEY = "app:/Applications/Ghostty.app"
SWITCHBLADE_MANAGED_ALIASES: tuple[tuple[str, str], ...] = (
    ("g", SWITCHBLADE_GHOSTTY_KEY),
    ("gh", SWITCHBLADE_GHOSTTY_KEY),
)


def switchblade_overrides_path(context: UserPathContext) -> Path:
    """Return Switchblade's overrides file under HOME.

    Switchblade reads ~/.config/switchblade/overrides.tsv directly rather than
    following XDG_CONFIG_HOME.
    """

    return context.home / ".config" / "switchblade" / "overrides.tsv"


def _merge_switchblade_overrides(original: str) -> str | None:
    """Ensure managed Switchblade aliases exist while preserving all other rows.

    Returns the updated TSV text when changes are needed, or None when every
    managed alias is already present with the expected target and no conflicts.
    """

    managed = dict(SWITCHBLADE_MANAGED_ALIASES)
    if not original.strip():
        lines = [
            SWITCHBLADE_OVERRIDES_HEADER,
            *(f"A\t{alias}\t{key}" for alias, key in SWITCHBLADE_MANAGED_ALIASES),
        ]
        return "\n".join(lines) + "\n"

    updated_lines: list[str] = []
    seen_managed: set[str] = set()
    changed = False

    for raw_line in original.splitlines():
        line = raw_line.removesuffix("\r")
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            cols = line.split("\t")
            if len(cols) >= 3 and cols[0] == "A":
                alias = cols[1].strip().lower()
                if alias in managed:
                    expected_row = f"A\t{alias}\t{managed[alias]}"
                    if alias in seen_managed:
                        changed = True
                        continue
                    seen_managed.add(alias)
                    if line != expected_row:
                        updated_lines.append(expected_row)
                        changed = True
                    else:
                        updated_lines.append(line)
                    continue
        updated_lines.append(line)

    for alias, key in SWITCHBLADE_MANAGED_ALIASES:
        if alias not in seen_managed:
            updated_lines.append(f"A\t{alias}\t{key}")
            changed = True

    if not changed:
        return None
    return "\n".join(updated_lines) + "\n"


def _prepare_switchblade_overrides(
    context: UserPathContext, *, output: Output
) -> PreparedFile | None:
    if context.platform.lower() != "darwin":
        return None
    overrides_path = switchblade_overrides_path(context)
    try:
        selected = capture_scoped_file_input(overrides_path, scope_root=context.home)
    except FileInputOutsideScopeError as error:
        raise LinkError(
            "Switchblade overrides symlink resolves outside HOME: "
            f"{error.visible_path} -> {error.effective_path}; "
            "preserved without changes"
        ) from error
    captured = selected.captured
    original = captured.contents.decode() if captured.contents is not None else ""
    updated = _merge_switchblade_overrides(original)
    if updated is None:
        output(f"-> Switchblade Ghostty aliases already configured in {overrides_path}")
        return None
    mutation = FileMutation(
        destination=selected.effective_path,
        visible_destination=overrides_path,
        source="switchblade-overrides",
        contents=updated.encode(),
        mode=captured.state.mode if captured.state.mode is not None else 0o600,
        precondition=captured.state,
    )
    action = "Configured" if captured.state.kind == "absent" else "Updated"
    changes = []
    for alias, key in SWITCHBLADE_MANAGED_ALIASES:
        matches = [
            line
            for line in original.splitlines()
            if len(row := line.split("\t")) >= 3
            and row[0] == "A"
            and row[1].strip().lower() == alias
        ]
        if matches != [f"A\t{alias}\t{key}"]:
            changes.append(f"{'~' if matches else '+'} {alias}")
    return PreparedFile(
        mutation,
        f"-> {action} Switchblade Ghostty aliases in {overrides_path}",
        tuple(changes),
        "Switchblade Ghostty aliases",
    )


def _json_object(contents: str, path: Path) -> dict[str, object]:
    try:
        loaded = json.loads(contents)
    except json.JSONDecodeError as error:
        raise LinkError(f"Config is not valid JSON ({path}): {error}") from error
    if not isinstance(loaded, dict):
        raise LinkError(f"Config must be a JSON object ({path})")
    return loaded


def _json_values_equal(left: object, right: object) -> bool:
    """Compare parsed JSON values with strict types (for example, bool != int)."""

    if type(left) is not type(right):
        return False
    if isinstance(left, dict) and isinstance(right, dict):
        if left.keys() != right.keys():
            return False
        return all(_json_values_equal(left[key], right[key]) for key in left)
    if isinstance(left, list) and isinstance(right, list):
        if len(left) != len(right):
            return False
        return all(_json_values_equal(a, b) for a, b in zip(left, right, strict=True))
    return left == right


def _clone_json(value: object) -> object:
    if isinstance(value, Mapping):
        return {key: _clone_json(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_clone_json(item) for item in value]
    return value


def _deep_merge_mapping(
    target: dict[str, object], updates: Mapping[str, object], prefix: str = ""
) -> list[str]:
    """Return only changed managed keys. Never expose local values or unrelated keys."""

    changes = []
    for key, value in updates.items():
        path = f"{prefix}{key}"
        existing = target.get(key)
        if isinstance(value, Mapping) and (key not in target or isinstance(existing, dict)):
            nested = existing if isinstance(existing, dict) else {}
            children = _deep_merge_mapping(nested, value, f"{path}.")
            if key not in target:
                target[key] = nested
                if not children:
                    children.append(f"+ {path}")
            changes.extend(children)
        elif key not in target or not _json_values_equal(existing, value):
            changes.append(f"{'~' if key in target else '+'} {path}")
            target[key] = _clone_json(value)
    return changes


def _at_least(current: object, minimum: float) -> float:
    if isinstance(current, int | float) and not isinstance(current, bool):
        return max(current, minimum)
    return minimum


def _prepare_json_config(
    context: UserPathContext,
    source: str,
    label: str,
    settings: Mapping[str, object],
    *,
    section: str | None = None,
    minimums: Mapping[str, float] = {},
    output: Output,
) -> PreparedFile | None:
    config_path, scope_root = json_config_paths(context)[source]
    try:
        selected = capture_scoped_file_input(config_path, scope_root=scope_root)
    except FileInputOutsideScopeError as error:
        scope_name = "HOME" if scope_root == context.home else "T3CODE_HOME"
        raise LinkError(
            f"{label} config symlink resolves outside {scope_name}: "
            f"{error.visible_path} -> {error.effective_path}; "
            "preserved without changes"
        ) from error
    captured = selected.captured
    original = captured.contents.decode() if captured.contents is not None else ""
    data = _json_object(original, config_path) if original.strip() else {}
    target = data
    if section is not None:
        if data.get(section) is None:
            data[section] = {}
        nested = data[section]
        if not isinstance(nested, dict):
            raise LinkError(f"Config {section} must be a JSON object ({config_path})")
        target = nested

    effective_settings = {
        **settings,
        **{key: _at_least(target.get(key), minimum) for key, minimum in minimums.items()},
    }
    changes = _deep_merge_mapping(target, effective_settings, f"{section}." if section else "")
    if not changes:
        output(f"-> {label} already configured in {config_path}")
        return None
    # Match each application's key order and Unicode formatting so only the
    # managed settings change.
    if source in {"claude-settings", "t3-settings", "t3-client-settings"}:
        updated = json.dumps(data, indent=2, ensure_ascii=False)
    else:
        updated = json.dumps(data, indent=2, sort_keys=True)
    mutation = FileMutation(
        destination=selected.effective_path,
        visible_destination=config_path,
        source=source,
        contents=(updated + "\n").encode(),
        mode=captured.state.mode if captured.state.mode is not None else 0o600,
        precondition=captured.state,
    )
    action = "Configured" if captured.state.kind == "absent" else "Updated"
    return PreparedFile(mutation, f"-> {action} {label} in {config_path}", tuple(changes), label)


def _prepare_antigravity_skills(context: UserPathContext, *, output: Output) -> PreparedFile | None:
    config_path, scope_root = json_config_paths(context)["antigravity-skills"]
    try:
        selected = capture_scoped_file_input(config_path, scope_root=scope_root)
    except FileInputOutsideScopeError as error:
        raise LinkError(
            "Antigravity shared skills config symlink resolves outside HOME: "
            f"{error.visible_path} -> {error.effective_path}; "
            "preserved without changes"
        ) from error
    captured = selected.captured
    original = captured.contents.decode() if captured.contents is not None else ""
    data = _json_object(original, config_path) if original.strip() else {}
    entries = data.get("entries")
    if entries is None:
        entries = []
        data["entries"] = entries
    if not isinstance(entries, list):
        raise LinkError(f"Config entries must be a JSON list ({config_path})")

    equivalent_paths = {
        ANTIGRAVITY_SHARED_SKILLS_PATH,
        f"{ANTIGRAVITY_SHARED_SKILLS_PATH}/",
        str(context.home / ".agents" / "skills"),
    }
    if any(isinstance(entry, dict) and entry.get("path") in equivalent_paths for entry in entries):
        output(f"-> Antigravity shared skills already configured in {config_path}")
        return None

    entries.append({"path": ANTIGRAVITY_SHARED_SKILLS_PATH})
    updated = json.dumps(data, indent=2, sort_keys=True) + "\n"
    mutation = FileMutation(
        destination=selected.effective_path,
        visible_destination=config_path,
        source="antigravity-skills",
        contents=updated.encode(),
        mode=captured.state.mode if captured.state.mode is not None else 0o600,
        precondition=captured.state,
    )
    action = "Configured" if captured.state.kind == "absent" else "Updated"
    return PreparedFile(
        mutation,
        f"-> {action} Antigravity shared skills in {config_path}",
        ("+ entries",),
        "Antigravity shared skills",
    )


def _prepare_codex_template(
    repo_root: Path, codex_home: Path, *, agent_permissions: bool
) -> PreparedFile | str:
    source = repo_root.resolve() / "config" / "codex" / "config.toml"
    destination = codex_home / "config.toml"
    captured = capture_file_input(destination)
    classification = classify(destination, source)
    changes: tuple[str, ...] = ()
    if classification.state is DestinationState.CORRECT:
        contents = captured.contents if captured.contents is not None else source.read_bytes()
        message = f"-> Migrated Codex config symlink to local file: {destination}"
    elif classification.state in {DestinationState.STALE, DestinationState.BROKEN}:
        contents = captured.contents if captured.contents is not None else source.read_bytes()
        message = f"-> Migrated stale Codex config symlink to local file: {destination}"
    elif classification.state is DestinationState.UNMANAGED_FILE:
        return f"-> Preserved existing local Codex config: {destination}"
    else:
        contents = source.read_bytes()
        if agent_permissions:
            contents = (source.parent / "permissions.toml").read_bytes() + contents
            changes = ("+ approval_policy", "+ sandbox_mode")
        message = f"-> Copied Codex config template to local file: {destination}"
    return PreparedFile(
        FileMutation(
            destination=destination,
            visible_destination=destination,
            source="codex-template",
            contents=contents,
            mode=0o600,
            precondition=captured.state,
        ),
        message,
        changes,
    )


@dataclass(frozen=True)
class ConfigurationPlan:
    """The same captured inputs drive preview, installation and strict verification."""

    inventory: tuple[Link, ...]
    migrations: tuple[SymlinkMutation, ...]
    migration_inputs: LocalState
    files: tuple[PreparedFile, ...]
    mutations: tuple[Mutation, ...]
    roots: tuple[Path, ...]
    directories: tuple[Path, ...]
    backups: frozenset[Path]
    changed_links: frozenset[Path]
    preserved_codex: str | None

    def show(self, output: Output, *, compact: bool) -> None:
        def count(number: int, singular: str, plural: str | None = None) -> str:
            unit = singular if number == 1 else plural or f"{singular}s"
            return f"{number} {unit}"

        def display(path: Path) -> str:
            if path.is_relative_to(self.roots[0]):
                return f"~/{path.relative_to(self.roots[0])}"
            return str(path)

        changed = len(self.changed_links)
        settings = sum(len(file.changes) for file in self.files)
        output(f"{len(self.inventory) - changed} links unchanged, {changed} to link")
        output(
            f"{count(settings, 'setting')} to update, {count(len(self.files), 'file')} to write, "
            f"{count(len(self.directories), 'directory', 'directories')} to create, "
            f"{count(len(self.backups), 'backup')}"
        )
        for old in self.migrations:
            if compact:
                output(f"  Migrate {display(old.destination)} (back up directory link)")
            else:
                output(f"[DRY] Would back up directory link and migrate: {old.destination}")
        for link in self.inventory:
            if link.destination not in self.changed_links:
                if not compact:
                    output(f"[DRY] Already linked: {link.destination} -> {link.source}")
                continue
            if compact:
                action = "Back up and link" if link.destination in self.backups else "Link"
                output(f"  {action} {display(link.destination)}")
                continue
            output(f"[DRY] Would link: {link.destination} -> {link.source}")
            if link.destination in self.backups:
                if link.destination.is_symlink():
                    output("      (would back up and replace existing symlink)")
                else:
                    output(f"      (would back up existing {link.destination})")
        for path in self.directories:
            if compact:
                output(f"  Create directory {display(path)}")
            else:
                output(f"[DRY] Would create directory: {path}")
        for prepared in self.files:
            mutation = prepared.mutation
            backup = " (with backup)" if mutation.destination in self.backups else ""
            if not compact:
                output(f"[DRY] Would {prepared.description}{backup}")
                continue
            action = "Update" if mutation.destination in self.backups else "Create"
            label = f"{prepared.label} at " if prepared.label else ""
            output(f"  {action} {label}{display(mutation.visible_destination)}{backup}")
            for change in prepared.changes:
                output(f"    {change}")


def _prepare_application_files(
    repo_root: Path,
    context: UserPathContext,
    role: str,
    agent_permissions: bool,
    output: Output,
) -> tuple[list[PreparedFile], str | None]:
    files: list[PreparedFile] = []
    preserved = None

    def add(prepared: PreparedFile | None) -> None:
        if prepared is not None:
            files.append(prepared)

    if role == "workstation":
        add(_prepare_npm(context.home, output=output))
        for source, name, label in (
            ("t3-settings", "settings.json", "T3 Code settings"),
            ("t3-client-settings", "client-settings.json", "T3 Code client settings"),
        ):
            path = repo_root / "config" / "t3" / name
            settings = _json_object(path.read_text(), path)
            if source == "t3-settings":
                permissions = path.with_name("permissions.json")
                settings.pop("defaultRuntimeMode", None)
                if agent_permissions:
                    settings.update(_json_object(permissions.read_text(), permissions))
            add(_prepare_json_config(context, source, label, settings, output=output))
        add(_prepare_switchblade_overrides(context, output=output))
    if agent_permissions:
        add(
            _prepare_json_config(
                context,
                "antigravity-config",
                "Antigravity Turbo mode",
                ANTIGRAVITY_TURBO_USER_SETTINGS,
                section="userSettings",
                output=output,
            )
        )
    if role in {"server", "workstation"}:
        add(_prepare_antigravity_skills(context, output=output))
        add(
            _prepare_json_config(
                context,
                "claude-settings",
                "Claude Code transcript retention and skill listing space",
                {},
                minimums=CLAUDE_MINIMUM_SETTINGS,
                output=output,
            )
        )
    if role != "minimal" or agent_permissions:
        codex = _prepare_codex_template(
            repo_root, context.codex_home, agent_permissions=agent_permissions
        )
        if isinstance(codex, str):
            preserved = codex
        else:
            add(codex)
    return files, preserved


def plan_configuration(
    repo_root: Path,
    context: UserPathContext,
    *,
    role: str,
    agent_permissions: bool = False,
    output: Output = lambda _: None,
) -> ConfigurationPlan:
    """Compare selected inputs with the live home without creating a journal or a file."""

    inventory = managed_links(
        repo_root,
        home=context.home,
        config_home=context.config_home,
        codex_home=context.codex_home,
        system=context.platform,
        role=role,
        agent_permissions=agent_permissions,
    )
    missing = [link.source for link in inventory if not link.source.exists()]
    if missing:
        rendered = ", ".join(str(path) for path in missing)
        raise LinkError(f"managed source is missing ({rendered}); no destinations were changed")
    roots = (
        context.home, context.config_home, context.codex_home, context.t3_home, context.state_home
    )
    selected: set[str] = set()
    migrations: list[SymlinkMutation] = []
    for old in legacy_directory_links(repo_root, context.config_home):
        if not any(old.destination in link.destination.parents for link in inventory):
            continue
        selected.add(old.destination.name)
        state = classify(old.destination, old.source).state
        if state is DestinationState.CORRECT:
            migrations.append(
                SymlinkMutation(
                    destination=old.destination,
                    source=old.source,
                    present=False,
                )
            )
        elif state not in (DestinationState.ABSENT, DestinationState.UNMANAGED_DIRECTORY):
            raise LinkError(f"Cannot migrate unmanaged configuration path: {old.destination}")

    detached = {old.destination for old in migrations}
    config = (repo_root / "config").resolve()
    try:
        migrating = {path.name for path in detached}
        templates = editor_templates(context)
        local = prepare_local_state(
            config, context, selected - migrating, migrating=False,
            templates=templates, output=output,
        )
        migration_inputs = prepare_local_state(
            config, context, migrating, migrating=True, templates=templates, output=output
        )
        files = [*local.files, *migration_inputs.files]
        directories = [*local.directories, *migration_inputs.directories]
        applications, preserved = _prepare_application_files(
            repo_root, context, role, agent_permissions, output
        )
        files.extend(applications)
        if role == "workstation":
            directories.extend(
                DirectoryMutation(destination=context.home / ".local" / name)
                for name in ("bin", "lib")
            )
        mutations: tuple[Mutation, ...] = (
            *(DirectoryMutation(destination=path, must_create=True) for path in sorted(detached)),
            *(
                SymlinkMutation(destination=link.destination, source=link.source)
                for link in inventory
            ),
            *(prepared.mutation for prepared in files),
            *directories,
        )
        # The children of a legacy link will be absent after detaching it. Looking
        # through it now would mistake checkout files for writable local inputs.
        visible: list[Mutation] = [*migrations]
        pending_directories: set[Path] = set()
        changed: set[Path] = set()
        destinations: set[Path] = set()
        for mutation in mutations:
            path = mutation.destination
            if path in destinations:
                raise LinkError(f"destination is planned more than once: {path}")
            destinations.add(path)
            root = next((d for d in detached if path.is_relative_to(d)), None)
            if root is None:
                if path.is_relative_to(config):
                    raise LinkError(
                        f"refusing to write application state into the checkout: {path}"
                    )
                visible.append(mutation)
                continue
            if isinstance(mutation, SymlinkMutation):
                changed.add(path)
            parent = path if isinstance(mutation, DirectoryMutation) else path.parent
            while parent.is_relative_to(root):
                pending_directories.add(parent)
                parent = parent.parent
        actions = preview_mutations(tuple(visible), authority_roots=roots)
    except (MutationExecutionError, OSError, UnicodeError) as error:
        raise LinkError(f"cannot prepare link setup: {error}") from error
    for action in actions:
        if isinstance(action.mutation, DirectoryMutation):
            pending_directories.add(action.mutation.destination)
        elif isinstance(action.mutation, SymlinkMutation) and action.mutation.present:
            changed.add(action.mutation.destination)
    return ConfigurationPlan(
        inventory=inventory,
        migrations=tuple(migrations),
        migration_inputs=migration_inputs,
        files=tuple(files),
        mutations=mutations,
        roots=roots,
        directories=tuple(sorted(pending_directories)),
        backups=frozenset(a.mutation.destination for a in actions if a.backup is not None),
        changed_links=frozenset(changed),
        preserved_codex=preserved,
    )


def _report_results(
    inventory: tuple[Link, ...],
    results: tuple[MutationResult, ...],
    prepared_files: tuple[PreparedFile, ...],
    preserved_codex_message: str | None,
    *,
    output: Output,
) -> None:
    link_results = {
        result.mutation.destination: result
        for result in results
        if isinstance(result.mutation, SymlinkMutation)
    }
    for link in inventory:
        result = link_results.get(link.destination)
        if result is not None and result.backup is not None:
            output(f"-> Backed up {link.destination} to {result.backup}")
        output(f"-> {link.destination} -> {link.source}")
    for prepared in prepared_files:
        output(prepared.success_message)
    if preserved_codex_message is not None:
        output(preserved_codex_message)


def link_config(
    repo_root: Path,
    *,
    environ: Mapping[str, str] | None = None,
    system: str | None = None,
    role: str = "workstation",
    agent_permissions: bool = False,
    dry_run: bool = False,
    compact: bool = False,
    output: Output = print,
    now: Timestamp = lambda: int(time.time()),
    journal: OperationJournal | None = None,
) -> None:
    """Install managed links and preserve mutable, local configuration state."""

    values = os.environ if environ is None else environ
    context = UserPathContext.from_environment(values, system=system)
    plan = plan_configuration(
        repo_root,
        context,
        role=role,
        agent_permissions=agent_permissions,
        output=(lambda _: None) if dry_run else output,
    )
    if dry_run:
        plan.show(output, compact=compact)
        return

    owns_journal = journal is None
    if owns_journal:
        journal = OperationJournal("link", repo_root, environ=values)
        journal.transition("applying")
    try:
        timestamp = now()
        if plan.migrations:
            removed = execute_mutations(
                plan.migrations, journal=journal, timestamp=timestamp, authority_roots=plan.roots
            )
            for result in removed:
                output(f"-> Backed up {result.mutation.destination} to {result.backup}")
            # An application could have saved data through a link between preview
            # and detachment. Keep the backups recoverable instead of importing
            # stale data, even if the set of files itself changed.
            try:
                fresh = prepare_local_state(
                    (repo_root / "config").resolve(), context,
                    {old.destination.name for old in plan.migrations}, migrating=True,
                    templates=editor_templates(context),
                )
            except (OSError, LinkError, MutationExecutionError) as error:
                raise MutationExecutionError(
                    f"cannot recheck local state during migration: {error}", restored=False
                ) from error
            if fresh != plan.migration_inputs:
                raise MutationExecutionError(
                    "local state changed during migration", restored=False
                )
        results = execute_mutations(
            plan.mutations,
            journal=journal,
            timestamp=timestamp,
            authority_roots=plan.roots,
        )
    except MutationExecutionError as error:
        if journal is not None and journal.state not in {"failed", "recovery-needed"}:
            journal.transition("failed")
        restored = error.restored and journal is not None and journal.state != "recovery-needed"
        status = "prior destination restored" if restored else "recovery manifest preserved"
        raise LinkError(f"cannot atomically update link setup: {error}; {status}") from error

    _report_results(
        plan.inventory,
        results,
        plan.files,
        plan.preserved_codex,
        output=output,
    )
    if owns_journal and journal is not None:
        journal.record_operation("links", "completed")
        journal.transition("completed")


def nightly_files(repo_root: Path, context: UserPathContext) -> tuple[Path, ...]:
    """Inventory the explicitly enabled nightly updater's managed files."""
    if context.platform.lower() == "darwin":
        schedule = (context.home / "Library/LaunchAgents/com.wcygan.dotfiles.nightly.plist",)
    else:
        schedule = (
            context.config_home / "systemd/user/dotfiles-nightly.service",
            context.config_home / "systemd/user/dotfiles-nightly.timer",
        )
    return (*schedule, repo_root.resolve() / "flake.lock")
