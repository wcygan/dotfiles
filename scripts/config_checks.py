"""Validate the editable config files whose formats have a pinned checker."""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

OPENCODE_PREFIXES = ("config/opencode/", ".opencode/")
OPENCODE_V1_KEYS = {
    "permission",
    "tools",
    "maxSteps",
    "subtask",
    "prompt",
    "disable",
    "temperature",
    "top_p",
}


def check_kind(path):
    if path == "config/starship.toml":
        return "starship"
    if path == "config/bunfig.toml" or (
        path.startswith("config/codex/") and path.endswith(".toml")
    ):
        return "toml"
    if path in {"config/git/config", "config/git/config.shared"}:
        return "git"
    if path.startswith(("config/zed/", "config/vscode/")) and path.endswith(".json"):
        return "jsonc"
    for prefix in OPENCODE_PREFIXES:
        if not path.startswith(prefix):
            continue
        if path.endswith(".jsonc"):
            return "jsonc"
        if re.fullmatch(r"presets/[^/]+\.json", path.removeprefix(prefix)):
            return "json"
        if re.fullmatch(r"(?:agents|commands)/[^/]+\.md", path.removeprefix(prefix)):
            return "opencode-md"
    if path.startswith(("config/nvim/", "config/rex/")) and path.endswith(".lua"):
        return "lua"
    if path == "config/nvim/lazy-lock.json" or (
        path.startswith("config/t3/") and path.endswith(".json")
    ):
        return "json"
    return None


def validate_opencode_markdown(path, text):
    header = re.match(r"---\n(.*?)^---$", text, re.DOTALL | re.MULTILINE)
    if not header:
        raise ValueError(f"{path}: expected YAML frontmatter delimited by ---")
    if not text[header.end() :].strip():
        raise ValueError(f"{path}: missing Markdown body")

    # Only unindented keys are policy inputs; nested request fields may use V1 names.
    fields = {}
    for key, value in re.findall(r"^([A-Za-z0-9_-]+):(.*)$", header[1], re.MULTILINE):
        if key in OPENCODE_V1_KEYS:
            raise ValueError(f"{path}: deprecated OpenCode V1 key: {key}")
        fields[key] = value.partition(" #")[0].strip().strip("\"'").strip()
    if not fields.get("description"):
        raise ValueError(f"{path}: expected a non-empty description")
    if path.parent.name == "agents" and fields.get("mode") not in {"primary", "subagent", "all"}:
        raise ValueError(f"{path}: agent mode must be primary, subagent or all")


def validate(path):
    import tomllib

    kind = check_kind(str(path))
    if str(path).startswith(OPENCODE_PREFIXES) and kind in {"json", "jsonc", "opencode-md"}:
        text = path.read_text()
        if "/Users/" in text or "/home/" in text:
            raise ValueError(f"{path}: host-specific home directory path")
        if kind == "opencode-md":
            validate_opencode_markdown(path, text)
            return
    if kind == "starship":
        command = ["bash", ".agents/skills/starship-config/scripts/test-config.sh", str(path)]
    elif kind == "toml":
        with path.open("rb") as stream:
            tomllib.load(stream)
        return
    elif kind == "json":
        json.loads(path.read_text())
        return
    elif kind == "jsonc":
        import rapidjson

        with path.open() as stream:
            rapidjson.load(
                stream,
                allow_nan=False,
                number_mode=rapidjson.NM_NATIVE,
                parse_mode=rapidjson.PM_COMMENTS | rapidjson.PM_TRAILING_COMMAS,
            )
        return
    elif kind == "lua":
        # Compile the file without launching a plugin manager or contacting a server.
        command = ["nvim", "--clean", "--headless", "-l", "-", str(path)]
        subprocess.run(command, input="assert(loadfile(arg[1]))", text=True, check=True)
        return
    elif kind == "git":
        command = ["git", "config", "--no-includes", "--file", str(path), "--list"]
    else:
        raise ValueError(f"No checker for {path}")
    subprocess.run(command, check=True, stdout=subprocess.DEVNULL)


def selected_paths(reasons):
    if all(check_kind(path) and Path(path).is_file() for path in reasons):
        return reasons
    return []


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*")
    parser.add_argument("--selection", type=Path)
    args = parser.parse_args()
    if args.selection:
        args.paths = selected_paths(json.loads(args.selection.read_text()))
    paths = args.paths or [
        os.fsdecode(p)
        for p in subprocess.check_output(
            ["git", "ls-files", "-z", "--", "config", ".opencode"]
        ).split(b"\0")
        if p and check_kind(os.fsdecode(p))
    ]
    for path in paths:
        validate(Path(path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
