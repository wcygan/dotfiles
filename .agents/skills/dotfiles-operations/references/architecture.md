# Architecture Reference

## Mission and Invariants

This repository provides reproducible tools with Nix and editable,
repository-owned configuration through managed links. It intentionally does not
use Home Manager. The key invariants are:

- one root setup entry point: `bootstrap.sh`;
- Nix Python setup independent of the development shell;
- package definitions in `flake.nix` and configurations in `config/**`;
- exact, read-only post-install verification;
- serialized, journaled, recoverable mutations;
- evaluation for Apple Silicon and both Linux targets and economical platform acceptance;
- machine-local credentials and mutable application state.

## Layered Setup Flow

```text
user / Make target
        |
        v
bootstrap.sh
  - establishes the Nix boundary
  - handles explicit Nix-install handoff
  - reserves the cached development shell for --run
  - launches the checkout with the current, legacy or standalone Nix Python
        |
        v
python3 -B -P -S -m dotfiles_setup <command>
        |
        +--> generations.py: role, store root, receipt, switch and restoration

        +--> cli.py: parsing and command routing
        +--> installer.py: mutation lock, journal, workflow boundaries, and terminal states
        +--> nix_profile.py: exact checkout profile add/upgrade/inspection; skips an upgrade when the flake files and store paths match its `nix-profile.json` record
        +--> paths.py: centralized HOME/XDG/CODEX and platform path resolution
        +--> links.py: role-specific inventory and shared configuration plan
        +--> local_state.py: local copies, editor template receipts and directory migration
        +--> cleanup.py: managed uninstall plans
        +--> rustup.py: exact repository Rust pin and rust-analyzer
        +--> agent_skills.py: exact external skill pin and Codex user-scope install
        +--> shell_handoff.py / git_user.py: explicit optional host changes
        +--> doctor.py: advisory environment diagnostics
        +--> verify.py: strict read-only acceptance
        +--> locking.py / manifest.py / mutations.py / recovery.py: mutation safety
```

Setup takes the per-user lock and inspects any interrupted operation. It
builds a candidate with the locked inputs, checks its tools, switches a private
profile, applies the managed links and verifies the result. A matching role,
checkout, system, input fingerprint and store path let it skip the build.
Portable settings stay linked to the checkout. Apps can write local state
without editing the portable settings. The configuration plan compares the
same inputs for preview, installation and strict verification.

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

## Technology Stack

| Layer | Technology | Source of truth |
| --- | --- | --- |
| Package graph | Nix flakes / pinned nixpkgs | `flake.nix`, `flake.lock` |
| Supported systems | Apple Silicon macOS, arm64 Linux, and x86-64 Linux | `flake.nix` |
| Setup runtime | Python 3.13 standard library | `src/dotfiles_setup/**` |
| Python environment | uv locked environment | `pyproject.toml`, `uv.lock` |
| Tests and lint | pytest and Ruff | `tests/**`, `pyproject.toml` |
| Shell bridge | Bash bootstrap; Fish configuration | `bootstrap.sh`, `config/fish/**` |
| Rust tools | Nix workstation tools and project rustup overrides | `rust-toolchain.toml`, `rustup.py` |
| Configuration | repository files plus managed links | `config/**`, `links.py` |
| Linux acceptance | Docker Buildx, Ubuntu, Fedora | `Dockerfile.*`, `tests/docker_matrix.py` |
| Automation | GitHub Actions pinned to commit SHAs | `.github/workflows/**` |
| Documentation | Docusaurus / npm lock | `docs/**`, `docs/package-lock.json` |

The production Python package has no third-party runtime dependencies. pytest
and Ruff are development-only dependencies. Nix supplies the operational
Python interpreter, uv, shell tools, and user-facing CLI package closure.

## Agent Skills Provider/Consumer Boundary

`$agent-skills-integration` owns the detailed operating contract for global
skills. The architecture has three deliberately separate owners:

```text
wcygan/agent-skills       dotfiles                     GitHub CLI / Codex
reusable skill source -> repository + commit lock  -> shared user-scope installed copies
provider validation      command + verification      machine-local tracking state
```

Dotfiles never mirrors the provider catalog. `agent-skills.lock.toml` records a
full immutable commit and a relative shared user directory;
`src/dotfiles_setup/agent_skills.py` delegates discovery and installation to
`gh skill install --dir`, rejects conflicting installed names, and verifies
GitHub CLI metadata plus installed Git blobs against the pinned provider tree.
The runtime destination is derived from the lock's current `HOME` plus its
portable relative directory and then confirmed by `gh skill list --dir`; it is
not inferred from GitHub CLI's stale Codex host mapping. Installation is an
explicit journaled command and remains outside the default install workflow;
its `--check` form is read-only and requires GitHub access.

## Optional Nightly Updates

`nightly.py` owns local observation quarantine, candidate verification, checkout
ownership, deadlines, and guarded application. `nightly_schedule.py` renders
and registers LaunchAgents/systemd user units. `nightly_health.py` supplies
an ephemeral scheduler probe at enable/repair time and read-only acceptance.
The first opt-in is explicit; normal installs remember and reconcile it.
`links.nightly_files` owns the generated destination inventory, and recovery
accepts only those exact file/command combinations.

Scheduler configuration is machine-local. Seven-day observation metadata and
last-run/probe results live in the user's private dotfiles state directory.
No default lockfile update, Git publication, or global skill installation is
introduced. Nightly lockfile application alone has explicit update authority.

## State Ownership

### Repository-owned

- `flake.nix`, `flake.lock`, `rust-toolchain.toml`;
- `agent-skills.lock.toml` and the pinned external catalog contract;
- `bootstrap.sh`, `src/dotfiles_setup/**`, and tests;
- portable configuration under `config/**`;
- project-local operating skills under `.agents/skills/**`;
- Dockerfiles, Make targets, workflows, and documentation.

### User-owned but managed

- role-specific links defined by `links.managed_links(...)`
- local Git includes and a first-run Neovim plugin lock
- workstation editor templates with digests in the private setup state directory
- T3 preferences for workstations, with full access only on explicit request
- workstation npm prefix and release-age settings in `~/.npmrc`;
- opt-in Antigravity Turbo permission preset keys in `~/.gemini/config/config.json`
  (preserving machine-local plugins, sidecars, remote control state, and grants);
- minimum transcript retention and skill listing space in
  `~/.claude/settings.json` (preserving larger values and all other settings);
- the optional Bash/zsh Fish handoff blocks;
- the local Git identity file when explicitly configured;
- the shared, Codex, Antigravity, and Pi `AGENTS.md` links
  (`~/.agents/AGENTS.md`, `${CODEX_HOME:-~/.codex}/AGENTS.md`,
  `~/.gemini/AGENTS.md`, `~/.pi/agent/AGENTS.md`) and the
  `~/.claude/CLAUDE.md` link, all sourced from `config/agents/AGENTS.md`;
- the pinned Codex shared user-scope skill copies installed by the current
  GitHub CLI under `~/.agents/skills`.

Existing physical destinations are backed up before replacement. The managed
destination inventory lives only in `links.py`. `paths.py` owns centralized
HOME, XDG, CODEX, and platform path resolution. These boundaries are part of
the tested contract.

### Machine-local and not repository-managed

- credentials, tokens, SSH keys, and secrets;
- Codex custom agents, project trust entries, sessions, and caches;
- GitHub CLI skill tracking state under `~/.agents/.skill-lock.json`;
- Pi credentials, sessions, models, and global catalogs;
- the mutable Codex `config.toml` after its initial template copy;
- rustup downloads under `RUSTUP_HOME` and Cargo state under `CARGO_HOME`.

## Verification Contract

`doctor` answers "is this environment plausibly usable?" and exits
successfully with advisory warnings. `verify` answers "does this exact checkout
own a complete installation?" and fails if any required postcondition is
missing.

Strict verification checks:

- an active generation or legacy user-profile element whose local origin resolves to this checkout;
- required and representative executables in the matched profile store output;
- Python 3.13 from that store output;
- workstation Rust probes or the exact rustup pin on legacy profiles;
- every link for the installed role resolves to its repository source
- no pending changes to managed settings, templates or required directories
- a regular local Codex configuration when selected
- requested shell handoff and agent permission options

It does not trust the ambient `PATH`, a profile element name, a global Rust
default, or file-content equivalence for managed links.

## Mutation and Recovery Model

Mutating commands acquire a fail-fast per-user lock under
`${XDG_CACHE_HOME:-$HOME/.cache}/dotfiles/`. A durable operation journal lives
under `${XDG_STATE_HOME:-$HOME/.local/state}/dotfiles/`.

Before a filesystem mutation, setup records intent and prior identity, then
checkpoints progress after each entry. Atomic temporary files or links are
renamed into place. Recovery validates the command, normalized destinations,
managed allowlist, backup identity, and current result before undoing anything.
It refuses to overwrite later user changes.

The manifest records paths, state, timestamps, link targets, inode identities,
and one-way content hashes. It must never record Git identity values, Codex
trust contents, credentials, or file contents.
