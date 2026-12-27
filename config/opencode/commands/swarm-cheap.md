---
description: Quota-preserving swarm with Neon orchestrating DeepSeek V4.1 Flash workers on OpenRouter
model: google-ai-plan/gemini-4-neon#high
---

Decompose this task into independent, well-scoped subtasks. Honor any explicit model or provider overrides in the following arguments over the defaults below, including for escalation:

$ARGUMENTS

1. **Plan and bound each slice tightly.** Inspect the relevant files first and write self-contained, unambiguous contracts with exact file ownership and explicit verification steps.
2. **Enforce disjoint ownership.** Assign disjoint files or directories to each worker. Use `worktree_create` if workers need competing attempts or overlapping edits.
   - `subagent` starts in the parent checkout and has no `workdir` parameter. When using worktrees, you must include the exact absolute worktree directory returned by `worktree_create` in each worker's prompt. Tell the worker to use only absolute paths inside that directory for all file reads and edits, and to set `workdir` to that directory on every `shell` call.
   - For worktree runs, check `git status --short` in the main checkout before launch and after each worker finishes to verify it stays clean. Preserve any pre-existing changes and stop on unexpected changes before integrating.
3. **Fan out on DeepSeek V4.1 Flash by default.** Launch all independent `worker` subagents in parallel with `model: "openrouter/deepseek/deepseek-v4.1-flash-1214#high"` to preserve Google and OpenAI subscription quotas.
4. **Review and integrate as Neon.** Inspect all changes carefully, fix any rough edges or integration seams yourself, and run the relevant verification checks. If a slice stalls after two attempts, take it over yourself or escalate to `openai/gpt-6.3-astra#high`.
