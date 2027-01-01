---
name: config-change
description: "Route dotfiles configuration changes to the right project-local skill. Use for Fish, Ghostty, lazygit, Neovim, OpenCode, Rex, Starship, Zed, Zellij, or cross-platform config edits in this repository."
---

# Which program owns the behavior?

Trace the request from the action the user takes to the file that controls
it. For example, `git brief` belongs in [Git aliases](../../../config/git/config.shared).
A shortcut that expands when typing in Fish belongs in the Fish guide.
For a split pane, identify which application handles the keystroke.

Open the matching sibling guide directly. Follow more than one when the
behavior crosses applications.

- [fish-shell-config](../fish-shell-config/SKILL.md) — `config/fish/`, including `config.fish`, functions, abbreviations, prompts, and environment variables.
- [ghostty-config](../ghostty-config/SKILL.md) — `config/ghostty/`, including themes, fonts, keybindings, and performance settings.
- [lazygit-config](../lazygit-config/SKILL.md) — pager, delta, themes and shortcuts.
- [nvim-config](../nvim-config/SKILL.md) — `config/nvim/`, including `init.lua`, plugins, LSP settings, and keymaps.
- [opencode-best-practices](../opencode-best-practices/SKILL.md) — `config/opencode/` and `.opencode/`, including `opencode.jsonc`, custom agents, slash commands, permissions, and model routing.
- [rex-docs](../rex-docs/SKILL.md) — `config/rex/`, including `init.lua` key bindings, modes, and custom actions.
- [starship-config](../starship-config/SKILL.md) — `config/starship.toml`, including prompt modules, presets, and performance.
- [zed-config](../zed-config/SKILL.md) — `config/zed/`, including `settings.json`, `keymap.json`, themes, and agents.
- [zellij-config](../zellij-config/SKILL.md) — `config/zellij/`, including layouts, themes, keybindings, and KDL format.
- [cross-platform-guardian](../cross-platform-guardian/SKILL.md) — changes that affect more than one platform or risk OS-specific behavior.

Check the active path against the tracked source. Exercise the behavior
in the intended application and report what you could verify. For paths,
startup, dependencies or links that vary by platform, also use the
cross-platform guide. Follow the root instructions for approval and setup.
