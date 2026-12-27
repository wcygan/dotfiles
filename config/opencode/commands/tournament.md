---
description: Pit 2-3 competing approaches against each other in isolated worktrees with parallel workers
model: google-ai-plan/gemini-4-neon#high
---

Run a tournament of competing implementations for this task:

$ARGUMENTS

1. Inspect the relevant code and define concrete, fair evaluation criteria (tests, latency/size, simplicity, or maintainability).
2. Propose 2–3 genuinely distinct designs rather than minor variations.
3. Create one isolated worktree per approach with `worktree_create` and launch parallel `worker` subagents—one per worktree—with complete, self-contained instructions.
   - `subagent` starts in the parent checkout and has no `workdir` parameter. You must include the exact absolute worktree directory returned by `worktree_create` in each worker's prompt. Tell the worker to use only absolute paths inside that directory for all file reads and edits, and to set `workdir` to that directory on every `shell` call.
   - Run `git status --short` in the main checkout before launch and after each worker finishes to verify it stays clean. Preserve any pre-existing changes and stop on unexpected changes before integrating.
4. Once all workers finish, evaluate every worktree against the same criteria, present a concise side-by-side comparison with a clear recommendation, and wait for approval before integrating the winner or removing worktrees with uncommitted changes.
