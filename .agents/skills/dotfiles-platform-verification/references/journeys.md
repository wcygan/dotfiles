# Journeys

Run from the repository root. Capture stdout and stderr to a log; the scripts
print the commands they run and the guest/container results.

## Preflight

```sh
git status --short
git diff --exit-code -- flake.lock uv.lock agent-skills.lock.toml
make --dry-run help >/dev/null
```

A dirty tree is acceptable only for unrelated user work. The verification runs
must not modify tracked files.

## 1. macOS isolated host

Runs `make test-syntax`, `make test-pre`, install twice, doctor, and strict verify
inside a temporary HOME/XDG/CODEX/RUSTUP/CARGO tree.

```sh
python3 tests/macos_e2e.py | tee /tmp/dotfiles-macos-host.log
```

Useful flags:

```sh
python3 tests/macos_e2e.py --reuse-rustup   # reuse host rustup/cargo caches
python3 tests/macos_e2e.py --skip-tests     # install/doctor/verify only
python3 tests/macos_e2e.py --keep           # retain the temp tree for debugging
```

Success:

- exit 0
- `macOS isolated acceptance passed`
- the pytest summary before the install reports no failures (589 passed,
  1 skipped on 2026-11-29)
- the second install reports `Nix profile element is current` and does not
  upgrade the profile
- strict verify prints no `[FAIL]` (23 `[PASS]` lines on 2026-11-29: profile
  origin, profile tools, Python, rust-analyzer, and one per managed link; the
  isolated HOME has no nightly scheduler line)
- `git diff --exit-code` on the lockfiles succeeds

Cleanup check. The temp tree is created by `tempfile.mkdtemp`, so it lives under
`$TMPDIR` (`/var/folders/...` on macOS), not `/tmp`:

```sh
find "${TMPDIR:-/tmp}" -maxdepth 1 -name 'dotfiles-macos-e2e-*' | grep . || echo "no host temp trees"
```

`--keep` prints the retained path; remove it manually when done.

Measured here: 54.0s fully isolated on 2026-11-29; 37.4s with `--reuse-rustup`
(earlier measurement).

## 2. macOS Tart VM

Clones a base image, boots it headless with the checkout shared in, copies the
checkout, installs Nix if absent, runs install twice, doctor, verify, then
deletes the VM and verifies deletion.

```sh
python3 tests/macos_vm_e2e.py | tee /tmp/dotfiles-macos-vm.log
```

Useful flags:

```sh
python3 tests/macos_vm_e2e.py --base tahoe-base
python3 tests/macos_vm_e2e.py --base ghcr.io/cirruslabs/macos-tahoe-base:latest
python3 tests/macos_vm_e2e.py --keep          # leave the VM running
python3 tests/macos_vm_e2e.py --with-tests    # also run test-syntax/test-pre in the VM
```

Success:

- exit 0
- `macOS Tart acceptance passed`
- strict verify prints no `[FAIL]` (PASS count not remeasured since the
  verify checks changed; compare against the isolated host count)
- the script reports `cleanup failed` if the VM still exists

Cleanup checks. The VM log is `$TMPDIR/dotfiles-e2e-<timestamp>-tart.log`:

```sh
tart list | grep dotfiles-e2e || echo "no Tart e2e VMs"
find "${TMPDIR:-/tmp}" -maxdepth 1 -name 'dotfiles-e2e-*-tart.log' | grep . || echo "no Tart e2e logs"
```

The base image (`tahoe-base`) is retained. The in-guest Nix store and toolchain
are deleted with the VM. If `--keep` was used, the script prints the stop and
delete commands.

Measured here: 288.3s with a fresh `tahoe-base` that has no Nix. A pre-warmed
base would be faster.

## 3. Ubuntu container

Builds the Dockerfile's `acceptance` stage with `--output type=cacheonly`. The
install, reinstall, `doctor`, `verify`, and smoke check are `RUN` steps, so a
passing build is the check. Nothing is exported or run afterwards. `make
test-linux` is the same build plus the test suite (`--target tests`).

```sh
python3 tests/docker_matrix.py --case ubuntu | tee /tmp/dotfiles-ubuntu.log
```

## 4. Fedora container

Same flow with `Dockerfile.fedora`.

```sh
python3 tests/docker_matrix.py --case fedora | tee /tmp/dotfiles-fedora.log
```

Both cases at once:

```sh
python3 tests/docker_matrix.py | tee /tmp/dotfiles-linux.log
```

Useful flags:

```sh
python3 tests/docker_matrix.py --keep         # also load nixdotfiles:test-<distro>
python3 tests/docker_matrix.py --target tests # also run the test suite
python3 tests/docker_matrix.py --prune-cache  # global Docker build-cache prune
python3 tests/docker_matrix.py --dry-run      # print commands only
```

Success:

- exit 0 (the build passed)
- the smoke `RUN` step finds `fish`, `rg`, and `nvim`
- fish loads `nix-try`, `__direnv_export_eval`, and `NIX_CONFIG`
- strict verify passes in its `RUN` step

Cleanup checks:

```sh
docker images --format '{{.Repository}}:{{.Tag}}' | grep nixdotfiles || echo "no test images"
```

The default loads no image and runs no container. `--keep` loads the tagged
image so you can debug inside it. Docker reuses unchanged stages; a cold build
cache or a changed `flake.nix`, `flake.lock`, or `rust-toolchain.toml` is much
slower (see `tests/DOCKER-TEST-GUIDE.md`).

## 5. Installed host audit

For a machine where Nix is installed and `./bootstrap.sh install` already ran.
Every command is read-only and needs no approval. It checks the real HOME, so it
covers what the isolated runs cannot: the nightly scheduler, the host's own
links, and the local Codex config.

```sh
./bootstrap.sh doctor
./bootstrap.sh verify
./bootstrap.sh recover
./bootstrap.sh link --dry-run
```

Capture each exit code separately; in zsh, `PIPESTATUS` does not exist, so do not
pipe these through `tail` when you need the status.

Success:

- `doctor` exits 0 with only `[PASS]` (a `[WARN]` is advisory; report it)
- `verify` exits 0 with no `[FAIL]` (24 `[PASS]` lines on 2026-11-29: the
  isolated 23 plus the nightly scheduler)
- `recover` prints `No interrupted dotfiles operation needs recovery.`
- `link --dry-run` prints `[DRY] Already linked:` for every managed link and no
  `Would link` or `would replace`; a `Would link` line names drift that the
  next install would change
- `git status --short` is unchanged by the audit

A real `./bootstrap.sh` on this machine is a deployment, not this journey. Run
it only with approval, then rerun the audit.

## 6. Interrupted install and recovery

Drives the real `install` and `recover` CLI entry points, link step, journal,
and recovery in a temporary HOME/XDG/CODEX tree. The Nix profile, rustup, and
strict verify steps are stubs so a failure can be injected at each boundary;
this journey does not touch the host profile or the network.

```sh
./bootstrap.sh --run env PYTHONPATH=src uv run --locked python tests/recovery_journey.py
```

`--keep` retains the temp tree and prints its path.

It runs three cases:

| Case | Expected |
|---|---|
| Ctrl-C during the profile step | install interrupted, `nothing needs recovery`, journal `failed`, `recover` finds nothing, rerun succeeds |
| rustup fails after links applied on a fresh HOME | install exits 1, links kept, journal `failed`, `recover` finds nothing, rerun succeeds |
| Ctrl-C in the middle of the link batch | journal `recovery-needed`, next install refused, `recover` lists entries, `recover --apply --yes` completes, install then succeeds |

Success: exit 0, `recovery journey passed`, and no `[FAIL]` line.

Cleanup check:

```sh
find "${TMPDIR:-/tmp}" -maxdepth 1 -name 'dotfiles-recovery-journey-*' | grep . || echo "no journey temp trees"
```

The injected Ctrl-C is a raised `KeyboardInterrupt`. To check that a real
signal reaches Python through `bootstrap.sh`, `nix`, and `uv`, start
`./bootstrap.sh install` in an isolated HOME (reuse `isolated_environment` from
`tests/macos_e2e.py`) in its own process group, send `SIGINT` to the group
after the dev environment is ready, and expect exit 130, the
`Install interrupted; nothing needs recovery` line, and journal `failed`. On
2026-11-29 a signal at 6s matched; one at 3s arrived before Python started
and wrote no journal, which is also correct.

## Evidence Checklist

| Check | Expected |
|---|---|
| host exit code | 0 |
| host temp tree | absent |
| Tart exit code | 0 |
| `dotfiles-e2e-*` VMs | absent |
| Docker exit code | 0 |
| `nixdotfiles` containers | absent |
| Docker images | absent by default; present only with `--keep` |
| host audit exit codes | 0 for doctor, verify, recover, and the link preview |
| host link preview | every link `Already linked` |
| recovery journey exit code | 0, `recovery journey passed` |
| recovery journey temp tree | absent |
| `git status --short` | only unrelated user work |
| lockfiles | unchanged |

## Failure Handling

- Host run: the temp tree is removed in `finally`. If `rmtree` fails, the run
  fails; remove the printed path before rerunning.
- Tart run: the VM is stopped and deleted in `finally`; the script verifies
  `tart list`. If `cleanup failed` appears, run `tart delete <vm>` and rerun.
- Docker run: a failed `RUN` step fails the build and prints its log. Fix that
  step and rerun; a loaded `--keep` image is removed with `docker image rm -f <tag>`.
- Keep the log after a failure. It is the evidence for the next investigation.
