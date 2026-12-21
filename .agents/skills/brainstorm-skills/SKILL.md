---
name: brainstorm-skills
description: Identify recurring dotfiles tasks worth turning into local skills, or improve an existing project guide.
---

# What keeps needing an explanation?

Look for a recurring decision in setup failures, code review, tests or
the runbook. If the right answer is deterministic, consider fixing the
default or adding a test. If the agent needs judgment, check whether
an existing skill can teach it with one example.

Keep checkout-specific knowledge under `.agents/skills/<name>/SKILL.md`.
For a portable capability or an old global command, follow
[agent-skills-integration](../agent-skills-integration/SKILL.md) to the
catalog owner. Keep one source for each decision.

For ideas, rank the useful candidates by the mistakes or effort they
would prevent. For implementation, give the skill a matching directory
and frontmatter name, a description that distinguishes it from its
neighbors, and a way to verify the result. Link existing references
instead of copying them. Make it usable by opening the file directly.

Try a natural request and a near miss. Check relative links, run the
focused tests and follow the repository validation matrix.
