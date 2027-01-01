# Operations Runbook

## Install and Onboard

### Existing Nix installation

```bash
./bootstrap.sh
./bootstrap.sh verify
```

Setup takes the per-user lock and inspects any interrupted operation. It
builds a candidate with the locked inputs, checks its tools, switches a private
profile, applies the managed links and verifies the result. A matching role,
checkout, system, input fingerprint and store path let it skip the build.
Configuration stays linked to this checkout.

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

### macOS without Nix

Run `./bootstrap.sh`. The bootstrapper opens the Determinate macOS package and
stops. Complete the package installation, start a new shell, and rerun. Do not
automate past the package handoff.

### Linux or WSL without Nix

Only after explicit authorization:

```bash
./bootstrap.sh --install-nix --yes
```

The bootstrapper may then invoke the official Determinate installer.

### Optional shell handoff

```bash
./bootstrap.sh install --shell-handoff
# or independently
./bootstrap.sh shell-handoff
```

This is opt-in because it changes interactive Bash/zsh startup behavior.

### Pinned global agent skills

Use `$agent-skills-integration` for every provider-source, consumer-pin,
installation, verification, collision, stale-skill, or recovery decision. It
defines the authoritative provider/consumer/runtime boundary and pin-advance
workflow.

On a machine that has the `agent-skills` checkout, routine installs and pin
advances happen there with `just install`, which also commits
`agent-skills.lock.toml` in this repository; do not repeat them here. Run the
check below to audit the result.

On a fresh machine, or to recover, install or reconcile the external
`agent-skills` collection for Codex's shared user scope through the supported
root entry point:

```bash
./bootstrap.sh agent-skills
./bootstrap.sh agent-skills --check
```

The first command is mutating, serialized, and journaled. It reads the exact
commit and portable relative directory from `agent-skills.lock.toml`, refuses
same-name skills from another source or location, invokes `gh skill install
--dir "$HOME/.agents/skills"`, and verifies all pinned catalog entries afterward
through `gh skill list --dir` and the pinned Git tree. The check command is
read-only and requires GitHub access. Installed skill copies and GitHub CLI
tracking state are machine-local outputs. GitHub CLI's
current Codex host mapping still uses `~/.codex/skills`; this integration uses
the shared user directory documented by Codex instead. GitHub CLI does not
prune files or skill directories removed upstream. The consumer check now
rejects retired provider-owned entries. Reconcile an authorized provider update
with `./bootstrap.sh agent-skills --prune`; it archives retired copies
belonging to that provider and installed skill trees containing files absent from
the new pin. Those affected trees are reinstalled through GitHub CLI after archival;
this prevents its overlay install from retaining removed files. An explicitly requested complete shared-user reset
uses `./bootstrap.sh agent-skills --reset --yes` and also archives unrelated
shared user skills. Both preserve exact accepted trees under
`$XDG_STATE_HOME/dotfiles/agent-skills-archives` (default `~/.local/state`),
outside skill discovery roots. Normal installation does not imply reset authority.

Pruning refuses a skill tree that holds anything but files and directories, such
as a `.venv` a tool wrote into an installed copy, and names the entry. Move the
entry out with the user's go-ahead, run `./bootstrap.sh recover --apply --yes`
to acknowledge the failed run, then rerun the command.

An unchanged rerun is catalog-state idempotent, not a byte-for-byte no-op.
Because the command uses `--force`, GitHub CLI refreshes `updatedAt` for the
managed entries in the machine-local `~/.agents/.skill-lock.json`. Treat a
timestamp-only tracking diff as expected bookkeeping. Acceptance requires the
normalized inventory, source, custom-directory scope, exact pin, installed
paths, duplicate-name count, and installed file contents to remain unchanged;
any other difference is a failed idempotency check. `$agent-skills-integration`
is authoritative for this boundary.

After a successful shared-directory install and verification, an explicitly
authorized migration may quarantine the prior Codex-host copies with:

```bash
./bootstrap.sh agent-skills --cleanup-legacy --yes
```

That cleanup refuses to move any legacy entry unless every expected skill has
one matching Codex user-scope path, source, pin, and version. It reports each
retained `.dotfiles-cleanup.*` path. GitHub CLI still discovers skills in these
quarantines. Inspect the trees and verify the shared catalog, then move the
reported quarantines to the platform trash to finish duplicate removal.
The command does not purge foreign or stale skills.

## Inspect and Diagnose

```bash
./bootstrap.sh doctor      # advisory; PASS/WARN
./bootstrap.sh verify      # strict and read-only; PASS/FAIL
./bootstrap.sh recover     # read-only recovery inspection
nix profile list --json    # profile identity and store outputs
./bootstrap.sh --run <command>  # run a command in the dev environment
```

Only development commands enter the cached dev shell. Use
`DOTFILES_BOOTSTRAP_DEV_CACHE=0` to bypass its cache. Setup uses Nix Python.

A full `install` ends with an `Install took ...` line, and each journal
operation records `duration_ms`; read these before guessing where time goes.
The line includes a startup figure only when `bootstrap.sh` exported a
sub-second `DOTFILES_BOOTSTRAP_STARTED_AT` (`${EPOCHREALTIME:-$(date +%s.%N)}`);
otherwise it omits startup. Commands that go through `run_mutation` (`profile`,
`rustup`, `link`, `shell-handoff`, `uninstall`, `git-user`, `agent-skills`,
`nightly-schedule`) record `duration_ms` on their journal entry and print no
timing line.

Interpret failures from the earliest violated boundary:

1. pending recovery or mutation lock;
2. Nix availability and exact profile origin;
3. profile store-output binaries and Python version;
4. pinned Rust toolchain resolution;
5. role-specific links, local files, directories and managed setting keys.

Do not repair strict verification by consulting ambient `PATH`, renaming a
profile element, changing the global rustup default, or comparing copied config
contents.

## Links, Configuration, and Cleanup

Run `./bootstrap.sh plan` from the owning checkout. Use `--role minimal`,
`--role server` or `--role workstation` to preview a switch. A plus marks
an addition and a tilde marks a change. Check the reported backups before
approval. Passing `--agent-permissions` includes elevated defaults in this
preview. Apply that option only on an explicit request for elevated access.
Use `--shell-handoff` to include startup changes. The same options are
available for strict verification after installation.

```bash
./bootstrap.sh link --dry-run
./bootstrap.sh uninstall --dry-run
```

Apply only with the requested authority:

```bash
./bootstrap.sh link
./bootstrap.sh uninstall
```

New configuration belongs under `config/**` and must be added to the inventory
in `src/dotfiles_setup/links.py`. Use XDG destinations only for XDG-compliant
programs. Add platform and HOME/XDG/CODEX override tests for path changes.

## Interrupted Operations

Always inspect first:

```bash
./bootstrap.sh recover
```

Apply only after reviewing every proposed action and receiving explicit
authorization:

```bash
./bootstrap.sh recover --apply --yes
```

An authorized install reconciles interrupted generation installs under the
mutation lock. Changed files, unknown origins and incompatible journals block
automatic recovery. Inspect the conflict first. Manual recovery apply still
requires approval. Use `./bootstrap.sh rollback` for an approved package rollback.

An interrupted `agent-skills` command also has external state that recovery
does not reverse automatically. Inspect it with `./bootstrap.sh agent-skills
--check`; an authorized recovery apply only acknowledges that state.

Use the annotated `pre-transactional-setup-recovery` tag only as the known
repository rollback point before the transactional architecture; it does not
replace user-file or Nix-generation recovery.

## Package and Toolchain Maintenance

### Add or remove a Nix package

1. Edit `flake.nix`.
2. Run focused evaluation and tests.
3. Update the managed profile:

   ```bash
   ./bootstrap.sh profile
   ./bootstrap.sh verify
   ```

Do not modify `flake.lock` merely to change the package list.

### Update nixpkgs

Use [nix-update](../../nix-update/SKILL.md) for lockfile-only updates, version
comparisons, and validation. When the user authorizes updating all inputs and
applying them, `make update` changes `flake.lock` and then updates the profile.
Run `./bootstrap.sh verify` after application. Ordinary develop, profile, test,
and CI consumers must retain `--no-write-lock-file` behavior.

The selected nixpkgs branch must support Apple Silicon macOS and both Linux
targets (x86-64 and arm64). A successful Linux build is not proof of that
contract; run `make test-eval` and use macOS evidence when behavior is
platform-sensitive.

### Local nightly Nix updates

`./bootstrap.sh nightly-schedule enable|disable|status` owns the opt-in user
scheduler. `nightly-run` checks the local 03:00–04:00 window before entering any
Nix development shell. Generated scheduler destinations and the explicitly
managed nightly lockfile are inventoried by `links.nightly_files`; these are
journaled files, not default configuration links.

Only newly observed direct GitHub input snapshots that have completed a
seven-day quarantine are eligible. Each run reads the branch head with
`nix flake prefetch --json --refresh` and uses the top-level store hash as the
lockfile's `narHash`. Older Nix versions that omit `locked` from prefetch
output use `nix flake metadata`. Repeated `Nix returned invalid GitHub
revision metadata` lines in `scheduler.log` mean the updater is failing to
record observations. Observation age measures how long this machine has
known about the snapshot. Candidate builds and repository checks run before
application. Leave the resulting lockfile and backups for review. Do not
auto-commit or push. Unrelated edits, pending recovery, or an active setup
mutation stop the run. See README for logs and rollback.
First enablement is explicit. Subsequent normal installs reconcile a remembered
opt-in, including recovering a requested-but-incomplete setup. Enable/repair
runs an ephemeral scheduler job through the actual bootstrap entry point.
Strict read-only verify checks generated files, loaded registration, and the
matching successful probe. Linux additionally requires persistent enablement,
an active timer, and a next execution time.

### Update Rust

The workstation gets Rust, Cargo, Clippy, rustfmt and rust-analyzer from
locked nixpkgs. Explicit toolchain files, `+toolchain` arguments and
`RUSTUP_TOOLCHAIN` select rustup. The repository's own
`rust-toolchain.toml` remains an explicit project override. Use
`./bootstrap.sh rustup` only to prepare that project toolchain. Servers do
not require Rust.

### Update Python or uv

Keep the Python constraint aligned across `flake.nix`, `pyproject.toml`, Ruff,
tests, strict verification, Docker fixtures, and CI. Regenerate `uv.lock` only
through an intentional dependency/runtime update and verify with
`uv lock --check` through `make test-pre`.

### Update Action or container pins

- Pin every GitHub Action to a full 40-character release commit and keep its
  human-readable version comment.
- Pin every normal Docker base to a full multi-platform manifest digest.
- Keep floating `--pull` behavior confined to `freshness.yml`.
- Let Dependabot propose updates for human review; do not enable auto-merge.
- Re-run `tests/test_repository_policy.py`, the affected workflow-equivalent
  target, and the Docker matrix when image inputs change.

## Validation Matrix

| Change | Required local evidence |
| --- | --- |
| Skill or docs only | frontmatter/link check; `make test-pre`; docs build when docs change |
| Python setup behavior | focused pytest; `make test-pre`; strict verify when applicable |
| Managed links or cleanup | focused pytest; `make test-local`; `make test-pre` (includes the crash-point sweep in `tests/test_crash_sweep.py`) |
| Shell handoff or Fish | focused pytest; `make test-shell`; `make test-syntax` |
| Nix package or system declaration | `make test-pre`; `make test-eval`; profile/verify when installed |
| Cross-platform bootstrap | prior gates plus `make test-linux` (quick Linux evidence from macOS) or `make test-docker`; relevant macOS evidence |
| Docker or CI policy | focused policy tests; YAML parse; `make test-linux` or `make test-docker` |
| Documentation | `make docs-audit`; `make docs-build` |
| Broad setup/recovery change | all non-Docker gates, Docker matrix, explicit recovery tests, live read-only verify |

`make test-eval` evaluates all declared systems but does not build them. Docker
acceptance covers Ubuntu and Fedora, not macOS. Record those distinctions in
the handoff.

## CI and Scheduled Operations

### Required pull-request CI

`.github/workflows/ci.yml` runs:

- locked Ruff/pytest and syntax validation;
- native Linux install twice to prove idempotency, followed by strict verify;
- all-system flake evaluation without building;
- Ubuntu/Fedora Docker acceptance. Fedora fetches pinned dependencies during
  the first install. Ubuntu uses an exact archive shared by the default branch
  and fetches directly on a cache miss outside that branch. Local builds keep
  the reusable prewarm layer;
- an always-run summary that fails unless every required job succeeded.

Use `make check-plan` to inspect the comparison and `make check-changed` to
run its local checks. CI runs full acceptance on manual dispatch. On pushes
and pull requests, a job can reuse a matching receipt from a successful
default-branch CI push for seven days. Its summary records the source run.
Set `CI_FORCE_FULL=true` in repository Actions variables to force fresh checks.

Each job uses explicit runners, timeouts, least-privilege permissions, pinned
actions, safe diagnostics, and a final tracked-input diff check. Keep local
Make targets canonical so CI and developer acceptance cannot drift apart.

### macOS acceptance

`.github/workflows/macos.yml` runs Apple Silicon weekly or manually in an
isolated HOME/XDG/CODEX/RUSTUP/CARGO tree. It runs `make test-macos` for
locked tests, two installs, doctor, and strict verification.

Locally, `make test-macos` runs that isolated-tree flow without a VM, and
`make test-macos-vm` runs it in an ephemeral Tart VM (Apple Silicon only). The
VM target clones a base image, boots it headless with the checkout shared in,
installs Nix in the guest if absent, runs install twice, doctor, and strict
verify, then deletes the VM. Pass flags to the runner directly, for example
`python3 tests/macos_vm_e2e.py --keep` or `--base <image>`.

Local acceptance cleans up after itself. `tests/macos_e2e.py` removes its temp
tree, `tests/macos_vm_e2e.py` deletes its VM and verifies that deletion, and
`tests/docker_matrix.py` exports nothing: a passing build is the check, so no
image remains. Pass `--keep` to retain a temp tree or VM, or to load the
tagged image `nixdotfiles:test-<distro>` for debugging. `--prune-cache`
additionally prunes the shared Docker build cache.

### Upstream freshness

`.github/workflows/freshness.yml` is scheduled/manual compatibility evidence.
It removes committed Docker digests only in temporary runner files, pulls
current tags, and verifies the resulting image. It must never rewrite or
commit repository files.

### Documentation deployment

`ci.yml` runs `make docs-audit` on each pull request and push, even when
other checks reuse a receipt. The audit queries npm for current advisories
against the lockfile. Only historical replays with `shadow_head` skip it.

Pull requests that touch documentation inputs also run `make docs-build`
in `ci.yml`. The separate `deploy-docs.yml` workflow builds the site on
relevant pushes to `main` and on manual runs. Only pushes to `main` can
upload and deploy Pages, with write permissions scoped to the deploy job.

## Operational Handoff

Always include:

- exact files and public interfaces changed;
- commands and test counts;
- actual platform evidence versus evaluation-only or workflow-defined coverage;
- lockfile and worktree state;
- interrupted-operation or backup state, if relevant;
- rollback commands or tags;
- skipped checks and residual risks;
- commit/push/deploy status.
