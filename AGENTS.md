# Dotfiles

A fresh machine should reach a verified working environment from this
checkout. A second run should preserve local work, even after an interrupted
install. Nix supplies reproducible tools. Links keep configuration editable
in one place. Home Manager stays out of scope.

Choose the design. Look for manual troubleshooting steps that a better
default or an earlier check could eliminate. Keep onboarding fast, CI
deterministic and rollback straightforward. Fix related causes within scope.

## Change the source of truth

Before editing, read the nearest instructions, run `git status --short`,
and compare the owning source with the relevant live state. Preserve
unrelated work. Change the source and use its supported operation.
Never patch a managed destination directly.

| What changes | Where it belongs |
| --- | --- |
| Packages | `flake.nix` |
| Portable configuration | `config/**` |
| Managed destinations | `src/dotfiles_setup/links.py` |
| Setup behavior | `src/dotfiles_setup/**` behind `bootstrap.sh`, the only root setup shell entry point |
| Global agent instructions | `config/agents/AGENTS.md` and the managed destinations in `links.py` |
| How to work in this checkout | This file and `.agents/skills/**` |
| Reusable skills | `wcygan/agent-skills` owns the source. Dotfiles owns integration and the exact pin in `agent-skills.lock.toml`. |

Keep secrets, credentials, Git identity values, and mutable application
state on the machine. Avoid host-specific paths in the repository.

## Read the applicable local guides before acting

Resolve each named skill to `.agents/skills/<name>/SKILL.md` in this
checkout. Open it directly if your harness doesn't advertise it. Keep
project guidance here so clients share the same source. Claude Code's
`.claude/skills` is a relative link to that directory. Add skills once.

- Use `$dotfiles-operations` for setup, installation, verification, recovery,
  Nix and profile maintenance, managed links, CI, Docker, macOS acceptance,
  and repository-wide changes. Read its relevant references and keep it
  active alongside focused skills.
- Use `$brainstorm-skills` for local skill design.
- For reusable skill source, pins, installation, verification, collisions,
  stale copies, or recovery, you **must** also use `$agent-skills-integration`.
- For Fish, Ghostty, lazygit, Neovim, OpenCode, Rex, Starship, Zed, or Zellij,
  use `$config-change` and its selected skill. Fish functions, aliases, and
  abbreviations belong with `$fish-shell-config`.
- Use `$nix-manager` for Nix mechanics and `$nix-update` for any
  `flake.lock` update. Adding a package alone needs no input update.
  See [README](README.md) for Nix installation and project nix-direnv use.

For ignore rules and Prime Agent troubleshooting, see `$gitignore` and
`$prime-agent` respectively.

## Know what needs approval

Read files and Git history, preview with `--dry-run`, and run these checks
independently.

- Make targets `test-pre`, `test-local`, `test-shell`, `test-syntax`, `test-eval`,
  `test-docker`, `test-linux`, `test-macos`, and `docs-build`.
- `./bootstrap.sh` commands `plan`, `status`, `history`, `doctor`, `verify`, `recover` without `--apply`,
  and `agent-skills --check`.

Get explicit approval before any of the following actions. Approval covers
only the named action. Honor approval already given for that action.
Use structured questions when the harness supports them.

- Committing, pushing, pulling, deploying, publishing, installing Nix, or
  taking irreversible actions.
- Changing any lockfile. Only explicit updates may change `flake.lock`,
  `uv.lock`, `rust-toolchain.toml`, or `agent-skills.lock.toml`.
- Running `./bootstrap.sh` with `install`, `profile`, `link`, `rustup`, `uninstall`,
  `shell-handoff`, `rollback`, `git-user`, `nightly-schedule`, `recover --apply`, or
  `agent-skills` without `--check`. Pruning and full resets need explicit approval.

An approved install may reconcile its own interrupted generation and restore
verified state when the journal and live identities agree. Stop on conflicts.
Manual recovery apply still needs explicit approval.

In the sibling provider, approval for `just install` covers installing the
catalog, updating the pin, and committing and pushing both repositories.
Disclose all pending provider changes first. For a pinned reinstall follow
the [pinned skills runbook](.agents/skills/dotfiles-operations/references/operations.md#pinned-global-agent-skills).
Audit either install with `./bootstrap.sh agent-skills --check`.

## Prove it works

Check the failure a successful first run could hide. Would a second run
change anything? Could recovery overwrite a file edited since the failure?

Run the narrowest check first, then every applicable gate in the
[validation matrix](.agents/skills/dotfiles-operations/references/operations.md#validation-matrix).
Keep setup idempotent across macOS, Ubuntu, Fedora, and Linux/WSL.
Verify platform-sensitive changes on each affected platform. Linux or
Docker results cannot establish macOS compatibility.

Breaking changes require focused tests and a
[migration entry](.agents/skills/dotfiles-operations/references/migrations.md).
Before finishing, check for unexpected lockfile changes and account for
recovery state. List each change, evidence for each guarantee, remaining
risks, and what was committed, pushed, or deployed.
