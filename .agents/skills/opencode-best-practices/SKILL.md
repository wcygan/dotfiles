---
name: opencode-best-practices
description: "Reference OpenCode V2 best practices, docs, model-routing checkpoint, swarming patterns, and dotfiles vs. agent-skills boundaries when designing or updating OpenCode setup in this repository."
---

# OpenCode Best Practices

## Source of truth

Treat the [OpenCode V2 docs](https://opencode.ai/docs/) as the source of truth
for configuration, agents, commands, skills, and tools. Always verify current
V2 syntax before editing config, and never use deprecated V1 fields (`prompt`,
`permission`, `tools`, `disable`, `maxSteps`, `subtask`).

| Topic | V2 Docs URL |
| --- | --- |
| Full page index | `https://opencode.ai/docs/llms.txt` |
| Configuration & schema | `https://opencode.ai/docs/config/` |
| Custom agents & subagents | `https://opencode.ai/docs/agents/` |
| Slash commands | `https://opencode.ai/docs/commands/` |
| Models & `#variant` syntax | `https://opencode.ai/docs/models/` |
| Skills & discovery precedence | `https://opencode.ai/docs/skills/` |
| Global & project `AGENTS.md` | `https://opencode.ai/docs/instructions/` |
| Built-in tools & subagents | `https://opencode.ai/docs/tools/` |

OpenCode watches config files, `agents/`, `commands/`, and `AGENTS.md` and
reloads changes live on save (use `/reload` to force a reload). Restarting the
background service is not needed for config edits.

## Ownership: `dotfiles` vs. `wcygan/agent-skills`

Keep harness-specific OpenCode configuration in this repository and portable
skills in `wcygan/agent-skills`:

- **`wcygan/agent-skills`** owns reusable, harness-agnostic skills installed
  into `~/.agents/skills/` and pinned in
  [agent-skills.lock.toml](../../../agent-skills.lock.toml) (see
  [agent-skills-integration](../agent-skills-integration/SKILL.md)). OpenCode
  V2 discovers `~/.agents/skills/` automatically. Do not put OpenCode-specific
  `model:`, `agent:`, or `subagent:` bindings in `agent-skills`.
- **`dotfiles`** owns OpenCode-specific configuration under `config/opencode/`
  (`opencode.jsonc`, `agents/*.md`, `commands/*.md`) and shared global
  instructions in [config/agents/AGENTS.md](../../../config/agents/AGENTS.md).

## Managed links and machine-local state

**Never symlink `~/.config/opencode/` as a whole directory.** That directory
contains machine-local mutable state and secrets—notably
`~/.config/opencode/service.json` (background service password) and
machine-local TUI preferences in `cli.json`.

When wiring OpenCode into [src/dotfiles_setup/links.py](../../../src/dotfiles_setup/links.py),
link only the individual portable targets:

| Repository source | Managed destination | Purpose |
| --- | --- | --- |
| `config/opencode/opencode.jsonc` | `~/.config/opencode/opencode.jsonc` | `$schema`, default `model`, built-in overrides (`title`, `explore`), global `permissions` and `policies`, and the `browse` MCP server |
| `config/opencode/agents` | `~/.config/opencode/agents` | Markdown custom subagents (`worker.md`, `auditor.md`, `motion.md`, `modeler.md`) |
| `config/opencode/commands` | `~/.config/opencode/commands` | Markdown slash commands (`/swarm`, `/swarm-heavy`, `/swarm-cheap`, `/hillclimb`, `/harness-audit`, `/gap`, `/handoff`, etc.) |
| `config/agents/AGENTS.md` | `~/.config/opencode/AGENTS.md` | Explicit OpenCode V2 global instructions instead of relying on the `~/.claude/CLAUDE.md` fallback |

Keep optional local providers in [presets](../../../config/opencode/presets/).
OpenCode V2 reads a user-owned `opencode.json` alongside the managed
`opencode.jsonc`. Leave the local file and the presets directory unlinked.
See [the opt-in steps](../../../README.md#local-muse-glimmer-models-in-opencode-v2).

Keep dotfiles approval gates in the repository-local `.opencode/opencode.jsonc`.
Do not link it into the global configuration.

**Do not link `~/.config/opencode/skills`.** In OpenCode V2 skill precedence,
`~/.config/opencode/skills` outranks `~/.agents/skills` and would shadow the
pinned `agent-skills` catalog.

## Choosing the right OpenCode V2 primitive

| Primitive | Sets model / `#variant`? | Use for |
| --- | --- | --- |
| **Subagent** (`agents/<name>.md`) | Yes | Binding a role to a model, `#variant`, `steps` cap, permissions, and system prompt (Markdown body). Subagents run in the background and inherit the parent session's model unless overridden. |
| **Command** (`commands/<name>.md`) | Yes (highest priority) | Explicit slash triggers (`/swarm`, `/motion`). Set `subagent: true` to run in a background child session without changing the main session's model. |
| **Skill** (`SKILL.md`) | No | Reusable workflow guidance injected into the active agent's context. |

Key V2 rules to remember:

- Keep `opencode.jsonc` minimal; prefer Markdown files for custom agents and
  commands so prompts are easy to read and diff.
- Root `"model"` in `opencode.jsonc` does not retain `#variant`; specify
  `#variant` on agents, commands, or the active session.
- Switching a primary agent does not replace a session's already-selected
  model; use subagents or commands for automatic per-task model routing.
- Project `.opencode/` directories naturally override global
  `~/.config/opencode/` settings without modifying dotfiles.

## Browse MCP integration

OpenCode's `browse` MCP server is configured in
[config/opencode/opencode.jsonc](../../../config/opencode/opencode.jsonc) with
portable paths (`"{env:HOME}/.local/bin/browse"` and `"cwd": "~"`, `pool: true`,
`OPENCODE_BROWSER_RUNTIME: "auto-update"`).

- **Do not pin `browse` in `flake.nix`.** Browse self-updates its CLI/relay to
  stay protocol-compatible with the Chrome Web Store extension.
- **Keep `~/.local/bin/browse`, `~/.local/share/browse/`, and
  `~/.config/browse/` machine-local.** They hold pairing tokens and browser
  state.
- **On a fresh machine:** install the Browse Chrome extension, then run
  `browse install -a none` so the CLI installs and pairs without overwriting
  tracked dotfiles with host-specific `/Users/...` paths.

## Swarming pattern

OpenCode V2 supports fan-out / fan-in swarming natively through the `subagent`
tool:

1. **Parallel background fan-out:** The primary orchestrator decomposes a task
   into independent units and launches multiple `worker` subagent calls in one
   turn. Each call returns a `sessionID` immediately and delivers its result
   back when idle.
2. **Stateful follow-ups:** Pass a child's `sessionID` back to `subagent` to
   iterate inside that worker's existing context.
3. **Nesting:** `experimental.subagent_depth` defaults to `2`. Check the
   parent agent's `subagent` permissions before delegating nested work.
4. **Collision avoidance:**
   - Default to **disjoint file ownership**—give each worker explicit file
     boundaries, then verify and integrate once in the parent.
   - Use OpenCode worktrees (`worktree_create` / `worktree_remove`) when
     workers explore competing implementations or need overlapping edits.
     The `subagent` tool has no `workdir` parameter. Always include the exact
     absolute path returned by `worktree_create` in each worker's prompt.
     Require all file edits to stay inside that worktree and every `shell`
     call to set `workdir` to that path.

## Model choices checkpoint (Dec 27, 2026)

`config/opencode/` is the live source of truth for model routing. Before
changing it, verify available IDs and variants with `/models` or
`tools.opencode.models`.

| Role | Model | OpenCode routing |
| --- | --- | --- |
| Primary coding & orchestration | `google-ai-plan/gemini-4-neon#high` | Neon is the default session model. Select `#high` in the session; `/swarm*` and `/hillclimb` pin it for orchestration. |
| Parallel coding & research | `google-ai-plan/gemini-helium#high` | `worker` default (`steps: 25`). Use `/swarm-cheap` to run workers on `openrouter/deepseek/deepseek-v4.1-flash-1214#high` and preserve subscription quotas. |
| Read-only audits & research | Inherits the session model | `auditor` has no pinned `model:`. It denies `edit` and can launch only `explore` or `auditor` subagents. |
| Senior implementation, synthesis, motion & hillclimbs | `openai/gpt-6.3-astra` | `#high` for `/swarm-heavy` workers and `motion`, `#low` for synthesis, `#medium` for independent review, `#persistent` for bounded `/hillclimb` work. |
| 3D modeling & adversarial critique | `claude-agent/opus#high` | `modeler` subagent and `/redteam` command. |
| Built-in `title` & `explore` | `google-ai-plan/gemini-helium#low`, `google-ai-plan/gemini-helium#medium` | `opencode.jsonc` sets `#low` for `title` and `#medium` for `explore`. |

## Verification

- For skill or doc edits in this checkout: run `pytest tests/test_repository_policy.py`
  to confirm frontmatter, matching directory/name, and relative links.
- When adding or changing `config/opencode/` or its links in `links.py`:
  preview with `./bootstrap.sh link --dry-run`, run `make test-pre`, and after
  an approved `./bootstrap.sh link`, confirm `~/.config/opencode/service.json`
  is untouched and `/reload` picks up the new agents and commands.
