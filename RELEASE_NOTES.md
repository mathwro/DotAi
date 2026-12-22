# v0.11.1

## Optional Lua support (#61)

Run `./dotai.py lsp install lua` (`python dotai.py lsp install lua` on Windows) to install LuaLS. Normal `update` runs maintain it after you opt in. No migration is required.

For project detection, OMP looks for `.luarc.json`, `.luarc.jsonc`, `.luacheckrc`, `.stylua.toml` or `stylua.toml`.
