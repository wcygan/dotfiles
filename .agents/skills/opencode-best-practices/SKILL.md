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
| `config/opencode/opencode.jsonc` | `~/.config/opencode/opencode.jsonc` | `$schema`, default `model`, built-in overrides (`title`, `explore`), global `permissions` |
| `config/opencode/agents` | `~/.config/opencode/agents` | Markdown custom subagents (`worker.md`, `motion.md`, `modeler.md`, etc.) |
| `config/opencode/commands` | `~/.config/opencode/commands` | Markdown slash commands (`/swarm`, `/motion`, etc.) |
| `config/agents/AGENTS.md` | `~/.config/opencode/AGENTS.md` | Explicit OpenCode V2 global instructions instead of relying on the `~/.claude/CLAUDE.md` fallback |

**Do not link `~/.config/opencode/skills`.** In OpenCode V2 skill precedence,
`~/.config/opencode/skills` outranks `~/.agents/skills` and would shadow the
pinned `agent-skills` catalog.

## Choosing the right OpenCode V2 primitive

| Primitive | Sets model / `#variant`? | Use for |
| --- | --- | --- |
| **Subagent** (`agents/<name>.md`) | Yes | Binding a role to a model, `#variant`, `steps` cap, permissions, and system prompt (Markdown body). Subagents use their own model and always run in the background. |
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
3. **Nesting:** `experimental.subagent_depth` defaults to `2` (`explore` cannot
   spawn subagents; `general` and custom subagents can when permitted).
4. **Collision avoidance:**
   - Default to **disjoint file ownership**—give each worker explicit file
     boundaries, then verify and integrate once in the parent.
   - Use OpenCode worktrees (`worktree_create` / `worktree_remove`) when
     workers explore competing implementations or need overlapping edits.

## Model choices checkpoint (Dec 26, 2026)

Model choices are fluid and will evolve as newer models ship. Before applying
or updating config, re-verify available IDs and variants with `/models` or
`tools.opencode.models`.

| Scenario / Role | Model family | Reference ID & variants (Dec 26, 2026) | Recommended OpenCode wiring |
| --- | --- | --- | --- |
| Primary coding & orchestration | Gemini 4 Neon | `google-ai-plan/gemini-4-neon` (`low`, `medium`, `high`, `xhigh`) | Default session `model`; `/swarm` command orchestrator (`#high`) |
| Parallel code/research swarms | DeepSeek V4.1 Flash | `openrouter/deepseek/deepseek-v4.1-flash-1214#high` (higher throughput) or `opencode/deepseek-v4.1-flash-free#high` ($0) | `worker` subagent (`mode: subagent`, bounded `steps`) |
| Motion graphics & visual design | GPT-6.3 Astra | `openai/gpt-6.3-astra#high` (or `openai/gpt-6.3-astra-fast`) | `motion` subagent (`mode: subagent`) or `/motion` command (`subagent: true`) |
| 3D modeling, geometry & texturing | Claude Opus 5.6 | `claude-agent/opus#high` | `modeler` subagent (`mode: subagent`) or session switch for long interactive work |
| Built-in `title` & `explore` | Fast Gemini | `google-ai-plan/gemini-4-hydrogen#low`, `google-ai-plan/gemini-helium#medium` | Built-in agent overrides in `opencode.jsonc` |

## Verification

- For skill or doc edits in this checkout: run `pytest tests/test_repository_policy.py`
  to confirm frontmatter, matching directory/name, and relative links.
- When adding or changing `config/opencode/` or its links in `links.py`:
  preview with `./bootstrap.sh link --dry-run`, run `make test-pre`, and after
  an approved `./bootstrap.sh link`, confirm `~/.config/opencode/service.json`
  is untouched and `/reload` picks up the new agents and commands.
