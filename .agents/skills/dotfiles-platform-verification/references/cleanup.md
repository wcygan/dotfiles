# Cleanup Contract

Every run owns its temp tree or VM and must remove it. Shared caches and base
images are retained deliberately; they are not run-owned.

## Ownership

| Artifact | Owner | Removed by a passing run | Retained |
|---|---|---|---|
| `$TMPDIR/dotfiles-macos-e2e-*` temp tree | macOS host journey | yes, in `finally` | only with `--keep` |
| `$TMPDIR/dotfiles-recovery-journey-*` temp tree | recovery journey | yes, in `finally` | only with `--keep` |
| Tart VM `dotfiles-e2e-*` | Tart journey | yes, `tart stop` + `tart delete`, then verified with `tart list` | only with `--keep` |
| Tart VM log `$TMPDIR/dotfiles-e2e-*-tart.log` | Tart journey | yes, on success | kept on failure or `--keep` |
| Docker container | none; checks are build steps | n/a | never |
| Docker image `nixdotfiles:test-<distro>` | Docker matrix | never created | only with `--keep`, which loads it |
| Docker build cache | shared | no | yes; `--prune-cache` is opt-in and global |
| Docker base layers | shared | no | yes |
| Tart base `tahoe-base` | shared | no | yes |
| Tart OCI cache | shared | no | yes; `tart prune --entries caches` is a separate manual action |
| Nix store | shared | no | yes |
| Logs the caller captured | caller | no | yes, small evidence |

## Verify Cleanup

Run the checks for the journey you used. For Docker, compare the test image
tags and IDs before and after the build.

```sh
find "${TMPDIR:-/tmp}" -maxdepth 1 -name 'dotfiles-macos-e2e-*' | grep . || echo "no host temp trees"
find "${TMPDIR:-/tmp}" -maxdepth 1 -name 'dotfiles-recovery-journey-*' | grep . || echo "no journey temp trees"
tart list | grep dotfiles-e2e || echo "no Tart e2e VMs"
find "${TMPDIR:-/tmp}" -maxdepth 1 -name 'dotfiles-e2e-*-tart.log' | grep . || echo "no Tart e2e logs"
docker image ls --filter 'reference=nixdotfiles:test-*' --format '{{.Repository}}:{{.Tag}} {{.ID}}'
```

Both scripts create their files with Python's `tempfile`, which uses `$TMPDIR`
(`/var/folders/...` on macOS). A `/tmp` glob finds nothing there and passes
whether or not cleanup worked. `find` also avoids zsh's error on an unmatched
glob.

Interpretation:

- Host tree absent: pass.
- Tart e2e VM absent: pass. The persistent `tahoe-base` and any pre-existing
  `tahoe-base-e2e-test` are not this run's artifacts.
- The Docker matrix runs its checks during the build and starts no separate
  container. Both image queries must succeed. The default build leaves the
  list unchanged. Report any image loaded with `--keep`.
- `git status --short`: only unrelated user work.

## What Never to Delete

Never delete these as part of a run:

- `tahoe-base` or another Tart base image;
- pre-existing Tart VMs that the run did not clone;
- Docker base layers or build cache by default;
- the Nix store or profile generations;
- the user's real HOME, XDG, CODEX, RUSTUP, or CARGO state.

`tart prune --entries caches` and `docker builder prune` are manual space
reclaims, not verification cleanup.

## Failure Cleanup

The macOS scripts clean in `finally`, including after a failed install or smoke test.
Still verify:

- If a Tart VM remains, run `tart delete <vm>` and rerun the journey.
- Keep images requested with `--keep`. Never remove a pre-existing tag as
  part of cleanup.
- If a host temp tree remains, remove the printed path.
- Keep the failed run's log. The cleanup proof and the failure evidence are
  separate; do not delete the log to make the cleanup check pass.

## Concurrency and Isolation

Run one platform journey at a time on one host:

- Docker uses fixed image tags `nixdotfiles:test-ubuntu` and
  `nixdotfiles:test-fedora`;
- Docker build cache and the Nix store are shared;
- Tart VM names use a one-second timestamp;
- the macOS host journey uses a unique `mktemp` tree but shares the Nix store.

If two runs must overlap, give them separate image tags, VM names, and temp
roots; this skill does not provide that isolation.

## Disk Notes

- `tahoe-base` is tens of GB, and a macOS VM needs roughly 50 GB of free disk.
- A `--keep` image is large; remove it with `docker image rm -f <tag>` when done.
- The Docker build cache holds the stage layers that make reruns fast.
- The Tart OCI cache and Docker build cache are the large shared caches. Reclaim
  them manually only when their reuse cost is not worth the space.
