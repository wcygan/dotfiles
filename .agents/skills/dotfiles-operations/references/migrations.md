# Migration History

Read this reference before changing compatibility guarantees, restoring retired
behavior, or replacing a setup boundary. Add an entry when a breaking change is
intentional, alongside focused migration tests.

## Documentation builds require Node.js 22.13 or newer

The patched HTML minifier requires Node.js 22.13 or newer. Use Node.js 24
to match CI. Run `make docs-build` from the repository root to reinstall
the locked dependencies and test both compatibility packages before building
the site. This change only affects documentation builds.

## Role-specific configuration and writable application state

This supersedes the Git and Neovim directory layout from 2026-11-09.
In the checkout that owns the active generation, run `./bootstrap.sh plan`.
Resolve pending recovery first. Close apps that save settings and inspect
`git status --short` for local changes before switching revisions.

An authorized `link` or `install` backs up recognized Git, Fish, Neovim and
Zed directory links. Git now has a writable config that includes the linked
`config.shared` and a local `config.local`. Fish universal variables, Git
identity, the Neovim plugin lock and Zed prompts, themes and conversations
are copied to local files. Existing private data stays in the original
checkout. Backups of directory links still point to that checkout. Inspect
them for other local additions. A foreign link or a non-regular private file
stops the migration. Resolve the conflict before retrying.

Zed and VS Code settings and keymaps are writable copies. Setup records
the hashes of copies it installed in the private `editor-templates.json`
receipt. It preserves local edits and refreshes untouched copies on the
next authorized run. Uninstall preserves these files.

The active role now selects the configuration. Switching roles leaves
previous files in place. Server and workstation include command-line agent
preferences. Only workstation includes desktop applications. Elevated agent
settings and Fish bypass shortcuts require `--agent-permissions` on any
role. A normal run leaves prior choices alone.

Verify with `./bootstrap.sh verify` and repeat `./bootstrap.sh plan` with
the same options. A missing managed setting now fails strict verification.
If interrupted, inspect `./bootstrap.sh recover`. Recovery restores the old
links only when no later edits block restoration. Package rollback retains
configuration. The migration, crash sweep and drift tests are in
`tests/test_local_state.py`, `tests/test_crash_sweep.py` and
`tests/test_configuration_plan.py`.

## Low-memory Linux hosts

A first install now prefers `minimal` on Linux and WSL with at most 2 GiB of
RAM or a matching cgroup memory limit. This takes precedence over desktop
detection. Existing verified roles persist. Preview with `./bootstrap.sh plan`
and use `install --role minimal` to switch deliberately. If an interrupted
install has a pending journal, inspect `./bootstrap.sh recover` before changing
roles or inputs. A build interrupted before activation may have no journal.

## Role generations

`install` now builds the selected role into a private profile and preserves
existing user-profile entries. Preview with `./bootstrap.sh plan`. Fish prefers
the current generation. Use `./bootstrap.sh history` and `./bootstrap.sh rollback`
for package rollback. Existing login shells remain unchanged unless requested.
Workstation Rust follows the Nix lock. The legacy rustup command remains for
explicit project overrides. An authorized install can safely reconcile its own
journal. Earlier journals still require inspection and manual authorization.

## 2026-12-03 — Adopt Nixpkgs 26.11 and retire Intel Mac support

The stable package input now follows `nixos-26.11`. The flake supports Apple
Silicon macOS, arm64 Linux, and x86-64 Linux. Intel Mac users can use a
checkout from before this migration with its pinned 26.05 input. The
repository policy test checks the supported systems and macOS workflow.

## 2026-11-29 — A finished install step is kept when a later step fails

This narrows the 2026-11-22 entry below. Every install step that succeeds now
moves its applied journal entries to `settled_entries`, so recovery no longer
reverses them. Before, a fresh-machine install whose rustup step failed (for
example, a network error) ended `recovery-needed`; the next install was refused,
and `./bootstrap.sh recover --apply --yes` removed every link that had applied
correctly. Now that install ends `failed`, keeps the links, and rerunning
`./bootstrap.sh` retries. Ctrl-C during install also records `failed` when
nothing is left to undo, instead of leaving `applying` and blocking the next
install.

Unchanged: within one step, an earlier applied batch is still recoverable when
a later batch fails; links interrupted mid-batch still end `recovery-needed`;
an unexpected workflow error, a killed process, and failures of direct commands
such as `agent-skills` still require recovery. To remove a failed install's
links, use `./bootstrap.sh uninstall`; it keeps the backups install made but does
not move them back. Journals written before this change have
no `settled_entries` and recover as before. Tests:
`tests/test_installer.py::test_later_step_failure_keeps_applied_links_and_allows_retry`,
`test_interrupt_with_nothing_changed_allows_retry`, and
`test_interrupt_during_links_still_requires_recovery`.

## 2026-11-22 — A clean failure after an applied batch ends recovery-needed

An install whose late step fails before staging anything used to end the
journal `failed`, even when an earlier step was still applied. Recovery ignores
a `failed` journal, so those earlier changes could not be rolled back. The
journal now ends `recovery-needed` in that case, as an apply-phase failure
already did. The next install is refused until `./bootstrap.sh recover` runs.
A failure with nothing applied still ends `failed`.

Also new, not breaking: `./bootstrap.sh --run <command>`, a saved dev
environment that Make targets use, `Install took ...` timing, and `duration_ms`
on journal operations. `install` also skips `nix profile upgrade` when the
checkout, `flake.nix`, and `flake.lock` are unchanged since the last successful
add or upgrade; `./bootstrap.sh profile` always upgrades.

## 2026-11-21 — The provider's `just install` becomes the routine skill installer

GitHub CLI is no longer the only writer of `~/.agents/skills` and of
`agent-skills.lock.toml`. `just install` in the `agent-skills` checkout copies
the catalog from that checkout, writes the `github-*` source metadata GitHub
CLI writes, archives retired provider skills, and commits and pushes the lock
here on every run. A full `gh skill install` of the catalog took 106 seconds
and each `./bootstrap.sh` call about 3.6 seconds of `nix develop` start-up; the
provider's installer finishes in about 0.25 seconds.

No code in this repository changed. `./bootstrap.sh agent-skills` remains the
installer for a machine without the provider checkout and for recovery, and
`./bootstrap.sh agent-skills --check` audits either installer's result. The
provider's installer bypasses this repository's mutation lock and journal and
leaves `~/.agents/.skill-lock.json` stale, so `gh skill update` no longer
reflects what is installed.

## 2026-11-10 — Load agent instructions in Claude Code from AGENTS.md

The managed inventory links `config/agents/AGENTS.md` to `~/.claude/CLAUDE.md`
as well, because Claude Code reads user-level instructions only from that path.
The global file stays the single source. An existing physical
`~/.claude/CLAUDE.md` is backed up before replacement, and strict verification
fails on an existing installation until `./bootstrap.sh link` runs.
`CLAUDE_CONFIG_DIR` is not consulted.

The repository's `CLAUDE.md -> AGENTS.md` symlink is removed. Claude Code
2.1.277 and later load `AGENTS.md` and `docs/AGENTS.md` directly, but only
while the project has no `CLAUDE.md`; the symlink had been hiding
`docs/AGENTS.md`. Older Claude Code versions no longer receive the repository
instructions, so upgrade before using this checkout.

## 2026-11-09 — Link Neovim, align Bash/zsh PATH, and keep Git identity local

The managed inventory now links `config/nvim` to `$XDG_CONFIG_HOME/nvim`. The
directory was tracked but never installed, so strict verification fails on an
existing installation until `./bootstrap.sh link` runs. An existing physical
`~/.config/nvim` is backed up first. The first Neovim start then clones
lazy.nvim and the configured plugins.

`config/shell-nix.sh` now orders PATH as Fish does: Nix profiles, then language
and user directories, then Homebrew, then system paths. It previously appended
the Nix profiles last. `_ORIGINAL_PATH_BEFORE_NIX` is no longer exported. The
`nix-update` alias and Fish abbreviation are removed because they updated
`flake.lock` outside `make update`; `nix-install` uses `nix profile add`.

`config/git/config` includes `config.local` by a path relative to itself, and
`git-user` writes that file under `XDG_CONFIG_HOME` instead of a fixed
`~/.config`. The tracked file must hold no `[user]` or `[credential]` section;
a repository-policy test enforces this. On a machine without `~/.gitconfig`,
`git config --global` and `gh auth setup-git` write into the tracked file
through the managed link, so move such values to `config.local` afterward.

Fish no longer ships `conf.d/05-compat.fish` or the `env-compat` function. The
first re-executed any Fish script whose first argument looked like `NAME=value`
under Bash; Fish has accepted `NAME=value command` natively since 3.1.

CI changes: `ci.yml` no longer builds documentation (`deploy-docs.yml` owns
that on documentation changes), and `macos.yml` runs `make test-macos`, which
installs twice. Dependabot also proposes `docs/` npm and uv updates.

## 2026-11-09 — Finish the Deno retirement in the Bash/zsh helper

`config/shell-nix.sh` no longer defines the `deno` wrapper function or exports
`DOTFILES_DENO_COOLDOWN_CONFIG`. Both pointed at the `~/.config/deno` link that
the 2026-10-31 retirement removed from the managed inventory. Shells that
source the helper now run a machine-local `deno` directly. A leftover
`~/.config/deno` symlink remains machine-local and is not deleted
automatically.

## 2026-10-31 — Opt in to quarantined nightly Nix updates

Add explicit `nightly-schedule` and `nightly-run` commands. Default setup and
ordinary consumers still preserve lockfiles. The explicitly enabled nightly
updater may replace `flake.lock` only after snapshot quarantine, temporary
candidate verification, checkout ownership checks, and the 03:00 local time gate.
It shares the mutation lock, journals lockfile and scheduler file replacements,
and leaves guarded recovery state after interruption. File recovery now accepts
only the exact nightly destinations and matching nightly journal commands.

macOS LaunchAgents and Linux systemd user units are generated at opt-in time;
host paths are not committed. The observation delay is seven days after first
local observation, not each package's release date. No automatic Git publication
or default skill installation is introduced. Disable the schedule explicitly
before retiring the checkout.

## 2026-10-31 — Migrate CLI tools from Homebrew in verified groups

The Nix profile now owns the two requested CLI groups. The first group uses
the stable input. Hyperfine, Typst, Graphviz, OCRmyPDF, FFmpeg, and yt-dlp use
the existing newer input where supported; Intel macOS retains stable packages.
The yt-dlp dependency closure includes Deno, without restoring the retired
global Deno configuration.

`scripts/check-cli-migration.py` exercises real behavior using the installed
profile, a PATH without Homebrew, and disposable fixtures. Run `--group first`
and `--group next` before and after removing matching Homebrew formulae.
The first group requires Docker. It starts only a temporary localhost Temporal
server and does not contact a Kubernetes cluster. The second group verifies
local rendering, OCR, media encoding, metadata, and a localhost download; it
does not establish compatibility with every external video site.

On this Mac, Graphviz intentionally moves from Homebrew 16.1.0 to Nix 15.1.1
after rendering checks, as explicitly requested. Retain Homebrew FFmpeg while
FreeRDP and unpaper require it. Disable Homebrew autoremove during migration
so unrelated dependencies and state remain intact.

A Nix profile rollback restores the previous package generation but does not
reinstall removed Homebrew formulae. To restore Homebrew ownership, reinstall
the affected formulae explicitly and verify PATH precedence.

## 2026-10-31 — Use upstream security packages and retire Deno

The main package set now follows `nixos-26.05`, which retains Intel macOS
support and includes patched certificates, Go and Node. A second locked
`nixpkgs-unstable` input supplies uv and Zed on the other three systems. Intel macOS uses stable Zed and retains upstream uv 0.13.4
because unstable no longer supports that platform. Bun is temporarily pinned
to its patched 1.4.4 release on all systems; nixpkgs still supplies older
versions. Live checks showed that Bun 1.4.2 accepted an affected chain even
with the newer trust store.

The remaining Comodo root filter and curl CA settings protect clients using
the profile trust store. The previous emSign root exclusion is no longer
needed because the upstream bundle has removed that root.

The profile provides `zed` alongside nixpkgs' `zeditor` command. On macOS,
the application is available under `~/.nix-profile/Applications/Zed.app`.
Existing Homebrew installations are retained; check `command -v zed` after
installation to confirm command precedence.

Deno is no longer a top-level profile tool or configured by the repository. Its managed-link inventory entry,
Fish wrappers, abbreviations and completions have been removed. Existing
machine-local Deno installations and the old `~/.config/deno` link are not
deleted automatically.

Managed Fish/Bash/zsh configuration and the development shell set default
`SSL_CERT_FILE`, `SSL_CERT_DIR` and `NIX_SSL_CERT_FILE` values for clients
such as Python and wget. Open a new shell after installation. Explicit CA
environment overrides remain supported.

Apply with `make profile`, then run `make verify` and
`python3 scripts/check-emudhra.py` from a new shell. The live check requires
certificate rejection for both incident hosts and successful HTTPS to
example.com. DNS failures and timeouts fail the check. Apple tools, other
applications and previously built binaries need their own verification.
`nix profile rollback` restores the previous packages and certificate policy.

## 2026-10-15 — Reconcile removed files inside pinned skills

`agent-skills --prune` now archives installed provider-owned skill trees containing
files absent from the target pin before reinstalling those skills through GitHub
CLI. This addresses overlay installs retaining deleted demos. Archives remain
outside discovery roots and preserve the entire previous tree. Normal installation
and read-only verification still reject obsolete files; unrelated shared-user
skills remain untouched unless the existing explicit reset mode is requested.

## 2026-10-14 — Reconcile catalog retirements and support explicit reset

The provider reduced its catalog from 116 skills to three. Updating the pin
is insufficient because GitHub CLI does not
remove retired local skills. `agent-skills --check` now rejects stale copies
owned by the pinned provider. Authorized `agent-skills --prune` archives those
copies before completing verification; skills from other sources remain intact.

An explicitly requested `agent-skills --reset --yes` archives every shared user
skill outside the pinned catalog, including foreign and untracked local skills.
Both operations use the existing user mutation lock and journal, validate each
accepted directory tree and move it to a dated XDG-state archive outside skill
discovery. Failed acceptance restores prior directories when safe; interrupted
operations retain recovery state and archive paths. Global built-in/plugin skills
and project-local skills are outside this shared-directory reset.

## 2026-08-29 — Require physical destination parents and no-replace renames

Managed mutations now validate every destination parent through a descriptor
walk. A symlinked ancestor of a managed destination, such as a synced
`~/.config`, fails with an unsafe-parent error. Replace the symlink with a
real directory before you install.

Atomic replacement now uses no-replace renames. Linux needs `renameat2` with
`RENAME_NOREPLACE` filesystem support. macOS needs `renameatx_np`. A
filesystem without support fails with `ENOTSUP`. Move the managed
destinations to a filesystem with no-replace support.

Created directories now install with mode `0755` by default; a caller may
declare a stricter mode. The transactional rewrite had created
`~/.local/bin` and `~/.local/lib` with mode `0700`. Replace those
directories if the restrictive mode matters to you.

## 2026-08-29 — Reject inactive checkout profile elements

Profile setup now upgrades only an active element from the current checkout.
If the matching element is inactive, remove it with `nix profile remove NAME`.
Then run `./bootstrap.sh profile` to add a new active element. This prevents an
inactive profile record from hiding the active installation state.

## 2026-08-29 — Retain verified legacy skill quarantines

Legacy skill cleanup now moves each accepted tree to a hidden quarantine in
the same directory. It does not delete the accepted contents. Inspect the
reported paths after cleanup. Move retained trees to the platform trash only
after the shared catalog passes `./bootstrap.sh agent-skills --check`.

## 2026-08-10 — Move global instructions to shared agent configuration

`config/agents/AGENTS.md` is now the authoritative global instruction source.
The managed inventory links it to both `~/.agents/AGENTS.md` and
`${CODEX_HOME:-~/.codex}/AGENTS.md`, deduplicating the destination when
`CODEX_HOME` is `~/.agents`. `config/codex/AGENTS.md` remains a compatibility
link, while `config/codex/config.toml` retains its machine-local template
behavior. Existing physical destinations continue to use the standard backup
before replacement.

## 2026-08-08 — Retire the dotfiles-owned global skill catalog

The repository stopped linking or validating its former Codex skill catalog,
custom agents, and Claude configuration. Dotfiles-specific operating skills
remain under `.agents/skills/`; reusable source moved to the dedicated
`agent-skills` repository.

## 2026-08-09 — Consume a pinned external agent-skill catalog

The explicit `./bootstrap.sh agent-skills` command consumes
`agent-skills.lock.toml`, uses `gh skill install` for Codex user scope, refuses
conflicting same-name skills, and verifies source plus pin. Installed copies and
GitHub CLI tracking state are machine-local. The command remains outside the
default install, and skills removed upstream require separate review because
GitHub CLI does not prune them.

## 2026-08-09 — Move the shared catalog to the Agent Skills user directory

GitHub CLI's Codex host profile still maps user installs to `~/.codex/skills`,
but Codex now documents `~/.agents/skills` as the shared user discovery root.
The consumer lock moved to schema version 2 with a portable relative directory,
and the installer now supplies that directory with `gh skill install --dir` and
verifies it with `gh skill list --dir`. A guarded, explicit legacy cleanup is
available only after the shared catalog verifies. It quarantines exact matching
legacy copies and does not prune foreign or stale skills.

## 2026-08-09 — Replace setup orchestration with Python

`bootstrap.sh` became the supported setup entry point. It obtains Nix only when
explicitly authorized on Linux/WSL, enters `nix develop`, and runs `uv run
--locked python -m dotfiles_setup`. The default install leaves Bash and zsh
startup files unchanged; shell handoff is explicit.

## 2026-08-09 — Separate advisory and strict verification

`doctor` is advisory and exits successfully after reporting host or
not-yet-installed warnings. `verify` is strict, read-only post-installation
acceptance, and `install` runs it last. Ambient development-shell health checks
use `doctor`.

## 2026-08-09 — Add the transactional setup boundary

Mutating setup commands are serialized by a fail-fast per-user lock and write a
content-free operation manifest under XDG state. Link, npm, Codex-template, and
shell-file changes are journaled and atomic. Interrupted operations block later
mutations until recovery is inspected; applying recovery requires `--apply
--yes`. External profile and agent-skill state is inspected and acknowledged,
not automatically reversed.

## 2026-08-09 — Make repository targets canonical CI acceptance

Linux CI invokes repository Make targets for locked quality, syntax,
four-system evaluation, and the Docker runtime matrix. Documentation builds on
pull requests and deploys only from `main`. Native Apple Silicon runs weekly or
manually; Intel macOS runs manually. Workflows remain bounded, least-privilege,
SHA-pinned, report-retaining, and cleanliness-checking.
