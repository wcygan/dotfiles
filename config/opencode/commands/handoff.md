---
description: Generate a clean, copy-ready continuation prompt for a fresh session or different model
subagent: false
---

Produce a concise, self-contained handoff prompt so a fresh session (or a different model) can continue this work immediately without re-reading this conversation. Do not edit files.

Additional focus or target model (optional):
$ARGUMENTS

Current branch and status:
!`git status --short --branch`

Recent commits:
!`git log -3 --oneline`

Working tree summary:
!`git diff --stat`

Write a single copy-ready continuation prompt containing only verified facts and omitting secrets or conversational noise:
- **Objective & acceptance criteria:** What we are trying to achieve and how we will know it is done.
- **Decisions & constraints:** Settled choices, explicit non-goals, and approval boundaries still in effect.
- **Current state:** Exact branch, modified/untracked files, key functions or line references, and any open PRs or worktrees.
- **Verified vs. unverified:** Checks already run with exact outcomes, and what still has not been verified.
- **Blockers & exact next step:** What to inspect or do first when resuming.
