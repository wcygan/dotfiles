---
name: agent-skills-integration
description: Route reusable skill and global command requests, audit or refresh the shared catalog, and resolve pin, installation or discovery problems.
---

# Agent Skills Integration

The provider repository owns the reusable catalog. Dotfiles owns the exact
commit in `agent-skills.lock.toml` and the consumer installer. Project-only
skills live in this repository's `.agents/skills/`. Use
[dotfiles-operations](../dotfiles-operations/SKILL.md) alongside this skill.

## Choose the requested operation

For an ambiguous refresh, compare the pin, installed revision and provider
checkout. If restoring the pin and publishing edits would differ, resolve
the intended revision before writing.

- **Author or review a reusable skill.** Work in the provider checkout.
  Read its `AGENTS.md` and follow the catalog maintenance guide there.
  An authoring request alone leaves installation and the pin unchanged.
- **Audit the installed catalog.** Run `./bootstrap.sh agent-skills --check`.
  It reads the installed files and the pinned GitHub tree. Report the commit,
  count, destination, and any mismatch it identifies.
- **Install the recorded pin on a fresh host or restore it.** Read
  `agent-skills.lock.toml` and run the authorized `./bootstrap.sh agent-skills`.
  It installs that exact commit through GitHub CLI and verifies the result.
  A pinned reinstall preserves the lock even when newer releases exist.
- **Install or publish work from a provider checkout.** Inspect
  `git status --short` in both repositories. Read the provider's
  `AGENTS.md` and follow its release procedure for `just install`.
  Audit the resulting pin once both pushes reach the remote.
- **Advance the pin without a provider checkout.** Resolve the requested
  provider revision and review the changes from the existing pin. With
  authorization to update the lock, set only its commit to the reviewed full
  lowercase 40-character SHA. When installation is also requested, run the
  pinned installer and audit the result. Commit and push only when authorized.

## Separate installation from discovery

The pinned audit verifies the shared installation. It cannot establish
what a model sees. For discovery, use the provider's catalog maintenance
guide and its harness checks. Compare resolved paths and versions before
treating an alternate path as a second copy. A Claude link may point at
the same files. A client may find every skill while missing the global
instructions. Check the managed destinations in `src/dotfiles_setup/links.py`
against `config/agents/AGENTS.md` independently.

## Collisions, stale copies, and recovery

The installer refuses duplicate locations or a same-name skill from another
source. Report the conflicting name, source, and path. For a stale provider
skill or obsolete files in a retained skill, an explicitly authorized
`./bootstrap.sh agent-skills --prune` archives the affected trees outside
skill discovery and reinstalls the pinned catalog. A separately authorized
`--reset --yes` includes unrelated shared-user skills. Use read-only
`./bootstrap.sh recover` to inspect an interruption. Recovery apply needs
its own go-ahead. See the [pinned skills runbook](../dotfiles-operations/references/operations.md#pinned-global-agent-skills)
for reconciliation and legacy-copy cleanup.

## Change the integration

The dotfiles installer uses `gh skill install` with `--dir`, `--all`, and
`--pin` and resolves the lock's shared directory under the current home. Keep
this operation explicit, serialized, and journaled. The provider installer is
a separate writer. Keep the shared audit read-only and lock-free.

The audit checks each expected provider skill's source, custom-directory
scope, exact version, pinned flag, path, files, and source attestation. It also
detects retired provider entries. GitHub CLI refreshes `updatedAt` when it
reinstalls unchanged skills. Compare the normalized provider inventory and
installed contents across reruns. Other providers may have skills in the same
directory.

For integration code changes, inspect `src/dotfiles_setup/agent_skills.py`,
its CLI and recovery paths, and `tests/test_agent_skills.py`. Run the focused
tests and the [applicable validation gates](../dotfiles-operations/references/operations.md#validation-matrix).
Use `make agent-skills-check` for live acceptance. It runs the same read-only
audit as `./bootstrap.sh agent-skills --check`.
