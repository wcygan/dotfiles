---
description: Neon defines a measurable objective and delegates autonomous iteration to GPT-6.3 Astra Persistent
model: google-ai-plan/gemini-4-neon#high
---

Turn this task into a clearly defined hillclimb and delegate sustained autonomous execution to a single GPT-6.3 Astra Persistent specialist:

$ARGUMENTS

1. **Define the measurable objective.** Inspect the relevant files first and establish:
   - Exact scope and constraints (what may change and what must stay intact).
   - A concrete, runnable verification check or quantitative metric (test suite, benchmark, latency/size target, or pass/fail criteria).
   - Clear stopping conditions so the worker knows when the goal is genuinely met.
2. **Delegate to Astra Persistent.** Launch a single `general` subagent with `model: "openai/gpt-6.3-astra#persistent"`. Include the objective, constraints, files, exact verification command, and these instructions in its brief:
   - Measure the baseline, then run at most 10 iteration cycles. Stop early when the objective is met, after 3 consecutive non-improving attempts, or if blocked.
   - Do not weaken, skip, or modify existing verification tests, linters, or benchmark harnesses to satisfy the metric unless the user explicitly authorizes it.
   - Report the baseline and final metric, exact files changed, commands run, and why you stopped.
3. **Audit as Neon.** Review the full diff independently for scope drift, over-engineering, or shortcuts. Verify that test, check, and benchmark definitions were not loosened or bypassed before re-running verification yourself. Report the verified outcome and any remaining gap.
