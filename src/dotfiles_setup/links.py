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


@dataclass(frozen=True)
class _PreparedFile:
    """A local-file mutation and its success message."""

    mutation: FileMutation
    success_message: str


def vscode_config_home(home: Path, config_home: Path, system: str) -> Path:
    """Return VS Code's user settings directory for the current platform."""

    context = UserPathContext(
        home=home,
        config_home=config_home,
        state_home=home / ".local" / "state",
        cache_home=home / ".cache",
        codex_home=home / ".codex",
        t3_home=home / ".t3",
        platform=system,
    )
    return context.vscode_config_home


def managed_links(
    repo_root: Path,
    *,
    home: Path,
    config_home: Path,
    codex_home: Path,
    system: str,
) -> tuple[Link, ...]:
    """Build the complete, platform-aware set of managed symlinks."""

    config = repo_root.resolve() / "config"
    vscode_home = vscode_config_home(home, config_home, system)
    agents_source = config / "agents" / "AGENTS.md"
    shared_agents = home / ".agents" / "AGENTS.md"
    codex_agents = codex_home / "AGENTS.md"
    # Claude Code reads user-level instructions only from ~/.claude/CLAUDE.md.
    claude_instructions = home / ".claude" / "CLAUDE.md"
    # Antigravity reads user-level instructions from ~/.gemini/AGENTS.md.
    gemini_instructions = home / ".gemini" / "AGENTS.md"
    # Pi reads user-level instructions only from its agent directory.
    pi_instructions = home / ".pi" / "agent" / "AGENTS.md"
    # OpenCode V2 reads global instructions from ~/.config/opencode/AGENTS.md.
    # Link individual portable entries inside ~/.config/opencode so machine-local
    # state such as service.json and cli.json stays untouched, and leave skills
    # unlinked so ~/.agents/skills remains the single global skill catalog.
    opencode_config = config_home / "opencode"
    opencode_instructions = opencode_config / "AGENTS.md"
    agents_links = [Link(agents_source, shared_agents)]
    if codex_agents != shared_agents:
        agents_links.append(Link(agents_source, codex_agents))
    agents_links.append(Link(agents_source, claude_instructions))
    agents_links.append(Link(agents_source, gemini_instructions))
    agents_links.append(Link(agents_source, pi_instructions))
    agents_links.append(Link(agents_source, opencode_instructions))
    return (
        Link(config / "git", config_home / "git"),
        Link(config / "tmux" / "tmux.conf", home / ".tmux.conf"),
        Link(config / "shell-nix.sh", config_home / "shell-nix.sh"),
        Link(config / "fish", config_home / "fish"),
        Link(config / "starship.toml", config_home / "starship.toml"),
        Link(config / "direnv" / "direnv.toml", config_home / "direnv" / "direnv.toml"),
        Link(config / "zed", config_home / "zed"),
        Link(config / "bunfig.toml", home / ".bunfig.toml"),
        Link(config / "bunfig.toml", config_home / ".bunfig.toml"),
        Link(config / "ghostty", config_home / "ghostty"),
        Link(config / "rex", config_home / "rex"),
        Link(config / "opencode" / "opencode.jsonc", opencode_config / "opencode.jsonc"),
        Link(config / "opencode" / "agents", opencode_config / "agents"),
        Link(config / "opencode" / "commands", opencode_config / "commands"),
        *agents_links,
        Link(config / "zellij", config_home / "zellij"),
        Link(config / "nvim", config_home / "nvim"),
        Link(config / "vscode" / "settings.json", vscode_home / "settings.json"),
        Link(config / "vscode" / "keybindings.json", vscode_home / "keybindings.json"),
    )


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


def _prepare_npm(home: Path, *, output: Output) -> _PreparedFile | None:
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
    return _PreparedFile(mutation, f"-> {label} npm settings in {npmrc}")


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
) -> _PreparedFile | None:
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
    return _PreparedFile(mutation, f"-> {action} Switchblade Ghostty aliases in {overrides_path}")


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


def _deep_merge_mapping(target: dict[str, object], updates: Mapping[str, object]) -> bool:
    """Merge updates into target recursively, preserving unmanaged nested keys."""

    changed = False
    for key, value in updates.items():
        if isinstance(value, Mapping):
            existing = target.get(key)
            if isinstance(existing, dict):
                if _deep_merge_mapping(existing, value):
                    changed = True
            else:
                target[key] = _clone_json(value)
                changed = True
        elif key not in target or not _json_values_equal(target[key], value):
            target[key] = _clone_json(value)
            changed = True
    return changed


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
) -> _PreparedFile | None:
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
    if not _deep_merge_mapping(target, effective_settings):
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
    return _PreparedFile(mutation, f"-> {action} {label} in {config_path}")


def _prepare_antigravity_skills(
    context: UserPathContext, *, output: Output
) -> _PreparedFile | None:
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
    if any(
        isinstance(entry, dict) and entry.get("path") in equivalent_paths
        for entry in entries
    ):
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
    return _PreparedFile(mutation, f"-> {action} Antigravity shared skills in {config_path}")


def _prepare_codex_template(repo_root: Path, codex_home: Path) -> _PreparedFile | str:
    source = repo_root.resolve() / "config" / "codex" / "config.toml"
    destination = codex_home / "config.toml"
    captured = capture_file_input(destination)
    classification = classify(destination, source)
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
        message = f"-> Copied Codex config template to local file: {destination}"
    return _PreparedFile(
        FileMutation(
            destination=destination,
            visible_destination=destination,
            source="codex-template",
            contents=contents,
            mode=source.stat().st_mode & 0o777,
            precondition=captured.state,
        ),
        message,
    )


def _show_dry_run(
    inventory: tuple[Link, ...],
    repo_root: Path,
    context: UserPathContext,
    *,
    output: Output,
) -> None:
    missing = [link.source for link in inventory if not link.source.exists()]
    if missing:
        rendered = ", ".join(str(path) for path in missing)
        raise LinkError(f"managed source is missing ({rendered}); no destinations were changed")
    for link in inventory:
        # Mirror the apply path, which leaves correct links untouched.
        state = classify(link.destination, link.source).state
        if state is DestinationState.CORRECT:
            output(f"[DRY] Already linked: {link.destination} -> {link.source}")
            continue
        output(f"[DRY] Would link: {link.destination} -> {link.source}")
        if state in (DestinationState.STALE, DestinationState.BROKEN):
            output("      (would replace existing symlink)")
        elif state is not DestinationState.ABSENT:
            output(f"      (would backup existing {link.destination})")
    home = context.home
    codex_home = context.codex_home
    json_configs = json_config_paths(context)
    npmrc = home / ".npmrc"
    output(f"[DRY] Would ensure npm global prefix in {npmrc}: ${{HOME}}/.local")
    output("[DRY] Would ensure npm minimum release age: 1 day")
    output(f"[DRY] Would ensure npm global directories exist under: {home / '.local'}")
    antigravity_config, _ = json_configs["antigravity-config"]
    output(f"[DRY] Would ensure Antigravity Turbo mode in {antigravity_config}")
    antigravity_skills, _ = json_configs["antigravity-skills"]
    output(f"[DRY] Would ensure Antigravity shared skills in {antigravity_skills}")
    claude_settings, _ = json_configs["claude-settings"]
    output(
        "[DRY] Would ensure Claude Code transcript retention and skill listing space "
        f"in {claude_settings}"
    )
    t3_settings, _ = json_configs["t3-settings"]
    output(f"[DRY] Would ensure T3 Code settings in {t3_settings}")
    t3_client_settings, _ = json_configs["t3-client-settings"]
    output(f"[DRY] Would ensure T3 Code client settings in {t3_client_settings}")
    if context.platform.lower() == "darwin":
        overrides_path = switchblade_overrides_path(context)
        output(f"[DRY] Would ensure Switchblade Ghostty aliases (g, gh) in {overrides_path}")
    destination = codex_home / "config.toml"
    source = repo_root.resolve() / "config" / "codex" / "config.toml"
    if destination.is_symlink():
        output(f"[DRY] Would migrate Codex config symlink to local file: {destination}")
    elif destination.exists():
        output(f"[DRY] Would preserve existing local Codex config: {destination}")
    else:
        output(f"[DRY] Would copy Codex config template: {source} -> {destination}")


def _report_results(
    inventory: tuple[Link, ...],
    results: tuple[MutationResult, ...],
    prepared_files: tuple[_PreparedFile, ...],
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
    dry_run: bool = False,
    output: Output = print,
    now: Timestamp = lambda: int(time.time()),
    journal: OperationJournal | None = None,
) -> None:
    """Install managed links and preserve mutable, local configuration state."""

    values = os.environ if environ is None else environ
    context = UserPathContext.from_environment(values, system=system)
    home = context.home
    codex_home = context.codex_home
    inventory = managed_links(
        repo_root,
        home=home,
        config_home=context.config_home,
        codex_home=codex_home,
        system=context.platform,
    )
    if dry_run:
        _show_dry_run(inventory, repo_root, context, output=output)
        return

    missing = [link.source for link in inventory if not link.source.exists()]
    if missing:
        rendered = ", ".join(str(path) for path in missing)
        raise LinkError(f"managed source is missing ({rendered}); no destinations were changed")
    try:
        prepared_npm = _prepare_npm(home, output=output)
        prepared_antigravity = _prepare_json_config(
            context,
            "antigravity-config",
            "Antigravity Turbo mode",
            ANTIGRAVITY_TURBO_USER_SETTINGS,
            section="userSettings",
            output=output,
        )
        prepared_antigravity_skills = _prepare_antigravity_skills(context, output=output)
        prepared_claude = _prepare_json_config(
            context,
            "claude-settings",
            "Claude Code transcript retention and skill listing space",
            {},
            minimums=CLAUDE_MINIMUM_SETTINGS,
            output=output,
        )
        t3_settings_source = repo_root / "config" / "t3" / "settings.json"
        prepared_t3_settings = _prepare_json_config(
            context,
            "t3-settings",
            "T3 Code settings",
            _json_object(t3_settings_source.read_text(), t3_settings_source),
            output=output,
        )
        t3_client_settings_source = repo_root / "config" / "t3" / "client-settings.json"
        prepared_t3_client_settings = _prepare_json_config(
            context,
            "t3-client-settings",
            "T3 Code client settings",
            _json_object(t3_client_settings_source.read_text(), t3_client_settings_source),
            output=output,
        )
        prepared_switchblade = _prepare_switchblade_overrides(context, output=output)
        prepared_codex = _prepare_codex_template(repo_root, codex_home)
    except (MutationExecutionError, OSError, UnicodeError) as error:
        raise LinkError(f"cannot prepare link setup: {error}") from error
    prepared_files = tuple(
        prepared
        for prepared in (
            prepared_npm,
            prepared_antigravity,
            prepared_antigravity_skills,
            prepared_claude,
            prepared_t3_settings,
            prepared_t3_client_settings,
            prepared_switchblade,
            prepared_codex,
        )
        if isinstance(prepared, _PreparedFile)
    )
    preserved_codex_message = prepared_codex if isinstance(prepared_codex, str) else None
    mutations: tuple[Mutation, ...] = (
        *(SymlinkMutation(destination=link.destination, source=link.source) for link in inventory),
        *(prepared.mutation for prepared in prepared_files),
        DirectoryMutation(destination=home / ".local" / "bin"),
        DirectoryMutation(destination=home / ".local" / "lib"),
    )

    owns_journal = journal is None
    if owns_journal:
        journal = OperationJournal("link", repo_root, environ=values)
        journal.transition("applying")
    try:
        results = execute_mutations(
            mutations,
            journal=journal,
            timestamp=now(),
            authority_roots=(home, context.config_home, codex_home, context.t3_home),
        )
    except MutationExecutionError as error:
        if journal is not None and journal.state not in {"failed", "recovery-needed"}:
            journal.transition("failed")
        status = "prior destination restored" if error.restored else "recovery manifest preserved"
        raise LinkError(f"cannot atomically update link setup: {error}; {status}") from error

    _report_results(
        inventory,
        results,
        prepared_files,
        preserved_codex_message,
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
