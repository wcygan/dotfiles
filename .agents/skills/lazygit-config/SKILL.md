---
name: lazygit-config
description: Diagnose lazygit settings, pager behavior, custom commands, keybindings and delta integration in this checkout.
---

# Which layer owns the diff?

Compare the ordinary Git diff with what lazygit displays. Use
`lazygit --print-config-dir` to locate the active directory and inspect
any explicit overrides. Check `git config --show-origin --get core.pager`
and the relevant pager settings in [Git config](../../../config/git/config.shared).
For delta, confirm the executable is available to the process running
lazygit. Check the installed version before using [examples](REFERENCE.md)
or the [upstream configuration guide](https://github.com/jesseduffield/lazygit/blob/master/docs/Config.md).

This checkout currently has no managed lazygit config. For a persistent
lazygit change, use `config/lazygit/` and the managed inventory in
[links.py](../../../src/dotfiles_setup/links.py). Preserve any existing
user file. Follow the setup guide for platform checks and link approval.
For Git-wide behavior change the owning Git setting instead.

Test a representative diff in a disposable repository. Compare staged and
unstaged views and check that keyboard shortcuts work in the intended panel.
A valid YAML file alone cannot show which pager ran.
