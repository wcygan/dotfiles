---
sidebar_position: 1
slug: /
---

# Dotfiles

Modern developer configuration with safe installation and Nix package management.

## Installation

Clone the repository and run the supported bootstrap entry point:

```bash
git clone https://github.com/wcygan/dotfiles.git
cd dotfiles
./bootstrap.sh
```

Bootstrap uses Nix Python 3.13 to run setup from this checkout. A full install
waits for verification. Use `./bootstrap.sh plan` to preview package and configuration changes.

| Role | Automatic selection | Tools |
| --- | --- | --- |
| minimal | Linux or WSL with at most 2 GiB of memory, even with a desktop | Fish, Starship, direnv, zoxide, fzf, ripgrep, Git, Neovim, tmux, Python and uv |
| workstation | Apple Silicon macOS, other WSL or Linux desktops | Core and infrastructure tools, Rust, Node, Zed and media tools |
| server | Other headless Linux hosts | Fish, Git, Neovim, tmux, monitoring and infrastructure tools |

First-time Linux detection uses the smaller of total RAM and any finite memory
limit visible at the cgroup mount root. Free memory and swap do not affect the
choice. If neither is available, setup uses the usual desktop and WSL checks.
Conflicting desktop and server signals above the threshold require an explicit choice.

Preview with `./bootstrap.sh plan --role minimal`. Run `./bootstrap.sh install --role minimal`
to override a saved role. The other choices are `server` and `workstation`.
A verified choice persists across SSH sessions, reinstalls and scheduled updates.
Switching leaves the old user profile and other package managers intact.

Minimal uses the stable Nix input and requests one local build job, one build
core and one substitution at a time. These limits reduce concurrent work.
Nix evaluation can still require significant memory on small machines.

Start Fish with `"${XDG_STATE_HOME:-$HOME/.local/state}/dotfiles/current/bin/fish" -l`.
To start Fish from interactive Bash or zsh sessions, opt in during installation.

```bash
./bootstrap.sh install --shell-handoff
```

### Configuration by role

Minimal configures Fish, Starship, direnv, Git, Neovim and tmux. Server adds
infrastructure shortcuts, Zellij, OpenCode and command-line agent preferences.
Workstation also configures desktop apps, npm and Bun. Switching to a smaller
role preserves files outside that role.

Run `./bootstrap.sh plan` in the owning checkout before an upgrade. The
preview shows missing keys with `+` and changed keys with `~`. It omits
setting values. Use `./bootstrap.sh link --dry-run` for the full link list.
Preview shell startup changes with `./bootstrap.sh plan --shell-handoff`.

Every role leaves elevated permissions alone by default.
`./bootstrap.sh plan --agent-permissions` previews Antigravity Turbo, bypass
shortcuts for Fish, unrestricted permissions in a new Codex configuration and
T3 Code full access on workstations. Only pass this flag to `install` or
`link` if you want those changes. The effects persist. Omitting the flag on
a later run leaves the existing choices in place.

### Upgrading directory links

Setup backs up the old Git, Fish, Neovim and Zed directory links and creates
local directories for the selected role. Git now includes shared defaults
from a writable local file. Your Git identity, Fish variables, Neovim plugin
lock and Zed history stay on the machine. Setup refreshes Zed and VS Code
settings and keymaps only while the installed copies remain unedited.
Run `./bootstrap.sh verify` and repeat the preview after the upgrade.

### Installing Nix

On macOS, if Nix is unavailable, `./bootstrap.sh` opens the Determinate macOS
installer package. Complete the package installation, start a fresh shell, and
rerun `./bootstrap.sh`.

On Linux and WSL, installation is explicit:

```bash
./bootstrap.sh --install-nix --yes
```

That confirmation is required before the bootstrapper invokes the official
Determinate installer.

## What You Get

- **🚀 Modern CLI Tools**: ripgrep, fd, bat, eza, fzf, delta, and more
- **🐟 Fish Shell**: Full configuration with functions and abbreviations  
- **⭐ Starship Prompt**: Beautiful, fast, and context-aware
- **📦 Nix Packages**: Reproducible installations across all platforms
- **🔗 Safe Symlinks**: Automatic backups before any changes

## Supported Platforms

I personally test the dotfiles on these Operating Systems:

| Platform | Tested version | How it is tested |
|----------|----------------|------------------|
| macOS (Apple Silicon) | 15 | Weekly and manual CI acceptance |
| Ubuntu | 24.04 | Docker acceptance on every pull request |
| Fedora | 45 | Docker acceptance on every pull request |

Other versions and operating systems may work but are not tested.

## After Installation

Depending on your shell:

### Fish (Recommended)
```bash
exec fish -l
```

### Bash/Zsh
Run the supported shell handoff:

```bash
./bootstrap.sh shell-handoff
```

Then start a new shell. The command adds the managed handoff block and
preserves unrelated startup content.

## Repository Structure

```
dotfiles/
├── config/             # Configuration files
│   ├── agents/         # Authoritative global agent instructions
│   ├── codex/          # Codex template and instruction compatibility link
│   ├── fish/           # Fish shell config
│   ├── starship.toml   # Starship prompt
│   └── shell-nix.sh    # Bash/zsh compatibility
├── src/dotfiles_setup/  # Python setup CLI modules
├── tests/               # Pytest and platform test suites
├── flake.nix           # Nix package definitions
├── bootstrap.sh         # Nix bootstrap and CLI bridge
├── pyproject.toml       # Python project metadata
├── uv.lock              # Locked Python dependencies
└── docs/               # This documentation
```

## Core Principles

- **Idempotent**: Every operation is safe to run multiple times
- **Cross-platform**: Same experience on macOS, Ubuntu, and Fedora
- **Minimal**: Clean configs under `config/`, packages in `flake.nix`
- **Safe**: Pre-flight and destination checks stop unexpected replacements;
  backups enable rollback
- **Reproducible**: Nix ensures identical tool versions everywhere

## Common Tasks

### Update Packages
```bash
make update
```

### Add New Tools
Edit `flake.nix`, then:
```bash
make profile
```

### Setup Commands

`doctor` is an advisory, read-only view of the current host and development
environment. Missing optional or not-yet-installed state is shown as a warning
and does not make the command fail. `verify` checks the active profile's
checkout and executables, Python 3.13, and the selected role's links and
configuration. Missing or changed managed settings fail verification.
An install also checks any requested `--shell-handoff` and
`--agent-permissions` options. Use the same flags on `verify` to check
those options again.

The workstation gets Rust, Cargo, Clippy, rustfmt and rust-analyzer from
locked nixpkgs. Explicit toolchain files, `+toolchain` arguments and
`RUSTUP_TOOLCHAIN` select rustup. The repository's own
`rust-toolchain.toml` remains an explicit project override. Use
`./bootstrap.sh rustup` only to prepare that project toolchain. Servers do
not require Rust.

Pull-request validation consumes pinned GitHub Action commits and Docker image
manifest digests. Scheduled/manual freshness checks use current upstream tags
only in temporary runner files and never update the repository automatically.

```bash
make install                 # Full setup; same as ./bootstrap.sh
make link                    # Link managed config only
make link-dry                # Preview managed link changes
make git-user                # Configure Git identity
make setup-rustup-components # Prepare rust-analyzer
make setup-shell-handoff     # Opt in to Bash/zsh -> Fish handoff
make verify                  # Strict post-installation acceptance
make doctor                  # Advisory read-only diagnostics
make uninstall               # Remove managed links after confirmation
make uninstall-dry           # Preview managed-link removal
```

Setup commands use the dedicated runtime. Only development needs a dev shell.

`./bootstrap.sh --run <command>` runs any command in that environment. The
environment is saved under `${XDG_CACHE_HOME:-~/.cache}/dotfiles/dev-env`; set
`DOTFILES_BOOTSTRAP_DEV_CACHE=0` to skip it, or delete that directory if it
seems stale.

### Run Tests

```bash
make test-pre    # Locked Ruff and pytest checks
make test-local  # Ephemeral-HOME-focused pytest
make test-shell  # Shell-handoff pytest
make test-linux  # Quick Linux evidence from macOS: tests, install, doctor, verify in Ubuntu
make test-docker # Python Ubuntu/Fedora driver
make test        # Alias for make test-pre
```

### Roll Back

Setup takes the per-user lock and inspects any interrupted operation. It
builds a candidate with the locked inputs, checks its tools, switches a private
profile, applies the managed links and verifies the result. A matching role,
checkout, system, input fingerprint and store path let it skip the build.
Portable configuration stays linked to the checkout. Applications keep writable state locally.

```bash
./bootstrap.sh status
./bootstrap.sh history
./bootstrap.sh verify
./bootstrap.sh rollback
```

Each successful build has a store root and receipt under
`${XDG_STATE_HOME:-$HOME/.local/state}/dotfiles/generations`. The `current`
link selects one. Rollback switches packages to the previous verified
generation and checks the result. It preserves Git edits, lockfiles, other
profile entries and local state. Installing again reconciles the checkout.

Retry an interrupted install with `./bootstrap.sh install`. Setup can undo
journaled changes when their identities still match. If a destination or backup
changed, inspect `./bootstrap.sh recover` before proceeding. A failed upgrade
returns failure even when the previous tools were restored.

Link setup records each destination's prior identity and stops when a recheck
detects a change before replacement.

### Python Project Structure

The locked Python project is under `src/dotfiles_setup/`. `cli.py` dispatches
commands to focused modules for Nix profile updates, configuration links and
cleanup, advisory diagnostics, strict verification, Rust setup, shell handoff,
and Git identity. Tests live
under `tests/`; `pyproject.toml` and `uv.lock` define the reproducible Python
environment.


## Troubleshooting

### Command Not Found
After installation, restart your shell or source the appropriate config file.

### Nix Commands Not Working
```bash
# Multi-user installations
source /nix/var/nix/profiles/default/etc/profile.d/nix-daemon.sh
```

### Permission Denied
The installer will request sudo when needed. Ensure you're in the sudoers group on Linux.
