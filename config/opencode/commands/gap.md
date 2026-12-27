---
description: Audit conversation history and git state for forgotten requests, unfinished edits, and missing checks
subagent: false
---

Audit the current conversation against actual repository state to find anything requested, implied, or promised that is still incomplete or unverified. Do not edit files.

Focus (optional):
$ARGUMENTS

Current git status:
!`git status --short`

Unstaged diff summary:
!`git diff --stat`

Staged diff summary:
!`git diff --cached --stat`

1. Reconcile every user request, follow-up correction, constraint, and acceptance criterion from this conversation against the actual files and commands already run.
2. Check for:
   - Unaddressed requirements or partial implementations.
   - Missing or unrun verification checks, or claims not backed by actual output.
   - Edge cases, error handling, documentation, or cleanup items mentioned earlier and dropped.
   - Unintended or leftover changes in the working tree.
3. Report only concrete gaps in priority order with exact file/line references and the narrowest next action to close each gap. If nothing is missing, reply simply: `No gaps found.`
