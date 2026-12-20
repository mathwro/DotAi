# v0.11.0

## Optional language servers (#59)

DotAi can now manage language servers for 17 languages. **No migration is required.** Existing stacks stay unchanged, and no servers are installed by default.

- Run `./dotai.py lsp list` to see available servers, or `lsp suggest` from a project directory for recommendations.
- Preview a selection with `./dotai.py lsp install python typescript --dry-run`. Remove `--dry-run` to save and install it. Normal `update` runs maintain your selections.
- Use `lsp check` for read-only project checks and `lsp test` to verify definitions and cross-file references in trusted projects.
- `lsp remove python` stops managing Python without deleting tools or OMP settings.

On Windows, use `python dotai.py` instead of `./dotai.py`. See the [language server guide](https://github.com/mathwro/DotAi/blob/v0.11.0/docs/extending.md#language-servers) for prerequisites and examples.
