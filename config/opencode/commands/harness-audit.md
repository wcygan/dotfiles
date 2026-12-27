---
description: Fresh-context subtractive audit of agent instructions, permissions, hooks, and subagent guardrails
agent: auditor
subagent: true
---

Run a read-only, model-agnostic audit of this repository's (or global) agent harness configuration—instructions, permissions, commands, agents, skills, and automation guardrails. Do not edit files.

Scope (optional — defaults to the current repository and any referenced harness configs):
$ARGUMENTS

Repository status:
!`git status --short`

1. **Locate the harness surface:** Inspect active instruction files (`AGENTS.md`, `CLAUDE.md`, nested overrides), config files (`opencode.json*`, `.opencode/**`, `.claude/**`), custom commands, subagent definitions, hooks, and relevant CI/check scripts.
2. **Audit for bloat and drift:**
   - Flag codebase tours, obvious conventions, lint rules, or deploy runbooks living in always-loaded instruction files that should be cut or moved to on-demand skills/docs.
   - Spot duplicated, contradictory, or stale rules (including deprecated config fields or unused commands/agents).
3. **Audit reversibility and safety boundaries:**
   - Identify high-impact or irreversible rules enforced only in prose that should be deterministic hooks, permission rules, or CI checks.
   - Flag over-broad allowlists, skip-permission defaults, unsafe shell interpolation in templates, or completion checks that fail open (e.g., tests the agent can silently weaken).
4. **Audit subagent and long-run hygiene:**
   - Check whether critical constraints propagate to subagents/worktrees, whether retry/review loops have explicit bounds (protect useful loop bounds from being stripped), and whether commands leak unnecessary context or shadow built-ins.
5. **Report actionable findings in priority order:** For each item include exact file/line references, why it matters, and a concrete subtraction or tightening fix.
