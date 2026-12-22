# Extending the stack

Use `./dotai.py` on Linux, WSL, and macOS, or `python dotai.py` in PowerShell. The `add` and `remove` commands validate and update entries in your user-owned `stack.json`; `add` does not install or start integrations, and `remove` leaves installed artifacts in place unless `--uninstall` is supplied. Modifying an existing manifest writes a private timestamped `stack.json.bak.*` backup before replacement, while repeating an identical `add` leaves the file untouched without creating another backup. Reusing a skill source, MCP or marketplace name, plugin ID, or tool name with `add` replaces that entire manifest entry, so repeat every skill selection or option you want to retain.

Preview with `./dotai.py plan`, then run `./dotai.py apply`. Limit either command to a section such as `--only skills` or `--only mcp` to skip package operations. Invalid additions leave the existing manifest unchanged, so correct the input and retry. On a fresh clone, initialize the default manifest with `./dotai.py validate` before previews if you want to separate first-use initialization from a dry run.

## Language servers

No servers are installed by default. From a project directory, invoke DotAi by its path (use `python path\to\dotai.py` in PowerShell):

```sh
/path/to/dotai.py lsp list
/path/to/dotai.py lsp suggest
/path/to/dotai.py lsp install python typescript --dry-run
/path/to/dotai.py lsp install python typescript
/path/to/dotai.py lsp check
/path/to/dotai.py status --only lsp
```

`list` shows catalog choices and executables found on PATH; detection alone doesn't select anything. `install` saves the requested languages, then installs missing tools. If installation fails, fix the prerequisite and run `apply --only lsp`. Normal `update` maintains selections; use `plan update --only lsp` to preview. Avoid duplicating an existing managed package. Selecting a detected tool opts it into maintenance through the catalog's package manager.

- Python uses ty. To explicitly switch, use `lsp install python --server pyright`. Both can remain installed; OMP may choose Pyright first. Review competing servers in your active profile.
- For JavaScript and TypeScript, run selection from the project with dependencies installed. TypeScript through 6 uses `typescript-language-server` alongside the project's compiler; TypeScript 7 provides native LSP. DotAi does not rewrite project dependencies. Use `--server` to change a saved choice.
- C# uses `csharp-ls` with .NET SDK 11 or newer. `omnisharp` is an alternative; verify the loaded solution before relying on its results.
- HTML, CSS and JSON share an npm package. C# and document validation can require [OMP user settings](configuration.md#optional-language-servers). Keep your npm global prefix writable and on PATH.
- `lsp install lua` selects LuaLS (`lua-language-server`). For `.lua` files, OMP looks for `.luarc.json`, `.luarc.jsonc`, `.luacheckrc`, `.stylua.toml` or `stylua.toml` at the project root.
- Rust Analyzer follows its rustup toolchain. Upgrade the toolchain separately when ready.

`lsp remove python --dry-run` previews removal. Omit `--dry-run` to stop maintenance; binaries, project dependencies and OMP settings remain yours.

### Check a trusted project

`lsp check` is observational. An installed server still needs appropriate project metadata, such as `pyproject.toml` or `tsconfig.json`. OMP can prefer local dependencies, apply profile and project overrides, or discover nested packages only on file access.

Only in trusted projects, run a direct server test against known source locations. For example, with `core.py` defining `twice` on line 1 and `cli.py` importing it then calling it on line 2:

```sh
/path/to/dotai.py lsp test cli.py --line 2 --symbol twice --definition core.py:1 --reference cli.py:2
```

Servers can execute project code. This checks the server, not OMP's final routing. For an OMP preflight, also request `definition` at the call and `references` at the declaration inside OMP. Check the returned files and lines, not just server status. After changing binaries or markers, use the OMP LSP tool's `reload` action with `file: "*"`. Restart OMP if its inherited PATH changed.

## Add a skill source

Adding a declaration does not need Node.js. See [Skills CLI prerequisites](configuration.md#skills-cli-prerequisites) before installing, refreshing or uninstalling a skill.

```sh
./dotai.py add skill owner/repository --skill review
```

Skills default to the `universal` agent target, which installs into `~/.agents/skills/`, the user-level location OMP discovers. Repeat `--skill` to select several skills. DotAi preserves the original selections for installation and infers agent-scoped health-check directories using the skills installer's name normalization: lowercase, replace runs outside `a-z`, `0-9`, `.`, and `_` with `-`, trim leading/trailing dots and hyphens, then cap at 255 characters (falling back to `unnamed-skill` if empty). For example, `--skill ALPHA` checks `~/.agents/skills/alpha/SKILL.md`.

For optional skills that belong only in a particular project, use the [vetted project skills guide](project-skills.md). Its commands run the Skills CLI from the target project and install into local `.agents/skills/`; DotAi's `add skill` and `apply` continue to manage user-global manifest entries.

Use `--check-skill NAME` to override inferred checks when the installed directory differs. Explicit check names are used exactly as provided, without normalization; repeat the option for each expected directory.

If no skills are named (or `--skill '*'` is used), status reports `UNVERIFIED` rather than guessing whether the source installed correctly, and exits nonzero. Specify `--check-skill NAME` for each expected installed skill to make the health check actionable.

For a skill that needs persistent, non-secret OMP child-command defaults, repeat `--omp-env NAME=VALUE`. For example:

```sh
./dotai.py add skill GoogleChrome/modern-web-guidance --skill modern-web-guidance --omp-env DISABLE_TELEMETRY=1
```

This option saves `ompEnvironment` with the skill entry; `apply` applies it automatically before skill installation. Repeat these options when replacing the same source. Only simple literal values are supported; see [skill environment defaults](configuration.md#skill-environment-defaults) for allowed characters, environment precedence, backups, and runtime requirements. Existing users should prefer accepting the complete recommendation through `recommendations apply --only skills`, so the privacy setting travels with the selected skill.

After synchronization, restart OMP so it discovers newly installed skills. With OMP's default `skills.enableSkillCommands` setting, invoke them as `/skill:<name>` commands, for example `/skill:grilling` or `/skill:finalize-branch`; the shorter `/<name>` form is not the registered command syntax.

Normal `apply` runs leave named skills untouched only when their configured-agent files match the GitHub folder tree hash in the skills.sh v3 global lock and its source metadata matches the requested repository. The lock is keyed by skill name, not agent: another agent's independent copy does not prove ownership of the configured target. DotAi checks the entire installed folder, including supporting files and executable modes, rather than trusting a matching name or `SKILL.md` alone. This verifies the local installation, not whether the upstream source has changed.

DotAi reads `$XDG_STATE_HOME/skills/.skill-lock.json` when `XDG_STATE_HOME` is set; otherwise it reads `~/.agents/.skill-lock.json`. Setting XDG changes only the lock location, not the installed skill directory. It does not fall back to a stale home-directory lock when the XDG lock is missing or unreadable.

Public GitHub repository-root spellings such as `owner/repo`, `github:owner/repo`, and `https://github.com/owner/repo` (with an optional `.git` suffix or trailing slash on the URL) are treated as equivalent. Different repositories, hosts, refs, and subpaths are not collapsed together. Refresh avoidance is conservative: non-GitHub sources, ref/subpath selections, missing or invalid hashes, changed content or modes, and copies whose original tree cannot be reconstructed are reconciled rather than attributed to the wrong source. Such sources may be fetched again on each run.

`./dotai.py update` refreshes every declared skill source from its configured repository/ref, even when installed files match the local lock. It uses the skills and agent from your manifest after any approved recommendations, not every skill in the global lock. Refreshing replaces installed copies, including local edits. Use `./dotai.py update --only skills` to skip package updates and recommendation review. Preview with `./dotai.py update --dry-run`, then restart OMP to load refreshed skills.

Sources without named `checkSkills` cannot be confirmed installed and are still reconciled on each run. Naming the expected skills enables source and content verification; it does not override missing or ambiguous ownership evidence.

## Development workflow

`choosing-branch-structure` guides branch selection and verified local commits at coherent milestones. Say “leave changes uncommitted” to opt out. `pragmatic-debugging` helps with unclear failures; `pragmatic-testing` selects checks based on behavior and risk. “Is this branch ready to release?” asks for an assessment. “Get this branch ready to release” asks `finalize-branch` to check the whole branch, correct stale documentation and commit remaining verified work, not publish it. Required independent reviews depend on available, trusted agents and delegation permission. These are instructions, not enforced controls.

For existing stacks, preview `./dotai.py recommendations --only skills`. Review `mathwro/Skills` and `obra/superpowers` together: the former replaces `commit-and-document` with the new lifecycle skills; the latter drops strict `test-driven-development` and `writing-skills` but keeps verification and review feedback guidance. Adopting only one source can leave competing testing instructions or a coverage gap. Keep specialized skill-authoring workflows project-local.

Back up custom work before accepting retirements. Run `./dotai.py recommendations apply --only skills`, then `./dotai.py plan --only skills` and `./dotai.py apply --only skills`. Restart OMP. For customized or untracked sources, compare selections with `stack.example.json` and merge deliberately rather than enforcing all replacements. Old manifests can still refresh the legacy skill. To revert, restore the previous selections and refresh; this fetches current upstream content, not historical copies. Separately review any newly installed skills left behind.

## Adopt curated recommendations

`stack.example.json` contains the maintainer's selections. Interactive `update` offers [published recommendations](configuration.md#routine-maintenance) before refreshing your stack. To compare the current checkout with your manifest and install selections separately:

```sh
./dotai.py recommendations
./dotai.py recommendations apply
./dotai.py plan
./dotai.py apply
```

The preview shows changed package recipes, skill selections, MCP servers and OMP extensions without printing configuration values. Adoption offers all, each or none, backs up your manifest before editing it and records accepted entries in `recommended-baseline.json` and `recommended-skills.json`. It does not install additions. Accepted skill removals retire verified copies immediately.

When a package or OMP extension leaves the baseline, choose **each** to decide separately. Answer `y` to remove its declaration, `n` to postpone, or `k` to keep it as a personal selection. Keeping removes only the recommendation ownership record for this manifest. It leaves installed files and configuration alone and stops repeated retirement prompts. Personal entries are still reconciled by `apply` and `update`. This choice is also available during guided updates.

Use `--only skills` on either recommendation command for skills alone. Local edits are preserved unless you request `--enforce` and approve the proposed replacement. Custom tools, servers and extensions remain yours.

For a previously accepted MCP server, DotAi compares your top-level fields with the last accepted recommendation and the new one. For example, adding personal `headers` to Context7 doesn't stop you accepting `instructions: false`. Review `./dotai.py recommendations`, then use `./dotai.py recommendations apply` and choose `e` to accept individual server updates. Run `./dotai.py apply --only mcp` to reconcile them and restart OMP.

- **Preserved fields** are personal choices, not pending updates. `headers` and `env` are each compared as a whole; their values are not printed.
- **Unresolved conflicts** stay local even when you accept all offered changes. If you and the recommendation changed the same field differently, you can still accept independent fields. Review the conflicting fields manually against `stack.example.json`.
- DotAi merges a customized entry only when it has a tracked baseline and the local and recommended destinations match. You can independently move to the same URL or launch command. A different transport, URL, command, argument list or working directory blocks the merge. An omitted transport matches its default (`http` for a URL, `stdio` for a command). `--enforce` proposes the **entire** recommended entry instead and can remove personal authentication settings from the manifest.
- Aliases for the same connection cannot request opposite instruction policies. DotAi flags conflicting proposals before review. If accepting only some changes would create a conflict, nothing is adopted. Review those aliases together.
- `recommendations apply` records fields you already matched manually on tracked MCP servers, even if there is nothing else to adopt. This alone does not rewrite or back up your manifest. Previews never update history.

Named retirements and retained selections match installed-directory identities from the Skills CLI listing, not its original frontmatter names. Inferred selections use installer normalization; nonempty explicit `--check-skill` directories remain exact and authoritative. A wildcard retirement resolves every installed directory attributed to that source and configured agent, regardless of its health-check selection. Named dry runs preview directory paths without querying the installer; wildcard resolution is deferred until application.

DotAi retires source-proven copies directly inside the configured agent's skill root instead of invoking the installer's removal command, which can affect other agents' canonical copies even with an explicit scope. Independent Pi and universal copies are preserved. Each source's complete deletion set is checked before removing any directory. Shared links, redirected roots, or canonical associations whose independent ownership cannot be proven fail conservatively and require manual resolution. The shared Skills CLI lock is left untouched so other agents' provenance is retained; an absent directory is not considered installed merely because its lock entry remains.

The Skills CLI can include other agents' directories even with `--agent` selected. Post-removal verification ignores entries outside the configured and canonical skill roots; source-specific deletion checks still reject foreign paths. An unrelated Codex skill therefore cannot make a completed universal retirement fail verification.

If listing, directory removal, or verification fails, the manifest and recommendation ownership are restored so retirement remains pending; directories already removed are not restored. Remaining files cannot be reported as a successful retirement even if their source metadata disappears. An installation failure after an accepted addition or migration retains the saved configuration for retry and does not record successful reconciliation.

When replacing [MCP server instructions](configuration.md#mcp-server-instructions) with a skill, follow the [staged migration](configuration.md#upgrading-from-v090). Verify the replacement before accepting the MCP changes.

If installation fails after you’ve disabled server instructions, fix the reported error, retry `./dotai.py apply --only skills` (or `./dotai.py update --only skills` for a refresh), then restart OMP. Keep the same manifest and skill targets. If you need the server guidance back in the meantime, set `instructions` to `true` on the affected servers in `stack.json`, run `./dotai.py apply --only mcp` and restart OMP. Removing the field alone does not restore instructions.

The first run on an existing installation establishes recommendation ownership conservatively from exact matches in the current example. Entries DotAi cannot prove it previously recommended remain user-owned. To review exact recommendations for locally differing sources, run `./dotai.py recommendations apply --only skills --enforce`.

`recommendations apply --only skills --enforce` starts by listing user-owned sources declared in the selected manifest but absent from the current recommendations, including old defaults whose recommendation ownership was never recorded. The cleanup list shows one `owner/repository/skill` per named selection, or just `owner/repository` for wildcard or unspecified selections, rather than a JSON diff. It asks whether to remove those entries and their source-verified installed copies. Answer `y` or `yes` to apply cleanup immediately with a manifest backup; answer anything else, press Enter, or leave input unavailable to preserve them. Preserved sources stay in the manifest for the next `apply`. Undeclared skills and other agents' independent copies remain untouched. Shared or ambiguous copies cannot be removed automatically.

After that choice, DotAi continues to the recommendation preview and acceptance prompt. Cleanup consent and recommendation acceptance are separate: declining the recommendation changes does not undo previously confirmed cleanup. A cleanup failure restores the manifest, leaves ownership unchanged, and stops before recommendation installation; already removed directories are not restored. `recommendations --only skills --enforce` does not prompt: cleanup and the following proposal remain explicitly conditional on cleanup confirmation, without modifying the manifest, state, or installed skills.

Normal `apply` runs do not rewrite existing `stack.json` skill entries. To migrate all legacy skill entries that still target Pi, run:

```sh
./dotai.py fix
```

DotAi shows the affected sources, skill selections, and proposed agent changes, then waits for confirmation. Answer `y` to apply the changes. Use `./dotai.py fix --dry-run` to preview the migration and installation operations without modifying the manifest or machine. The command changes only `"agent": "pi"` skill entries to `"agent": "universal"`, creates a timestamped manifest backup, and leaves the old Pi-installed files in place.

After the migration, future `./dotai.py apply` runs use `~/.agents/skills/`. `apply` alone intentionally does not change an existing manifest's agent selections.

## Add a remote MCP server

`add mcp` accepts `--instructions false` or `--instructions true` for remote and stdio servers. For example, to keep Context7 tools available without its server instruction block:

```sh
./dotai.py add mcp context7 --url https://mcp.context7.com/mcp --instructions false
./dotai.py plan --only mcp
./dotai.py apply --only mcp
```

Repeat existing headers and options when replacing a declaration. Omit `--instructions` to leave the provider's policy unmanaged, not to reset it. Restart OMP after applying. This setting does not remove tool descriptions or override harness or project rules. It does not change other servers: if you opt out for only one documentation provider, the other may still supply instructions.

```sh
./dotai.py add mcp example --url https://example.com/mcp
```

SSE transport is also supported:

```sh
./dotai.py add mcp example --url https://example.com/sse --transport sse
```

Add repeatable HTTP headers with `--header NAME=VALUE`. For secrets, use the environment-variable name as the value:

```sh
./dotai.py add mcp context7 \
  --url https://mcp.context7.com/mcp \
  --header CONTEXT7_API_KEY=CONTEXT7_API_KEY

export CONTEXT7_API_KEY="your-key"
./dotai.py apply
```

PowerShell uses the same environment-variable reference:

```powershell
$env:CONTEXT7_API_KEY = "your-key"
python dotai.py apply
```

OMP resolves a header value as an environment-variable name first and uses a literal value only when that variable is absent. Do not expand the secret in the command or pass the key itself: that would write the credential into `stack.json`. Ensure referenced variables are defined before starting OMP.

## Add a local stdio MCP server

```sh
./dotai.py add mcp local-tools \
  --command npx \
  --arg=-y \
  --arg=@scope/server \
  --env API_TOKEN=LOCAL_API_TOKEN \
  --env LOG_LEVEL=warning
```

Use repeatable `--env NAME=VALUE` options to define the environment passed to the stdio server. Values may be environment-variable references, secret commands supported by OMP, or non-sensitive literals.

Define referenced variables in the environment where OMP starts; adding a reference to the manifest does not define the variable. Keep credential values out of command arguments and version control.

`--header` is valid only with `--url`; `--arg`, `--env`, and `--cwd` are valid only with `--command`. Both `--header` and `--env` are repeatable, reject duplicate names, and preserve values containing additional `=` characters. Use `--cwd PATH` to set a stdio server's working directory, and `--timeout SECONDS` (non-negative integer) on either stdio or remote HTTP/SSE servers. In `stack.json`, omitting `type` defaults to `http` when `url` is set and `stdio` when `command` is set.

## Add an OMP marketplace and plugin

```sh
./dotai.py add marketplace team owner/marketplace
./dotai.py add plugin review@team --scope user
```

Plugin IDs match `[A-Za-z0-9_.-]+@[A-Za-z0-9_.-]+`, and plugin scope can be `user` or `project`.

`status` and `doctor` check marketplace registration and the plugin's selected user or project registry. Missing, malformed, or unreadable registries, including invalid UTF-8, are unhealthy rather than successful installations. Extension health independently requires both global registration and an available source file; registering a path alone does not make the extension healthy.

## Add a command-line tool

```sh
./dotai.py add tool Example \
  --check "example --version" \
  --install "windows=scoop install example" \
  --install "macos=brew install example" \
  --install "linux=curl -fsSL https://example.com/install.sh | sh"
```

Add repeatable `--update PLATFORM=COMMAND` options when the tool has a separate update operation, and repeatable `--configure PLATFORM=COMMAND` options for post-install/update configuration commands. Platform keys are `windows`, `wsl`, `ubuntu`, `arch`, `macos`, `linux`, `unix`, and `default`.

Use `--minimum-version VERSION` (`major.minor` or `major.minor.patch`) to enforce a minimum installed version check, and `--update-group dependency` for supporting tools that should be installed when missing but updated only by `./dotai.py update --include-dependencies`.

For more complex entries, edit the local `stack.json` directly and run the runtime validator; [`stack.schema.json`](../stack.schema.json) also describes the format for editors:

```sh
./dotai.py validate
```

## Remove an integration

Use `remove` to delete a declared entry from `stack.json` with a private timestamped backup. Missing identifiers (or ambiguous GitHub skill-source shorthands) exit with code `2` without writing files or creating backups. Preview any removal with `--dry-run`:

```sh
./dotai.py remove skill owner/repository --dry-run
./dotai.py remove skill owner/repository
./dotai.py remove mcp example
./dotai.py remove plugin review@team
./dotai.py remove marketplace team
./dotai.py remove tool Example
```

`remove skill` matches an exact `source` first and falls back to an equivalent normalized GitHub repository root (`owner/repo`, `github:owner/repo`, or `https://github.com/owner/repo[.git]`) only when a single manifest entry matches unambiguously. Removing a repository-recommended skill preserves that local removal as a user modification during ordinary `recommendations apply --only skills`; pass `--enforce` if you later want to re-adopt the baseline recommendation. If a skill declared `ompEnvironment`, removing the manifest entry alone updates `~/.omp/agent/.env` on the next `apply` or `update` (or immediately when `--uninstall` is used).

Add `--uninstall` on skills, MCP servers, plugins, or marketplaces to clean up the managed machine integration at the same time:

```sh
./dotai.py remove skill owner/repository --uninstall
./dotai.py remove mcp example --uninstall
./dotai.py remove plugin review@team --uninstall
./dotai.py remove marketplace team --uninstall
```

- `remove skill --uninstall` retires source-proven skill directories in the entry's configured agent root using the same shared-link safety checks as recommendation retirement, and rebuilds `~/.omp/agent/.env` from the remaining skills' `ompEnvironment` declarations.
- `remove mcp --uninstall` removes the named server only from the configured MCP target file's `mcpServers` object (after creating a private timestamped backup), preserving unrelated target servers, top-level keys, and external provider configs (`.cursor/mcp.json`, `.claude/mcp.json`, etc.).
- `remove plugin --uninstall` uninstalls the plugin from its declared `user` or `project` OMP scope when registered, and `remove marketplace --uninstall` removes the OMP marketplace registration when present.
- If `--uninstall` fails, DotAi restores `stack.json` from its backup and exits `1`; already removed skill directories are not restored, so rerun `apply` or `remove` after resolving the failure.
- `remove tool` is manifest-only: `--uninstall` is refused with exit code `2` so shared system binaries (`curl`, `node`, `uv`, `gh`, etc.) are never uninstalled automatically. Use your platform package manager directly if you also want to uninstall the binary.

### Adopt GitHub CLI

New manifests include GitHub CLI. Existing installations can select it with `./dotai.py recommendations apply`, then run `./dotai.py apply --target "GitHub CLI"`.

On Ubuntu and Ubuntu-based WSL, installation and updates use the [GitHub CLI APT repository](https://github.com/cli/cli/blob/trunk/docs/install_linux.md). DotAi verifies the public keyring bundled with this checkout before changing `/etc/apt/keyrings/githubcli-archive-keyring.gpg` or `/etc/apt/sources.list.d/github-cli.list`. It then refreshes APT metadata and installs or upgrades `gh`, including when the existing binary came from the distribution. Other sources are not changed.

After a [reviewed key rotation](development.md#github-cli-apt-keyring), run `./dotai.py update` and accept the release and any GitHub CLI recipe changes. If you already have the new release and recipe, `./dotai.py update --target "GitHub CLI"` refreshes just that tool and its system keyring. A normal `apply` skips already installed tools.

Windows uses Scoop and macOS uses Homebrew. Updates propagate package-manager failures rather than falling back to an installation that could hide the failure. Arch uses `pacman -S --needed` against the existing package database; keep normal full-system updates under your own control.

The `gh --version` health check verifies binary availability, not authentication or repository permissions. Authenticate separately with `gh auth login` when needed; DotAi does not change GitHub credentials, run `gh auth setup-git`, or install `gh-stack` or other extensions.
