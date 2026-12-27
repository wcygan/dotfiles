---
description: Pit 2-3 competing approaches against each other in isolated worktrees with parallel workers
model: google-ai-plan/gemini-4-neon#high
---

Run a tournament of competing implementations for this task:

$ARGUMENTS

1. Inspect the relevant code and define concrete, fair evaluation criteria (tests, latency/size, simplicity, or maintainability).
2. Propose 2–3 genuinely distinct designs rather than minor variations.
3. Create one isolated worktree per approach with `worktree_create` and launch parallel `worker` subagents—one per worktree—with complete, self-contained instructions.
4. Once all workers finish, evaluate every worktree against the same criteria, present a concise side-by-side comparison with a clear recommendation, and wait for approval before integrating the winner or removing worktrees with uncommitted changes.
