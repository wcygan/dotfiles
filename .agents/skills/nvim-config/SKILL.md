---
name: nvim-config
description: Change Neovim options, keymaps, autocmds, language support and lazy.nvim plugin configuration in this checkout.
---

# Which module controls the behavior?

Follow [init.lua](../../../config/nvim/init.lua) into
[lua/config](../../../config/nvim/lua/config/). Keep options, keymaps and
autocmds in their existing modules. Leader keys must be set before mappings
load. Plugin specifications live in [lua/plugins](../../../config/nvim/lua/plugins/).
Check installed plugins and existing mappings before adding a dependency.
The [reference](REFERENCE.md) illustrates alternatives to compare with the
actual setup.

Use `:verbose set NAME?` or `:verbose map KEYS` to see which file last
set a value. Check the relevant buffer, mode and filetype. An LSP command
can exist while no server is attached to the buffer.

Setup links `init.lua` and `lua/` and seeds a local `lazy-lock.json`
only when missing. Plugin changes in a running editor update the local copy.
Keep the tracked lock unchanged unless the user authorizes an update.

For an offline syntax check, run from the repository root, substituting the
changed path in the example.

```sh
nvim --headless -u NONE -i NONE -n -l /dev/stdin <<'LUA'
assert(loadfile("config/nvim/init.lua"))
LUA
```

For a behavior check, use an already provisioned editor or an isolated
fixture. [Plugin bootstrap](../../../config/nvim/lua/config/lazy.lua) can
clone missing dependencies. Keep unrelated installs, syncs and lock updates
out of validation. Distinguish parsed Lua from observed editor behavior.
