---
description: Cross-model adversarial critique in a fresh read-only background session (Claude Opus 5.6)
agent: explore
model: claude-agent/opus#high
subagent: true
---

Red-team the following plan, design, or change from a fresh, skeptical perspective. Do not edit files.

Target:
$ARGUMENTS

Current repository status:
!`git status --short`

1. Identify the strongest assumptions this approach depends on and try to break them with concrete counterexamples or failure scenarios.
2. Check for edge cases, race conditions, migration/idempotency traps, and simpler alternatives that meet the same goal.
3. Report findings in severity order with exact file/line references and what evidence or change would resolve each risk.
