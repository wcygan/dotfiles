---
description: Run parallel background research without cluttering the main session
agent: auditor
model: google-ai-plan/gemini-4-neon#high
subagent: true
---

Research the following question thoroughly in the background. Do not modify repository files.

Question:
$ARGUMENTS

1. If the question spans multiple codebase areas or external sources, fan out parallel `explore` or `auditor` subagents to gather evidence concurrently.
2. Prefer primary sources (actual files, official docs, CLI output) over assumptions.
3. Return a concise synthesis: direct answer, supporting evidence with exact file paths or URLs, key tradeoffs, and what remains uncertain.
