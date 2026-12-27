---
description: Fresh-context subtraction audit to find removable code and unnecessary complexity
agent: explore
model: google-ai-plan/gemini-4-neon#high
subagent: true
---

Run a focused subtraction pass and identify what can be removed, merged, or simplified while preserving required behavior. Do not edit files.

Scope:
$ARGUMENTS

Changed files:
!`git diff --stat`

1. Inspect the target files (or the current working tree diff if no scope was given).
2. Look for dead code, redundant wrappers, premature abstractions, duplicated logic, and over-complicated control flow.
3. List concrete simplification candidates in impact order with exact file and line references, what gets deleted, and how to verify behavior stays intact.
