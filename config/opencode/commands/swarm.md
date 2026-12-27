---
description: Decompose a task with Neon and fan out across parallel Helium workers with Astra escalation and review
model: google-ai-plan/gemini-4-neon#high
---

Decompose this task into independent, well-scoped subtasks and orchestrate parallel subagents:

$ARGUMENTS

1. **Plan and delegate early.** Inspect the relevant files first so each subtask has accurate context, explicit acceptance criteria, and clear boundaries. Keep orchestration focused on planning, integration, and verification.
2. **Enforce disjoint ownership.** Assign disjoint files or directories to each worker so no two workers edit the same file. If workers need competing attempts or overlapping edits, create isolated worktrees with `worktree_create` first.
   - `subagent` starts in the parent checkout and has no `workdir` parameter. When using worktrees, you must include the exact absolute worktree directory returned by `worktree_create` in each worker's prompt. Tell the worker to use only absolute paths inside that directory for all file reads and edits, and to set `workdir` to that directory on every `shell` call.
   - For worktree runs, check `git status --short` in the main checkout before launch and after each worker finishes to verify it stays clean. Preserve any pre-existing changes and stop on unexpected changes before integrating.
3. **Route by difficulty and subscription:**
   - Default parallel workers: launch `worker` subagents (`google-ai-plan/gemini-helium#high`) in parallel with compact, self-contained contracts (goal, owned files, acceptance criteria, and required evidence).
   - Hardest slice or two-strike escalation: route thorny implementation/debugging—or any slice that fails twice on Helium—to `worker` with `model: "openai/gpt-6.3-astra#high"`.
   - Synthesis (when combining multi-worker research or conflicting findings): delegate consolidation to `general` with `model: "openai/gpt-6.3-astra#low"`.
   - Honor any explicit model or provider override requested in `$ARGUMENTS` (e.g., DeepSeek on OpenRouter, Astra-only, or Helium-only). Never silently fall back to paid API models.
4. **Verify independently.** Inspect the resulting changes, resolve integration seams, run the relevant verification checks, and for non-trivial changes have a different model review the diff (e.g., `openai/gpt-6.3-astra#medium` reviewing Gemini changes, or review Astra's changes yourself as Neon).
