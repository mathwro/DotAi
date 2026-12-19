# v0.8.0

Preview changes with `plan`, make your machine match your stack with `apply`, then check the result with `status`. You can now review changes to the curated stack separately from updating the tools you already use.

## Breaking changes and migration

**`apply` replaces `install` and `sync`.** Update any scripts that use the old commands or recommendation flags. Your existing `stack.json` is preserved.

| Previously | Use instead |
| --- | --- |
| `install` | `apply` |
| `sync` | `apply --only extensions --only skills --only plugins --only mcp` to keep skipping packages |
| `install --recommended` | `recommendations apply`, then `apply` |
| `update --recommended` | `recommendations apply`, then `update` |
| `sync --recommended-skills` | `recommendations apply --only skills`, then `apply --only skills` |

To adopt the new installer recipes after pulling this release, run the following commands. In Windows PowerShell, use `python dotai.py` instead of `./dotai.py`.

```sh
./dotai.py recommendations apply  # Review and select changes to your manifest
./dotai.py plan                   # Preview setup or repairs
./dotai.py apply                  # Install missing tools and synchronize integrations
./dotai.py status                 # Check your stack
```

Personal additions and local edits are preserved by default. Accepting a skill removal also removes verified installed copies during review. To refresh existing tools, preview with `./dotai.py plan update` before running `./dotai.py update`.

## Easier previews and safer targeting

- `plan` works even before you create `stack.json`. It shows proposed steps and blockers without installing anything or writing configuration.
- Running DotAi with no arguments now shows quick-start examples and commands grouped by purpose.
- If a target name matches multiple sections, DotAi asks you to narrow it with `--only` instead of acting on both. Targeted MCP changes also preserve unrelated servers that share a command but use different working directories.

## Installer and update safeguards

- **Windows and macOS:** Scoop setup no longer changes your persistent PowerShell execution policy. Scoop and Homebrew setup reject failed or empty installer downloads.
- **Ubuntu and Ubuntu-based WSL:** DotAi verifies the bundled GitHub CLI signing keyring before changing APT configuration.
- **Linux and WSL:** DotAi compares two official copies of the OMP installer, checks the uv installer against its published SHA-256 digest, and downloads RTK and its checksum from the same release.
- **Package updates:** Failed Scoop, Homebrew and Graphify upgrades now report the original error instead of retrying as a fresh installation.
