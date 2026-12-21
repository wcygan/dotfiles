---
name: starship-config
description: Change Starship prompt formatting, modules, presets and latency in this checkout.
---

# What should the prompt show here?

Check `STARSHIP_CONFIG` and the active link against
[config/starship.toml](../../../config/starship.toml). If the prompt never
appears, inspect [Fish initialization](../../../config/fish/conf.d/30-starship.fish)
before changing the format. A configured module can also be missing from
the top-level format or disabled by its detection rules.

Use the [reference](REFERENCE.md) and [presets](templates/) for individual
patterns. Preserve custom modules and unrelated formatting. Keep expensive
commands out of the prompt when a built-in module provides the same signal.

From the checkout, run
`bash .agents/skills/starship-config/scripts/test-config.sh config/starship.toml`.
Render the prompt with `STARSHIP_CONFIG="$PWD/config/starship.toml" starship prompt`.
Pass the same absolute config path when comparing a repository with a plain
directory. For a latency issue compare `starship timings` in the same
directory before and after. Check narrow terminals and missing optional
tools when they affect what a person sees.
