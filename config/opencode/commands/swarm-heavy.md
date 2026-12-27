---
description: Heavyweight swarm with Neon orchestrating all GPT-6.3 Astra High workers
model: google-ai-plan/gemini-4-neon#high
---

Decompose this task into independent, high-difficulty subtasks. Honor any explicit model or provider overrides in the following arguments over the defaults below:

$ARGUMENTS

1. **Plan and constrain tightly.** Inspect the relevant files first and define exact file ownership, invariants, and acceptance criteria so workers stay on scope without over-engineering or drifting.
2. **Enforce disjoint ownership.** Assign disjoint files or directories to each worker. If workers need competing attempts or overlapping edits, create isolated worktrees with `worktree_create` first.
   - `subagent` starts in the parent checkout and has no `workdir` parameter. When using worktrees, you must include the exact absolute worktree directory returned by `worktree_create` in each worker's prompt. Tell the worker to use only absolute paths inside that directory for all file reads and edits, and to set `workdir` to that directory on every `shell` call.
   - For worktree runs, check `git status --short` in the main checkout before launch and after each worker finishes to verify it stays clean. Preserve any pre-existing changes and stop on unexpected changes before integrating.
3. **Fan out on Astra High by default.** Launch all independent `worker` subagents in parallel with `model: "openai/gpt-6.3-astra#high"` and compact, self-contained contracts (goal, owned files, acceptance criteria, and required checks). After two failed attempts on a slice, stop delegating it and reassess or take it over yourself.
4. **Review and integrate as Neon.** Inspect every worker's diff closely for omitted details or scope drift, resolve integration seams yourself, and run the relevant verification checks.
