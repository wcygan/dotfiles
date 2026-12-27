---
description: Decompose a task and fan out across parallel DeepSeek workers
model: google-ai-plan/gemini-4-neon#high
---

Decompose this task into independent, well-scoped subtasks and orchestrate parallel `worker` subagents:

$ARGUMENTS

1. Inspect the relevant files first so each subtask has accurate context and clear boundaries.
2. Assign disjoint file or directory ownership to each worker so no two workers edit the same file. If workers need competing attempts or overlapping edits, create isolated worktrees with `worktree_create` first.
3. Launch all independent `worker` subagents in parallel with complete, self-contained prompts (goal, exact files they own, constraints, and what to report back).
4. Once workers finish, inspect their changes, resolve any integration seams yourself, and run the relevant verification checks.
