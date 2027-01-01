# Dotfiles

Modern developer configuration with safe installation and Nix package management.

## Installation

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
| [embedded](#embedded-webos-shell) | Explicit remote operation only | Private Fish, Starship and ripgrep on ARM64 webOS |

First-time Linux detection uses the smaller of total RAM and any finite memory
limit visible at the cgroup mount root. Free memory and swap do not affect the
choice. If neither is available, setup uses the usual desktop and WSL checks.
Conflicting desktop and server signals above the threshold require an explicit choice.

Preview with `./bootstrap.sh plan --role minimal`. Run `./bootstrap.sh install --role minimal`
to override a saved role. The other choices are `server` and `workstation`.
A verified choice persists across SSH sessions, reinstalls and scheduled updates.
Switching leaves the old user profile and other package managers intact.
See [configuration by role](#configuration-by-role) for the files each role manages.

Minimal uses the stable Nix input and requests one job, one core and one
substitution at a time. On Linux the initial setup runtime and minimal builds
(including nightly builds) check memory before starting, after a dry run and
every half second while working. The client warms missing cache paths from
the plan one request at a time so the evaluator can exit before downloads.
The daemon can still fetch dependencies concurrently and may ignore client
settings. These checks cannot enforce a hard memory ceiling.

The guard requires 256 MiB available RAM and 384 MiB available RAM plus free
swap to start. During work it stops its child below 128 MiB RAM or 320 MiB
combined. It allows about two seconds for a graceful stop before sending
SIGKILL and bounds the final wait too. For a finite cgroup v1 or v2 limit at
the mount root it counts inactive file cache as reclaimable and excludes
host swap. If deferred, leave the
current generation in place, check `./bootstrap.sh recover` and retry when
idle. Cached packages can be reused. A busy host remains in its saved role.

Bash shell handoff sets the current generation first on PATH for SSH commands
before the usual noninteractive return in `~/.bashrc`. To repair just this path
on a machine with an existing shell setup, run
`./bootstrap.sh shell-handoff --ssh-path-only`. It backs up a changed Bash rc
and leaves interactive behavior and other startup files alone. Check from a
new connection with `ssh HOST 'command -v fish; command -v rg'`.

Start Fish with `"${XDG_STATE_HOME:-$HOME/.local/state}/dotfiles/current/bin/fish" -l`.
To start Fish from interactive Bash or zsh sessions, opt in during installation.

```bash
./bootstrap.sh install --shell-handoff
```

On macOS, if Nix is missing, `./bootstrap.sh` opens the Determinate macOS
installer package and exits; finish that installer, start a fresh shell, then
rerun the command. On Linux or WSL, explicitly authorize the Determinate Nix
install instead:

```bash
./bootstrap.sh --install-nix --yes
```

Full documentation available at: https://wcygan.github.io/dotfiles/

## Embedded webOS shell

Run these commands on a trusted Mac or Linux controller. Never run the
workstation installer on a TV. The embedded role has its own subcommand so
neither automatic detection nor nightly workstation updates can select it.

```sh
./bootstrap.sh embedded rehearse
```

Nix obtains the locked ARM64 Linux binaries and a native patchelf on the
controller. The builder copies the ELF loader, libraries, terminal definition
and two files from `config/embedded` into a deterministic archive. It uses
cached target outputs when available. A cache miss needs a suitable builder.
No TV connection is made. Docker needs ARM64 execution (native or emulated)
and access to the pinned Alpine image. The rehearsal then runs without a
network, with a read-only root, 256 MiB of memory and no swap. It exercises
a damaged upload, retry, stale selector, broken upgrade, rollback and an
interactive Fish command. Save the printed release ID.

### Live procedure

Only continue with approval and an awake, idle device. Use an existing root
SSH alias with a verified host key. Keep a separate ordinary SSH session open.
The first command reads state without running the installed tools.

```sh
./bootstrap.sh embedded inspect --host tv
```

Require Linux aarch64, hostname LGwebOSTV, a private root-owned destination
at `/media/dotfiles` under a trusted writable `/media`, and the BusyBox utilities checked
by the script. The LG developer directory is world-writable, so it cannot safely
host a root shell. Confirm available memory and storage. Deployment requires at
least 128 MiB available memory, space for the transfer and extraction plus
64 MiB free. Memory and disk are checked again before extraction and before
switching. Smoke tests have a 128 MiB per-process virtual memory limit.
A retry with the same expected and requested release verifies the installed
files without another upload. The TV may still lack executable
mounts, compatible kernel features or the expected utility flags.

Set `release` to the full ID from rehearsal. For an upgrade replace `none`
with the exact active ID reported by inspection. A changed local payload
requires another rehearsal. Review the checkout before use. Checksums detect
corruption and do not authenticate untrusted code.

```sh
./bootstrap.sh embedded deploy --host tv --release "$release" --expect none --apply
./bootstrap.sh embedded inspect --host tv
./bootstrap.sh embedded shell --host tv
```

Check the TV prompt, run `echo hello | rg hello`, exit, and confirm ordinary
SSH and TV playback are unaffected. The shell still has root privileges.
The launcher uses private state and leaves firmware, boot, system shell and
login files alone. No Nix, compiler or Python runs on the TV.

### Recovery

A single rename publishes the active and previous IDs together. The old
session keeps its original tools. The first rollback disables the opt-in
shell. Later rollbacks switch between retained releases.

```sh
./bootstrap.sh embedded rollback --host tv --expect "$release" --apply
./bootstrap.sh embedded inspect --host tv
```

After a disconnect, inspect before retrying. A failed smoke test leaves the
selector unchanged. A crash can leave a complete unselected release or a
`/media/dotfiles/.lock` directory. Check its pid against the running
process and confirm no writer remains before requesting approval to move that
directory aside. Never clear a lock by age. There is no automatic pruning.
An atomic rename does not guarantee persistence across sudden loss of power.

## Configuration by role

| Role | Configuration added |
| --- | --- |
| `minimal` | Fish, Starship, direnv, Git, tmux and Neovim |
| `server` | Everything in minimal, plus infrastructure shortcuts, Zellij, OpenCode, shared agent instructions and command-line agent preferences |
| `workstation` | Everything in server, plus Zed, VS Code, Ghostty, Rex, T3 Code, npm, Bun and macOS Switchblade aliases |

Switching to a smaller role leaves existing files and links in place. Future
runs check and update only the selected role. Git uses Delta when available.
Without it, terminal diffs and interactive staging use plain output.

Use `./bootstrap.sh plan` for pending changes. A `+` marks a missing setting
and a `~` marks a value that will change. The preview lists paths and managed
key names and omits values. It stops on an unsafe destination, invalid input
or pending recovery. `./bootstrap.sh link --dry-run` also lists unchanged links.
Run the preview from the checkout that owns the active generation.

### Agent permissions

Every role leaves elevated agent permissions alone by default. Review the
additional changes with `./bootstrap.sh plan --agent-permissions`. Use the same
flag on `install` or `link` only if you want those changes. It enables
Antigravity Turbo, adds Fish shortcuts that bypass approval prompts and
sets unrestricted permissions in a **new** Codex configuration. On a
workstation it also sets T3 Code's default runtime mode to full access.

Existing local Codex files are preserved. The flag applies to one setup
command. Omitting it later leaves choices already written to disk in place.
Use `./bootstrap.sh verify --agent-permissions` to check the opt-in settings
and shortcuts. Setup never enforces the contents of an existing Codex file.

### Writable configuration and upgrades

Before upgrading an older installation, close applications that write their
settings and run `./bootstrap.sh plan` in the original checkout. After reviewing
the changes, use `./bootstrap.sh link` to migrate configuration alone or
`./bootstrap.sh install` to include packages. Then run `./bootstrap.sh verify`
and repeat the preview. A clean configuration has zero files to write.

- **Git** now reads a local `~/.config/git/config`. Setup prepends missing
  includes for [shared defaults](config/git/config.shared) and the local
  identity in `config.local`. Existing settings and includes keep their order.
  `git config --global` can update the local file without editing this checkout.
  Use `./bootstrap.sh git-user` for your identity after migration.
- **Fish** links the selected startup scripts, functions and completions
  individually. Universal variables and newly saved functions belong to the
  local machine. Fish looks for vendor completions in the active Nix profile.
- **Neovim** links `init.lua` and `lua/`. Setup seeds `lazy-lock.json` only
  when missing. Plugin updates change the local copy.
- **Zed and VS Code** get local settings and keymaps. Setup refreshes a file
  only if it still matches the last copy installed by setup. A pre-existing
  local file or an edit in the application stays local. The file hashes live
  under `${XDG_STATE_HOME:-~/.local/state}/dotfiles/editor-templates.json`.

Setup replaces only recognized old directory links. It backs them up and
copies the old Git identity, Fish variables and Zed prompts, conversations
and themes into the corresponding local directories. Private files in the
old checkout are left intact for recovery. They are never imported into a
fresh home. If an app changes that data while setup detaches a link, setup
stops and records the recovery steps. Check the backup links for any other
files you kept there.
If setup reports a conflict, inspect `./bootstrap.sh recover` before retrying.
Uninstall removes managed links and keeps local files.

## Install Flow

Setup takes the per-user lock and inspects any interrupted operation. It
builds a candidate with the locked inputs, checks its tools, switches a private
profile, applies the managed links and verifies the result. A matching role,
checkout, system, input fingerprint and store path let it skip the build.
Portable files stay linked to this checkout. Applications keep writable state
in local files. Preview optional startup changes with
`./bootstrap.sh plan --shell-handoff`. If you previously enabled nightly
updates, the preview also shows the scheduler refresh and probe.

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

## What You Get

- **🚀 Modern CLI tools**: ripgrep, fd, bat, eza, fzf, delta, and more
- **🐟 Fish shell**: Full configuration with functions and abbreviations
- **⭐ Starship prompt**: Beautiful, fast, and informative
- **📦 Nix packages**: Reproducible across macOS, Ubuntu, and Fedora
- **🔗 Safe symlinks**: Automatic backups before any changes

## Project Structure

```
dotfiles/
├── .agents/             # Project-local operating skills
├── config/             # Configuration files
│   ├── agents/          # Authoritative global agent instructions
│   ├── fish/           # Fish shell config
│   ├── codex/          # Codex config template and compatibility link
│   ├── zed/            # Zed config
│   ├── ghostty/        # Ghostty config
│   ├── starship.toml   # Starship prompt
│   ├── direnv/         # direnv settings (quiet environment diff)
│   └── shell-nix.sh    # Bash/zsh compatibility
├── src/dotfiles_setup/  # Locked Python setup CLI
├── tests/               # Python and platform test suites
├── flake.nix           # Nix package definitions
├── bootstrap.sh         # Nix bootstrap and Python CLI bridge
├── pyproject.toml       # Python project metadata and tool configuration
├── uv.lock              # Locked Python dependencies
└── docs/               # Documentation site
```

## Post-Install Extras

### Peon Ping (Claude Code sound notifications)

[Peon Ping](https://github.com/PeonPing/peon-ping) plays Warcraft-style sound cues when Claude Code needs attention. Not managed by Nix — install separately via Homebrew:

```bash
brew install PeonPing/tap/peon-ping && peon-ping-setup
```

This adds hooks to your local `~/.claude/` config. It is not managed by this
repository.

### Agent Skills

Dotfiles-specific operating skills live in `.agents/skills/`; reusable skills
are authored and published from the dedicated `agent-skills` repository, which
is authoritative. This repository pins that external collection by commit and
installs it as a Codex user-scope catalog without vendoring its source:

```bash
./bootstrap.sh agent-skills
./bootstrap.sh agent-skills --check
```

`agent-skills.lock.toml` records the repository, full commit SHA, agent, and
shared relative directory. Installation uses `gh skill install --all --pin
<commit> --force --dir "$HOME/.agents/skills"`. It then uses `gh skill list
--dir "$HOME/.agents/skills"` to verify source, version, pin, scope, and path
metadata. Existing same-name skills from another source or location stop the
operation. The explicit directory keeps the destination independent of GitHub
CLI host defaults. A pinned reinstall uses the existing lock.

To publish local skill edits, run `just check-full` and the approved
`just install --wait` in the sibling `agent-skills` repository. The installer
commits the catalog, installs it locally, updates the dotfiles pin, and waits
for both pushes. Audit the result here with `./bootstrap.sh agent-skills --check`.
See the [integration skill](.agents/skills/agent-skills-integration/SKILL.md)
for pin advances and for reconciling retired skills on other hosts.

The server and workstation roles also manage these agent preferences.
`config/codex/config.toml` is a portable template copied to
`${CODEX_HOME:-~/.codex}/config.toml` only when missing, and
`config/agents/AGENTS.md` is the authoritative global instruction file linked to
`~/.agents/AGENTS.md`, `${CODEX_HOME:-~/.codex}/AGENTS.md`,
`~/.claude/CLAUDE.md` (the only user-level file Claude Code reads),
`~/.gemini/AGENTS.md` (read globally by Antigravity App, CLI, IDE extensions,
and remote agents), `~/.pi/agent/AGENTS.md` (Pi) and `~/.config/opencode/AGENTS.md`.
Setup registers `~/.agents/skills` with Antigravity. The [agent permissions
option](#agent-permissions) separately manages Turbo settings and preserves
existing plugins, sidecars, the remote control hostname and permission grants.
It also sets two minimums in `~/.claude/settings.json` and keeps everything else
there: `cleanupPeriodDays` is at least 365, because Claude Code otherwise deletes
terminal transcripts after 30 days, and `skillListingBudgetFraction` is at least
0.08, so skill descriptions aren't cut. Codex, Pi, and Antigravity don't delete
transcripts by age unless configured to.
`config/codex/AGENTS.md` remains a repository compatibility link to that source.
Skills, the GitHub CLI skill lock, custom agents, and the rest of `CODEX_HOME`
remain machine-local outputs rather than repository content. Codex may write
machine-specific `[projects]` trust entries into the local config; keep those
out of the tracked template.

On workstations, `./bootstrap.sh install` and `./bootstrap.sh link` recursively merge
portable T3 Code preferences into `${T3CODE_HOME:-~/.t3}/userdata/`:

- [T3 Code settings](config/t3/settings.json) into
  `${T3CODE_HOME:-~/.t3}/userdata/settings.json` (auto-pull, fast worktree checkout,
  idle compaction, review
  guides, model defaults and favorites, disabled MCP servers, and
  worktree/browser/log storage cleanup). `defaultThreadEnvMode` and
  `worktreeSubmodules` stay unset globally so per-repository `t3.json` defaults
  can apply. Existing threads keep their permissions, and machine-local keys
  such as `projectSettingsOverrides`, `mcpServers`, `providerInstances`, and
  unmanaged nested keys are preserved.
- [T3 Code client settings](config/t3/client-settings.json) into
  `${T3CODE_HOME:-~/.t3}/userdata/client-settings.json` (portable desktop UI
  preferences such as full chat width, sidebar, queued follow-ups, browser and
  recording defaults, snapshots, math rendering, and minimal telemetry),
  preserving machine-local keys such as `voiceMicrophones`,
  `onboardingCompletedAt`, and `browserProfiles`.

Pi credentials, sessions, models, and global catalogs remain machine-local
state.

On macOS workstations, `./bootstrap.sh install` and `./bootstrap.sh link` also ensure
Switchblade aliases `g` and `gh` for Ghostty in
`~/.config/switchblade/overrides.tsv` while preserving all other Switchblade
settings and overrides. (Multi-alias rows require Switchblade `0.1.26` or newer;
quit Switchblade before running `link` on an active desktop so the running app
does not overwrite the file from memory.)

### npm Global Tools

The workstation role configures npm's user prefix and a one-day dependency release
cooldown in `~/.npmrc`:

```ini
prefix=${HOME}/.local
min-release-age=1
```

That keeps `npm install -g` writable when npm comes from Nix, lets package
releases settle for 24 hours before install, and exposes global binaries
through `~/.local/bin`, which the shell config already adds to `PATH` behind
Nix-managed tools.

Example:

```bash
npm install -g @playwright/cli@latest
playwright-cli --help
```

### Local Muse Glimmer models in OpenCode V2

The [Muse Glimmer preset](config/opencode/presets/muse-glimmer.json) adds
MLX-VLM on port `19854`, Meta Muse on `18088` and Splash on `18087` without
changing the default model. All three use `127.0.0.1`. Start the servers
you need separately.

After server or workstation setup, run this from the checkout in Bash or Zsh.

```sh
config="${XDG_CONFIG_HOME:-$HOME/.config}/opencode/opencode.json"
if [ -e "$config" ] || [ -L "$config" ]; then
  printf 'Kept %s. Merge the providers you want by hand.\n' "$config"
else
  (umask 077 && cp -n config/opencode/presets/muse-glimmer.json "$config")
fi
```

OpenCode V2 reads the local `opencode.json` alongside the shared `opencode.jsonc`.
If you already have a local file, add only the entries you want to its
`providers` object. Future setup runs preserve your copy. Reload OpenCode V2
and check `/models`. To disable a provider, remove its entry from the local copy.

### Zed

Nix provides `zed` and `zeditor`. On macOS, launch the managed app with
`zed` or `${XDG_STATE_HOME:-$HOME/.local/state}/dotfiles/current/Applications/Zed.app`. An existing Homebrew Zed
installation is retained; `command -v zed` shows which CLI takes precedence.

Blood support is a local extension in `config/zed/extensions/blood`. It adds
highlighting and starts `blood lsp` from the installed Blood toolchain. On each
new machine, run **zed: install dev extension** from the command palette and
choose that directory. Zed needs `rustup` and network access to build it. Run
the command again after changing the extension.

### Nightly Nix updates

Enable a local 03:00 schedule after installing the profile:

```bash
make nightly-enable
make nightly-status
make nightly-disable
```

After that first opt-in, normal `./bootstrap.sh install` remembers the choice
and repairs the scheduler on subsequent installs. Enabling or repairing it runs
a harmless job through launchd/systemd to prove that the scheduler can execute
this checkout and write an acknowledgement. Strict `make verify` checks the
generated configuration, registration, and installation probe without starting
jobs or modifying state. A broken timer fails verification rather than silently
appearing installed.

macOS uses a user LaunchAgent; Linux uses a systemd user timer. The user service
manager must be running. WSL needs systemd enabled. The job does not wake the
computer or run at login. A late wake-up outside 03:00–04:00 local time is
skipped by the updater itself. No commits, pushes, Git pulls, or skill catalog
installations run automatically.

Each GitHub input revision is quarantined for seven complete days after this
machine first observes it. The first week collects candidates without installing
them. This delays newly observed Nix snapshots; it is not a guarantee about
every upstream package's release date and is not protection against zero-days.
It also delays security fixes. Manual `make update` bypasses quarantine when
you explicitly need an urgent update.

Candidates withdrawn from the current branch history are rejected.
Eligible candidates are tested in a temporary checkout before the real profile
and lockfile change. The job uses the setup mutation lock and journal, stops
launching work before the window closes, and reserves time for rollback. A
failed installation restores the previous profile and guarded lockfile; an
interruption leaves recovery state and prevents another update until reviewed.

Logs and observation metadata live under
`${XDG_STATE_HOME:-~/.local/state}/dotfiles/nightly`. `make nightly-status`
shows the latest recorded result and reason. For a dirty-checkout skip, it also
records Git's short status, including filenames but not file contents; this is a
snapshot taken after the guard detects changes. `last-run.log` contains build and
test diagnostics. The scheduler captures output separately (on Linux, use
`journalctl --user -u dotfiles-nightly.service`). These files are local, not a
history or remote alerting system; an interrupted process may leave an older result.

The updated `flake.lock` remains local for review, with numbered backups for
guarded recovery. Unrelated checkout changes cause a skip. Re-enabling explicitly
accepts the current checkout as the baseline; committing a clean checkout also
lets it proceed. Disable the schedule before moving or removing the checkout.
Normal setup commands continue preserving committed lockfiles.

### CLI migration checks

Run the installed-profile checks before removing an alternate installation:

```bash
python3 scripts/check-cli-migration.py --group first
python3 scripts/check-cli-migration.py --group next
```

The first group exercises encryption, Kubernetes configuration, container image
creation, package scripts, version control, and a temporary Temporal server.
It requires a running Docker engine to execute a local act workflow with a
pinned container image. The next group exercises document rendering, OCR,
metadata, video encoding, benchmarking, and a localhost yt-dlp download.

Both checks exclude Homebrew from PATH and use disposable files, repositories,
keys, and service state. They do not access your Kubernetes cluster or Temporal
server. The yt-dlp package includes its own Deno runtime.

Remove Homebrew copies only after their group passes, then rerun the checks.
Retain formulae required by other Homebrew applications; for example, FreeRDP
and unpaper still depend on Homebrew FFmpeg. No automatic dependency cleanup
is part of this migration.

### Dependency Install Cooldowns

The repo's docs site uses npm (`docs/package-lock.json`). The workstation role manages
dependency release-age settings for npm and Bun:

- npm: manages `min-release-age=1` in `~/.npmrc`. npm does not currently expose
  a documented package or scope exemption key for this setting.
- Bun: links `config/bunfig.toml` to the global bunfig locations, but it sets no
  cooldown. `minimumReleaseAge` was removed because Bun's exclusion list accepts
  only exact package names; the file records the reasoning.

## Per-Project Dev Environments (nix-direnv)

For reproducible per-project tool versions, use [nix-direnv](https://determinate.systems/blog/nix-direnv/).

### One-time machine setup

1. Ensure `direnv` is in `flake.nix` packages
2. Fish hook is preconfigured at `config/fish/conf.d/20-direnv.fish`
3. Global direnv config allows nix-direnv

### Per-repository setup

1. Create `.envrc`:

   ```bash
   use flake
   ```

2. Create `flake.nix` with a dev shell:

   ```nix
   {
     inputs.nixpkgs.url = "github:NixOS/nixpkgs";
     outputs = { self, nixpkgs }: {
       devShells.aarch64-darwin.default = nixpkgs.legacyPackages.aarch64-darwin.mkShell {
         packages = [ /* project-specific tools */ ];
       };
     };
   }
   ```

3. `direnv allow` to trust the environment.

Commit `.envrc` and `flake.nix`; gitignore `.direnv/`. Use cases: language toolchains (Node 20 vs 18), pinned database clients, exact build tool versions, locked cloud CLIs.

## Nix Installation (macOS)

Use the **Determinate Systems macOS Installer**. When Nix is absent,
`./bootstrap.sh` opens its package URL and tells you to rerun after the package
installation completes. The package handles macOS integration, automatic
updates, and Apple Silicon optimization.

For Linux and WSL, the bootstrapper only invokes the official Determinate
installer after the explicit `--install-nix --yes` confirmation shown above.

## Setup and Verification

Use the Make targets for the common workflow, or pass the matching command to
`./bootstrap.sh` directly:

```bash
make install                 # ./bootstrap.sh
make link                    # ./bootstrap.sh link
make link-dry                # ./bootstrap.sh link --dry-run
make git-user                # ./bootstrap.sh git-user
make setup-shell-handoff     # ./bootstrap.sh shell-handoff
make setup-rustup-components # ./bootstrap.sh rustup
make verify                  # ./bootstrap.sh verify
make doctor                  # ./bootstrap.sh doctor
make uninstall               # ./bootstrap.sh uninstall
make uninstall-dry           # ./bootstrap.sh uninstall --dry-run
./bootstrap.sh recover       # inspect interrupted-operation recovery
./bootstrap.sh --run <command>  # run any command in the dev environment
```

Make targets enter the dev environment through `./bootstrap.sh --run`, so they
share the saved environment below. `--run` needs a command and exits 2
without one.

### Dev environment cache

Only `./bootstrap.sh --run` and development targets need the development
shell. Bootstrap caches it under `${XDG_CACHE_HOME:-~/.cache}/dotfiles/dev-env`
by checkout, shell, platform and Nix inputs. Set `DOTFILES_BOOTSTRAP_DEV_CACHE=0`
to bypass the cache. Setup uses a separate Python runtime.

`doctor` is advisory: it reports the host and development-shell environment as
`PASS` or `WARN` without treating not-yet-installed state as an acceptance
failure. `verify` is strict and read-only. It requires an active generation or legacy profile
element sourced from this exact checkout, required binaries in that element's
store output, Python 3.13, and the links, local files, directories and managed
settings for the installed role. It reports missing or changed managed keys
using the same comparison as setup. Include `--shell-handoff` to check
startup files. A full install verifies the selected options and fails if a
required operation failed or was skipped.

Mutating commands share a fail-fast per-user lock under the XDG cache home, so
two setup processes cannot race. Link setup preflights its complete inventory,
records each destination's prior identity, rechecks it before replacement, and
stops when it detects a change. It uses atomic replacements, restores physical
destinations if replacement fails, and journals recovery metadata under
`${XDG_STATE_HOME:-$HOME/.local/state}/dotfiles/`. `doctor`, `verify`, dry runs,
and the default `recover` inspection remain read-only and do not take the
mutation lock. If an interrupted operation is recorded, inspect it first:

```bash
./bootstrap.sh recover
./bootstrap.sh recover --apply --yes  # explicit, guarded mutation
```

Recovery restores only recorded backups or links whose current state still
matches the interrupted operation. It refuses to overwrite later user changes
and leaves the recovery manifest in place when manual intervention is needed.
The manifest records paths, link targets, statuses, timestamps, and one-way
content hashes only; it never records Git identity values, Codex trust
contents, or file contents. Shell startup-file and `.npmrc` symlink referents
must remain inside `HOME`; setup refuses external referents with manual
guidance instead of modifying an unexpected file.

The workstation gets Rust, Cargo, Clippy, rustfmt and rust-analyzer from
locked nixpkgs. Explicit toolchain files, `+toolchain` arguments and
`RUSTUP_TOOLCHAIN` select rustup. Toolchain files inside Cargo's downloaded
dependencies are ignored. The repository's own
`rust-toolchain.toml` remains an explicit project override. Use
`./bootstrap.sh rustup` only to prepare that project toolchain. Servers do
not require Rust.

Committed CI and local Docker acceptance use full GitHub Action SHAs and
multi-platform image manifest digests, so pull requests test exactly the
reviewed inputs. A separate scheduled/manual upstream-freshness workflow strips
the committed image digests in a temporary runner file and builds the current
Ubuntu 24.04, Fedora 45, and Nix 2.35.4 tags. It reports compatibility drift but
never edits the repository. Dependabot proposes weekly Action and Docker digest
updates for human review; no automatic merge is configured. Platform refreshes
are evaluated against the official [Ubuntu release lifecycle](https://wiki.ubuntu.com/Releases)
and [Fedora release lifecycle](https://fedoraproject.org/wiki/User%3AJkurik/Fedora_Release_Life_Cycle).

Run `make check-plan` to see which checks a local change selects and why.
`make check-changed` runs them, including checks for staged, unstaged, and
untracked files. Both compare with the merge base of `origin/main`.
An unknown path or missing comparison selects the full suite.

CI provisions Nix once per fresh native runner. A runner with a working daemon
uses it immediately. Locked quality checks and flake evaluation for Apple
Silicon and both Linux targets share the same runner and Nix store. Application config checks use a smaller
shell containing the pinned parsers. Ubuntu and Fedora acceptance images
already contain Nix. Ubuntu can restore the default branch's locked-input
archive. Fedora and cold Ubuntu branch builds download directly.

CI can reuse a successful default-branch check for matching inputs, runner
image, and architecture for seven days. The job summary links the evidence.
A cache miss runs the check. Manual CI always runs the full suite. Set the
repository Actions variable `CI_FORCE_FULL=true` to force it on pushes and
pull requests too. Reinstall checks the pinned Rust toolchain locally and
runs the Rust installer again if the component inventory or a required tool is missing.

Every pull request and push to `main` or `master` runs `make docs-audit` against
current npm advisories, even when CI reuses other checks. The audit reads the
docs lockfile without installing packages and overrides npm's offline mode.
It fails if npm reports a vulnerability of low severity or higher, or if the
registry query fails. Historical CI replays skip the audit.

Pytest JUnit reports are retained on both success and failure. Documentation
changes build on pull requests, and only pushes to `main` deploy to Pages.
Native macOS 15 arm64 acceptance runs weekly or manually in an isolated
temporary home. Routine pull requests use Linux runners.

The Python package lives in `src/dotfiles_setup/`: `cli.py` owns command
parsing, while focused modules own profile management, linking and cleanup,
advisory diagnostics, strict verification, Rust setup, shell handoff, and Git
identity. Run a command
inside the Nix development environment with `uv run --locked python -m
dotfiles_setup <command>`; normally, prefer `bootstrap.sh` so the Nix boundary
is applied consistently.

To roll back a package change, use `./bootstrap.sh rollback`. Configuration links
are safe to rerun and pre-existing files are kept as timestamped backups. The
annotated `pre-transactional-setup-recovery` tag is the rollback point before
the transactional setup boundary. Keep a known-good Git tag before any later
configuration migration so the repository state itself is also easy to
restore.

## Speed checks

Run `python3 tests/benchmark_setup.py --role workstation` or use `--role server` or `--role minimal`
for a disposable home. The first install can reuse the machine's Nix store.
The runner reports median and p95 across 20 warm samples and checks that
reruns keep the same generation. Pass `--budgets file.json` to enforce local
p95 limits in milliseconds. For example, a budget file can contain
`{"Darwin-arm64-workstation":{"fish":75,"install":500}}`. Calibrate per runner.

## Quick Reference

```bash
# Update the flake and managed profile
make update

# Add new packages
# Edit flake.nix, then update the managed profile:
make profile

# Run the locked Python checks
make test-pre      # Ruff plus the complete pytest suite
make test-local    # ephemeral-HOME-focused pytest suite
make test-shell    # shell-handoff pytest suite
make test-syntax   # Bash and Fish parsing
make test-eval     # all declared flake systems, evaluation only
make test-linux    # quick Linux evidence from macOS: tests, install twice,
                   # doctor, verify, smoke in Ubuntu (DOCKER_CASE=fedora for Fedora)
make test-docker   # Python Ubuntu/Fedora driver
make test          # alias for make test-pre

# Documentation
make docs-audit    # check the lockfile against the npm registry
make docs-build    # clean install and production build
make docs
```
