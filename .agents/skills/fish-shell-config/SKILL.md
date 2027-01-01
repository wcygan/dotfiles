---
name: fish-shell-config
description: Change Fish startup, functions, aliases, abbreviations, completions and keybindings in this checkout.
---

# What should happen in a fresh Fish session?

Start in [config/fish](../../../config/fish/). Compare the active config
directory and the source before editing. A running shell may retain an
old definition. Use `type -a NAME` or `abbr --show` to identify the owner.

- For a shortcut that expands while typing, use an abbreviation. For a
  callable command prefix, follow the helpers in
  [40-aliases.fish](../../../config/fish/conf.d/40-aliases.fish).
  A shortcut invoked as `git NAME` belongs in Git's alias section.
- For argument handling or branching, use an autoloaded
  `functions/NAME.fish`. Preserve argument boundaries and exit status.
  Put completions under `completions/`. Add new files to the appropriate
  role in [the link inventory](../../../src/dotfiles_setup/links.py).
  Universal variables and application-generated files stay in the local directory.
- For startup, follow the numbered files in `conf.d/` and check
  [config.fish](../../../config/fish/config.fish). Guard optional programs
  and keep interactive output out of noninteractive shells. Check both
  the bindings file and `fish_user_key_bindings` for keyboard changes.
  The [Starship guide](../starship-config/SKILL.md) owns prompt formatting.

Keep universal variables and generated state local. Consult the
[Fish reference](REFERENCE.md) for syntax and examples. Express persistent
configuration in the checkout instead of changing the current user's state.

Run `fish --no-execute PATH` for each changed file. Exercise the command
in a fresh shell, including a missing dependency or an argument containing
spaces where relevant. Check startup twice for duplicate PATH entries or
handlers. Use `make test-shell` and `make test-syntax` for shell changes.
