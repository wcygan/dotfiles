---
name: dotfiles-operations
description: Diagnose or change bootstrap, managed links, profiles, recovery, CI and platform acceptance in this checkout.
---

# Can a fresh install and a repeat install both succeed safely?

Start with the [repository instructions](../../../AGENTS.md) for ownership,
focused skills and approval. Use the [architecture](references/architecture.md)
to trace a change from `bootstrap.sh` to its Python owner and the state it
manages. Read the relevant [runbook](references/operations.md) section.
Check assumptions against the implementation and the live destination.

## Diagnose before repairing

`./bootstrap.sh doctor` gives advice. `./bootstrap.sh verify` tests the
installed contract. A binary on PATH can hide a profile from a different
checkout. Compare the resolved origin with `nix profile list --json` when
identity matters. Keep secrets and machine-local values out of diagnostics.

After an interruption, inspect `./bootstrap.sh recover` without applying
changes. A busy lock, conflicting destination or changed identity needs
resolution before the affected mutation. Preserve the journal and any
new user edits. Continue independent checks.

## Change the owner

Keep mutations behind preflight, the per-user lock, journal, atomic
replacement and guarded recovery. Default installation leaves Bash and
zsh startup files alone. Shell handoff is an explicit operation.

Use `$agent-skills-integration` for catalog work. For platform-dependent
behavior use [cross-platform-guardian](../cross-platform-guardian/SKILL.md).
For host or container acceptance use [dotfiles-platform-verification](../dotfiles-platform-verification/SKILL.md).
For the scheduled updater use [nightly-nix-updates](../nightly-nix-updates/SKILL.md).

## Prove the guarantee

Exercise the failure in a focused test. For a new managed destination,
consider an existing user file, a correct link, a stale link and an edit
after interruption. Check the [validation matrix](references/operations.md#validation-matrix)
and [migration history](references/migrations.md). Run the applicable
gates and distinguish native host evidence from simulations.

Inspect `git diff --check`, `git status --short` and the diff against HEAD
for every lock. Report the verified result, outstanding risks, recovery
state and any changes made outside the checkout.
