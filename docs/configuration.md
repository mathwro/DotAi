# Configuration

## Local stack configuration

`stack.example.json` is the version-controlled baseline for new users. Commands that need the default manifest initialize a missing `stack.json` once from that example, including on a first-use `--dry-run`. `plan` and the read-only `recommendations` preview read the example in memory instead. `version`, `platform`, and help do not need a manifest.

The generated `stack.json` is ignored by Git. Pulling repository updates therefore cannot replace personal tools, skills, plugins, MCP servers, or credential references. Changes to `stack.example.json` affect new configurations automatically; existing users can opt into full baseline changes (`packages`, `skills`, `mcp.servers`, and `ompExtensions`) with `./dotai.py recommendations apply`, or review skills alone with `./dotai.py recommendations --only skills`.

To recreate the defaults, first back up your local `stack.json`, then remove it and run:

```sh
./dotai.py validate
```

For a separate manifest, use `./dotai.py --manifest path/to/new-stack.json init`. Normal commands never initialize or overwrite an explicitly selected custom path, and `init` also refuses to overwrite an existing file.

`validate` checks required sections and supported package, skill, plugin, and MCP entry shapes before they can be applied, including valid HTTP(S) server URLs and port numbers. The same validation runs before initializing a manifest or saving changes from `add`, `remove`, recommended skill synchronization, skill migration, or routing configuration. Invalid additions or removals (for example, an MCP URL with an invalid port, a malformed `plugin@marketplace` ID, an empty tool check command, or a missing `remove` target) exit with code `2` without changing the existing manifest or creating backups; correct the input and retry. User-owned extra fields and credential references remain untouched, and unconfigured routing remains `null` when saved. See [`stack.schema.json`](../stack.schema.json) for the declarative format.

After `update`, the summary shows installed packages, observed version changes, unchanged versions, skipped dependencies and refreshed skill sources within the selected scope. If either version is unknown, DotAi reports a check rather than guessing whether the version changed. A skill refresh means the installer succeeded, not that upstream files changed. If part of the update fails, successful results remain visible alongside retry hints. `--dry-run` and `plan update` show proposed actions instead.

## Planning changes

Run `./dotai.py plan` to preview `apply` (initial setup or repair). Use `plan update` to preview core updates and skill refreshes. Use `--only` and `--target` as for the operation being previewed. For special options such as `--include-dependencies` or `--force`, use the operation's own `--dry-run`.

### Moving from earlier releases

| Previous command | Current command |
| --- | --- |
| `install` | `apply` |
| `sync` | `apply --only extensions --only skills --only plugins --only mcp` |
| `sync --update-skills` | `apply --only skills --update-skills` for skills alone |
| `install --recommended` | `recommendations apply`, then `apply` |
| `update --recommended` | `recommendations apply`, then `update` |
| `sync --recommended-skills` | `recommendations apply --only skills`, then `apply --only skills` |

`apply` installs missing tools, addresses minimum versions and runs declared configuration steps. `update` also checks for new versions. A preview uses your current manifest; it cannot predict future release or recommendation choices. Use `recommendations` to preview the local checkout's recommendations without a prompt.

Each `[RUN]` is one proposed command, extension registration batch, skill environment change or MCP server edit. The count excludes optional recommendations and routing. A check or refresh may find nothing new. An unscoped plan shows routing health separately; routing is never applied by these commands. A blocked MCP configuration prevents all writes to that file.

`plan` does not initialize a manifest, save state, perform a DotAi release check or run installation commands. It runs the manifest's package checks and reads relevant OMP settings, so use trusted manifests with read-only checks. An explicitly selected missing custom manifest is an error. Exit `0` means the preview completed, even with pending steps; `1` means reconciliation found a blocker, and `2` means invalid input. Use `status` to check current health.

## Routine maintenance

Run `./dotai.py update` (`python dotai.py update` in PowerShell). When both input and output are terminals, a full update:

1. Checks for a published DotAi release unless `DOTAI_NO_UPDATE_CHECK=1`. If you accept, DotAi fast-forwards to the exact release and restarts the same command. Declining or being offline leaves you on your current version.
2. Offers recommendations from your checked-out release. Review all, each or none. Adoption backs up `stack.json` and preserves local differences. Accepted skill retirements take effect immediately. Cancelling review stops before stack updates; an already completed DotAi upgrade stays installed.
3. Refreshes the resulting stack and checks integrations. Installed dependencies are skipped unless you add `--include-dependencies`. OMP routing remains separate.

Use `update --stack-only` to skip both offers. Scoped updates (`--only` or `--target`), non-interactive runs and `update --dry-run` skip them too. `plan update` remains a local preview.

**Release channel.** New installations clone `stable`, which advances only after publication. Existing clean `main` checkouts can also fast-forward to a later release without switching branches. Once `stable` is available, users on an older CLI can run `git fetch origin --tags` and `git switch stable` from a clean official clone to opt in. Keep `main` for development if you want unreleased changes. Explicit `recommendations` commands, first-use initialization and previews use the files in your checkout.

Self-update requires a clean `stable` or `main` checkout with the official GitHub origin. DotAi does not stash, reset, change branches or merge divergent history. A failed accepted upgrade stops the run; resolve the Git issue or use `update --stack-only`. Guided review requires the current commit to match its release tag and be part of the locally fetched `origin/stable` history. A modified checkout, source archive or development branch can still refresh its declared stack.

## MCP server instructions

[Recommendation review](extending.md#adopt-curated-recommendations) can offer an instruction policy for a tracked server while keeping personal headers. `status` counts available recommendations separately from preserved MCP customizations and unresolved conflicts. A conflict calls for review, not a failed installation.

`recommendations` and `plan` show `instructions=true` or `instructions=false` only for additions or policy changes. Removing the field stops managing the policy; it does not reset the installed setting.

DotAi combines compatible timeout and instruction requirements for the same connection. For example, declaring `instructions: false` on one alias and `timeout: 30` on another can yield one provider with both settings. A later duplicate cannot satisfy a timeout or policy ignored by OMP. For this precedence check, URLs are literal (including trailing slashes), omitted headers differ from `{}`, and omitted stdio arguments differ from `[]`.

New stacks pair `documentation-research` with `instructions: false` on Context7 and Microsoft Learn. The skill starts from repository evidence, then uses Context7 for version-sensitive third-party questions or Learn for Microsoft products. Tool descriptions remain visible and higher-priority rules can still require lookups.

For an existing stack, follow the [staged migration](#upgrading-from-v090). A combined `apply` or `update` can disable server instructions even if the replacement skill fails to install. To restore server guidance, explicitly set `instructions` to `true` and reconcile. Removing the field alone stops management without changing the installed value.

For HTTP, SSE and stdio servers, `mcp.servers.<name>.instructions` controls whether OMP includes that server's own instructions in the prompt. Set it to the JSON boolean `false` to keep the tools without the instruction block, or `true` to require instructions explicitly. Omit the field to leave the provider's choice alone. [OMP defaults to including instructions](https://github.com/can1357/oh-my-pi/blob/main/docs/mcp-config.md#supported-server-fields) when its setting is absent. DotAi checks an explicit policy against an actual boolean, not a string or number.

For a new server, use `./dotai.py add mcp docs --url https://example.com/mcp --instructions false`. For an existing customized server, edit just `instructions` in `stack.json` to retain other declared options; `add` replaces the whole manifest entry. Preview with `./dotai.py plan --only mcp`, then run `./dotai.py apply --only mcp` and start a new OMP session. This setting does not override higher-priority harness or project instructions.

Equivalent requirements can share a provider. OMP uses the first enabled definition of an equivalent connection, so adding another alias with the opposite policy is not a workaround. Resolve conflicting declarations, disabled servers or ambiguous aliases before retrying. A scoped operation cannot take over a healthy alias used by an unselected requirement. Apply compatible changes together with `--only mcp`. DotAi keeps unrelated headers, environment references and authentication settings when updating a matching provider.

## Configuration safety

DotAi updates configuration conservatively:

- Unmanaged MCP servers and top-level settings are preserved.
- Existing manifest and MCP files receive private timestamped backups before a managed change, including `add` mutations that modify `stack.json`; unchanged additions create no redundant backup.
- Global MCP checks use `mcpServers` in `~/.omp/agent/mcp.json` and its compatibility sibling `.mcp.json`, in that order. The first definition of a name wins. An enabled alias with extra authentication fields can satisfy multiple equivalent requirements. For another profile or agent directory, set `mcp.target` to its `mcp.json`; DotAi does not infer the active profile. A custom filename is checked on its own.
- Project files (including this checkout) and other tools' home configurations no longer count. If a server now appears missing, preview `./dotai.py plan --only mcp`, then run `./dotai.py apply --only mcp`. DotAi does not import credentials from those files; declare any required references explicitly.
- Required stdio `cwd`, server `timeout`, and enabled state participate in health matching. Reconciliation prefers exact managed names, then matching working directories when distinguishing stdio instances with the same command and arguments. An enabled target alias can be reconciled without dropping its unrelated settings, but cannot be overwritten for another requirement after it has been selected. Ambiguous write candidates require manual resolution.
- Discovery retains each entry's file and section. DotAi writes only the target file's `mcpServers` container; entries in `servers`, `mcp`, or other provider files remain untouched. A drifting provider entry without a writable target match requires manual resolution rather than overwriting a same-named unrelated target server.
- Malformed argument lists on unrelated stdio entries do not match managed servers or prevent reconciliation; those entries remain unchanged, including during dry runs.
- If a managed server name in the target file contains a non-object entry, reconciliation replaces that entry after backing up the original file; unrelated servers and top-level settings are retained.
- OMP reads overrides from the primary `mcp.json`, even when writing `.mcp.json`. `disabledServers` wins over `enabledServers`, which can override `enabled: false` or a `platforms` restriction. Use `win32` for Windows, `darwin` for macOS and `linux` for Ubuntu, WSL and Arch. An empty list excludes all platforms; OMP ignores a list with unknown names.
- If a matching provider is suppressed and no active match exists, `apply` reports `DRIFT` rather than enabling or duplicating it. DotAi also rejects repairs that would hide a previously healthy requirement behind a higher-priority connection, including requirements outside `--target`.
- MCP status confirms configured provider entries, not network reachability or successful server startup.
- Repeated synchronization is idempotent and does not create another backup when nothing changes.
- `apply` and `update` report MCP configuration errors as failures and exit nonzero without overwriting invalid JSON.
- MCP targets must be readable UTF-8 JSON objects. When present, `mcpServers` must be an object and `disabledServers` and `enabledServers` must be arrays of server-name strings. Invalid targets fail before writes or backups, including dry runs. A non-object managed entry can still be replaced.
- When targeting `.mcp.json`, DotAi reads each override list in `mcp.json` independently, ignoring non-array lists and non-string names. An unreadable or invalid primary JSON file blocks compatibility writes. When targeting `mcp.json`, malformed compatibility files are ignored.
- Repairing a timeout or other setting on a force-enabled server preserves its stored `enabled: false`. Removing the override disables it again.
- Required header and environment references participate in MCP health. Writable target aliases can be corrected while preserving extra references; drifting external-only entries require manual resolution.
- Managed `ompExtensions` are appended to OMP's global extension list; unrelated user extensions are retained.
- Skill health is agent-scoped. A skill found only in a Codex plugin cache is reported as `INACTIVE` until installed for the configured OMP skill target.
- Normal `apply` runs avoid skill fetches only with matching source metadata and a matching GitHub folder tree hash for the configured agent's installed files; the name-only global lock cannot establish ownership of another agent's independent copy. Missing or uncertain provenance triggers a refresh, not a silent skip. `update` always refreshes declared skill sources: a local lock match does not prove upstream freshness.
- The skills.sh lock is read from `$XDG_STATE_HOME/skills/.skill-lock.json` when set, otherwise from `~/.agents/.skill-lock.json`. Installed universal skills remain in `~/.agents/skills/`; DotAi adds no separate ownership database. See [skill refresh behavior and limits](extending.md#add-a-skill-source).
- Baseline recommendation synchronization (`recommendations apply`) tracks accepted baseline snapshots in `recommended-baseline.json` and `recommended-skills.json`, preserves user-added custom tools, custom MCP servers, custom extensions, and locally modified entries by default, backs up `stack.json` with private `0600` permissions on POSIX, and removes installed skill files only for accepted retirements. With `recommendations apply --enforce`, locally differing baseline entries are proposed for update to the exact `stack.example.json` recipes while custom user entries remain preserved. On `recommendations apply --only skills --enforce`, an initial cleanup prompt can explicitly remove user-owned skill sources outside the recommendations; declining preserves them and skips their installation for that run before recommendation review continues.
- Release checks on `apply` and unscoped `status` reuse successful results in `$DOTAI_STATE_DIR/release-check.json` (or the platform default state directory) for 24 hours. `version` checks fresh, dry runs do not write the cache, and `DOTAI_NO_UPDATE_CHECK=1` (or `true`) disables checks. `status` distinguishes an unavailable check from a current release. It also shows actionable recommendations from the **local checkout** and the last successful full `update` for this manifest and platform. Partial updates and `apply` do not reset that date. Available updates and unavailable maintenance information do not affect health. Run `./dotai.py update` (`python dotai.py update` on Windows) to review updates.
- After manifest initialization, dry runs do not modify existing files or managed machine state.
- Repeatable `--only` and `--target IDENTIFIER` options restrict `plan`, `apply`, `update`, and `status` to selected sections (`packages`, `extensions`, `skills`, `plugins`, `mcp`, `lsp`, plus `routing` on `status`) or unambiguous declared components (package name, skill source/repository shorthand/named skill, plugin ID or marketplace name, MCP server name, OMP extension path, language or language server ID).
- Each target must match exactly one active section. If a package and an MCP server are both named `tools`, use `apply --only mcp --target tools` to select just the server. Unknown or ambiguous targets exit with code `2` before any selected component runs.
- Partial skill reconciliation preserves existing managed `ompEnvironment` defaults from unselected skills. Partial MCP reconciliation leaves other declared server names and their healthy aliases intact, even when two workspaces use the same command. Scoped `status` reflects only the selected scope.

Backups retain the previous complete file, including any literal credentials already present. Newly created backups are private to the current user on POSIX, but DotAi does not delete historical backups: after rotating a credential, review and remove old `mcp.json.bak.*`, `.env.bak.*`, and `stack.json.bak.*` copies yourself (`./dotai.py doctor` shows a non-failing `INACTIVE` count when backup files accumulate alongside those targets). Custom manifest names and backup paths inside other Git repositories need their own ignore rules; keep credentials as environment or secret-manager references rather than literals.

Manifest and reconciliation-state writes use temporary files before replacement. A failed copy, write, or replacement preserves the original file and removes newly created incomplete backup or temporary files; a completed backup remains available. An existing backup with the same timestamp is never overwritten. State files are updated individually, not as a multi-file transaction.

## Linux installer verification

On Ubuntu, Arch and WSL, the baseline follows stable releases without pinning application versions:

- **OMP:** DotAi runs the `omp.sh/install` script only if it matches `scripts/install.sh` from the official GitHub repository byte for byte. The installer then verifies OMP's signed release manifest and binary. Updates use `omp update`.
- **uv:** DotAi downloads `uv-installer.sh` for GitHub's latest stable release and checks its SHA-256 against that release's asset metadata before running it. Updates use `uv self update` with `--include-dependencies` on the DotAi command.
- **[Optional RTK](#optional-rtk):** Install and update resolve the latest GitHub release once and fetch both `checksums.txt` and the Linux archive (`x86_64-unknown-linux-musl` or `aarch64-unknown-linux-gnu`) from that tag. DotAi checks the archive's SHA-256 before extraction or replacement. Updates skip the download when the installed version is current or newer.

These checks trust the upstream publishers and GitHub. If a download or verification fails, the affected installer stops; retry after any release rollout or GitHub API rate limit clears. No GitHub login is needed. Review baseline changes with `./dotai.py recommendations` before adopting them; optional recipes are separate.

## Skills CLI prerequisites

Installing, refreshing or listing skills for cleanup runs `skills@latest`. It requires **Node.js 22.20.0 or newer** and a working `npx` from npm, even without Modern Web Guidance. Check `node --version` and `npx --version` in the shell that launches DotAi. `./dotai.py doctor` checks both whenever skills are declared. An ordinary `apply` skips the installer check if all skill sources are already verified and current. Previews do not run the installer or require its runtime.

DotAi uses Scoop's `nodejs-lts` on Windows, Homebrew's `node` on macOS, and `nodejs` plus `npm` on Arch, Ubuntu and WSL. Distribution versions vary: Ubuntu 24.04 ships Node 18. If your package source is too old, use your existing version manager or a [supported Node.js installation](https://nodejs.org/en/download) before applying. DotAi does not add another package repository or replace an existing runtime automatically. Normal updates skip present dependencies; `--include-dependencies` requests an update from the configured source, not a guarantee of a compatible version.

`doctor` checks Node.js and npx on each distinct installer PATH, including source-specific `ompEnvironment.PATH` settings. A failed prerequisite blocks sources using that PATH, not other runtimes or unrelated integrations. Once the runtime is available, repeat the failed command with the original manifest and scope. For a missed initial install, use `./dotai.py apply --only skills`.

### Installer privacy and security assessments

DotAi passes `--no-telemetry` to Skills CLI installs and refreshes, including for existing manifests. This disables CLI usage reporting, not network access. Downloads and optional security assessments can still send public source and skill identifiers. To suppress ordinary assessment requests too, set `DISABLE_TELEMETRY=1` or `DO_NOT_TRACK=1` in the environment running DotAi. DotAi respects inherited opt-outs and does not force assessments. Modern Web Guidance's separate runtime opt-out also applies to its installer.

Assessments are advisory. Automatic confirmation does not block flagged installations, and normal output may hide warnings. A successful install is not a security verdict or proof the downloaded revision was assessed. Review the source and its executable helpers before trusting a new skill.

## Upgrading from v0.9.0

Updating DotAi does not replace `stack.json`. Some behavior changes even if you decline every recommendation:

- Managed Skills CLI installs and refreshes opt out of usage telemetry. Downloads and eligible security assessments can still send repository and skill identifiers. Keep Modern Web Guidance’s separate runtime opt-out.
- Skill operations now check for Node.js 22.20.0 or newer and working `npx`. Normal updates do not upgrade an existing dependency automatically.
- Global MCP checks no longer count another tool’s home configuration, project-only entries or shadowed connections. Review newly missing servers before applying. DotAi does not import credentials from those files.

### Check Hide Secrets before updating

Back up `stack.json`, OMP settings, MCP configuration and any edited skill copies. Check the Oh My Pi `configure` step in `stack.json`. OMP 19.4.2 and newer reject `omp config set secrets.enabled true`. **Choosing `n` (none) still refreshes the stack**, including that command, and can overwrite edited skills.

- **Guided upgrade with the tracked v0.9.0 recipe:** Run `./dotai.py update` in a terminal and accept the DotAi release upgrade. At the restarted command’s curated review, choose `e` (each). Accept only the Oh My Pi update and postpone all other changes. If you cannot confirm the replacement, press Ctrl+C during guided review to stop before refresh. The DotAi upgrade stays installed.
- **Customized or untracked recipe, or review may be skipped:** [Correct the recipe manually](#omp-hide-secrets) before running `update`. If you already chose Ctrl+C, you can instead run `./dotai.py recommendations apply`, choose `e` and accept only the Oh My Pi update if offered. Preserve deliberate `auto`, `off` or unmanaged choices.

If the old command already failed, OMP may already have upgraded. [Repair and verify just Oh My Pi](#omp-hide-secrets) before continuing. Do not retry the unchanged stack.

### Migrate in stages

Once your checkout has the new release, run `./dotai.py recommendations`. Check the proposed skill removals and compare customized or untracked entries with `stack.example.json` yourself. No pending change does not mean every default matches. Avoid `--enforce` for a routine upgrade.

1. **Adopt the skills first.** Run `./dotai.py recommendations apply --only skills`. Review [both workflow skill sources](extending.md#development-workflow) together. Accepting retirements can remove verified skill copies immediately.
2. **Verify the replacement.** In `stack.json`, confirm `documentation-research` appears in both `skills` and `checkSkills` for `mathwro/Skills`. A general skills check can pass with the old selection. Run these commands in order, stopping on failure:

   ```sh
   ./dotai.py plan --only skills
   ./dotai.py apply --only skills
   ./dotai.py status --only skills
   ./dotai.py status --only skills --target documentation-research
   ```

   The last command checks the whole matching source. If the selection is absent or the target does not report `OK` for `mathwro/Skills`, leave the MCP changes pending.
3. **Review the remaining changes.** Run `./dotai.py recommendations apply` and choose `e` (each). Accept the Context7 and Microsoft Learn changes if you want their tools without provider instructions. Decide separately whether to [keep RTK or turn off rewriting](#optional-rtk). Removing declarations does not uninstall RTK or unregister its extension.
4. **Apply and check.** Run `./dotai.py plan`, review the proposed commands, then run `./dotai.py apply`. Restart OMP, check `./dotai.py status` and repeat the plan. Investigate unexpected writes; postponed recommendations can still appear.

### Roll back the migration

Restore the selections from **before the first review**, preserving later personal edits and the [compatible Hide Secrets recipe](#omp-hide-secrets) for your installed OMP. Preview the forced refresh, then run it if the listed sources are correct:

```sh
./dotai.py apply --only skills --update-skills --dry-run
./dotai.py apply --only skills --update-skills
```

This fetches current upstream content, not historical versions. Restore saved copies afterward if you need exact versions. Refreshing does not remove undeclared skills. Check for `finalize-branch` alongside `commit-and-document` and `pragmatic-testing` alongside `test-driven-development`. Before removing a leftover, verify its source, agent and path. Leave shared, independently installed or uncertain copies untouched.

Omitting `instructions` does not undo an installed MCP setting. Restore the previous values from your MCP backup or [explicitly enable server instructions](#mcp-server-instructions) and reconcile. Review [RTK registration](#optional-rtk) and binaries separately. Restart OMP and run `./dotai.py status`.

## Optional language servers

`lsp` is an optional map from language to catalog server ID, for example `"lsp": {"python": "ty"}`. An absent or empty map installs nothing. Use [the language-server commands](extending.md#language-servers) to choose servers. Normal stack updates follow the saved choices, not changes to the recommended server. Standalone recipes must include `lsp` in `managedSections` to manage them.

System prerequisites and standalone binaries on Windows use Scoop. Language-specific packages use their ecosystem tools across platforms, including npm, uv, the .NET CLI, Go and rustup. In WSL install Linux runtimes and expose their Linux tool directories on PATH. Ensure OMP inherits the same PATH as your shell, including the npm global bin directory and, where applicable, `~/.local/bin`, `~/.dotnet/tools` and `~/go/bin`.

Selecting a server with required overrides also authorizes DotAi to add missing fields to the active user `lsp.json` (normally `~/.omp/agent/lsp.json`). It backs up existing files before replacement. Conflicting fields, explicit disabling and unreadable overrides block changes. Merge these manually; convert YAML to JSON if needed. Project configuration is never rewritten. To undo, remove the selection, then restore just the added fields from backup, preserving subsequent edits. Reload all LSP configuration in OMP or restart after PATH changes.

## Optional RTK

New stacks rely on OMP's native shell output handling. RTK can shorten verbose output, but automatic rewriting adds overhead and may omit details such as diff lines or passing test names. RTK can also keep local command history and recall data.

**Opt in:** With OMP installed, back up `stack.json` and copy the `RTK` package object from [stack.rtk.json](../stack.rtk.json) into `packages` once. For the CLI alone, omit its `configure` field. For automatic rewriting, keep `configure` and append the supplied path to `ompExtensions` without replacing other entries. Keep curl available on Linux. Do not replace your entire manifest with this recipe.

Leave `managedSections` out of your main manifest. A standalone recipe can list the sections it manages (`packages`, `extensions`, `skills`, `plugins`, `mcp`, `lsp`) once each, with at least one selected. `plan`, `apply`, `update` and `status` stay within that scope; `--only` and `--target` can only narrow it. Standalone recipes skip DotAi release notices during `apply` and guided offers during `update`. Use your full manifest for DotAi upgrades and recommendation review.

The RTK recipe manages only packages and extensions, so its empty skill list cannot clear OMP privacy settings. Preview it with `./dotai.py --manifest stack.rtk.json plan`. Running `./dotai.py --manifest stack.rtk.json apply --only packages --only extensions` enables automatic rewriting without adding RTK to your main manifest. Use the same manifest for subsequent updates. `--only packages` alone still initializes Pi; omit `configure` for CLI-only use.

After copying the package into your main manifest:

```sh
./dotai.py validate
./dotai.py plan --target RTK
./dotai.py apply --target RTK
```

For automatic rewriting, also run `./dotai.py apply --only extensions`, restart OMP, then check `./dotai.py status --only extensions`. For CLI-only use, explicitly prefix commands such as `rtk git status`. Optional recipes are not refreshed by baseline recommendations; compare the linked recipe when upgrading.

**Existing installations:** Pulling does not disable RTK. In `./dotai.py recommendations apply`, choose `e` for individual review. Answer `k` for both the RTK package and its extension to keep them as personal selections without repeated removal prompts. Answer `n` to postpone or `y` for both to remove the declarations. For CLI-only use, keep the package, remove its `configure` field and remove the extension declaration. Customized or untracked entries may not be offered; review them manually.

**Turning off rewriting requires a separate step.** Removing declarations does not unregister an existing extension. Back up the global OMP configuration and Pi source. Remove only `~/.pi/agent/extensions/rtk.ts` (or its expanded equivalent) from OMP's global `extensions` list, preserving other entries. Restart OMP and check `omp config get extensions --json`. Leave independent Pi use, the binary and history alone unless you separately choose to remove them. To restore, reinstate the saved selections and Pi source, then repeat the relevant apply steps above. Reinitialization generates the current extension, not necessarily the old bytes.

## Managed OMP extensions

The optional RTK integration configures RTK 0.43 or newer through `rtk init -g --agent pi`. This creates `~/.pi/agent/extensions/rtk.ts`, which DotAi appends to OMP's global extensions without removing user-configured entries. Status verifies both registration and source availability.

The optional recipe declares RTK's `minimumVersion` as `0.43`. Package checks compare the command's reported `major.minor[.patch]` version from stdout or stderr; an older installed binary is upgraded, while a missing binary is installed. Status does not silently accept an unsupported or unparseable RTK. Other packages may declare the same optional constraint.

For packages with `updateGroup: "dependency"`, normal `update` leaves a present binary unchanged unless `--include-dependencies` is supplied, even when its version is below `minimumVersion` or cannot be parsed. This opt-in takes precedence over minimum-version upgrades during updates; missing dependencies are still installed. A skipped dependency with an unresolved minimum-version check remains unhealthy and causes reconciliation verification to fail. `apply` still upgrades present packages below their minimum, and normal updates still upgrade core packages.

When a package operation requires a missing Scoop or Homebrew installation, interactive `apply` and `update` runs ask once for confirmation (`[y/N]`). Dry runs preview the installation without prompting. DotAi checks the download before running the upstream installer, keeps Homebrew setup interactive, and verifies the manager with `--version` afterward. Declining, running without a terminal, or a failed installation skips dependent packages and reports a failure.

On Windows, DotAi uses a process-only PowerShell execution policy for setup. It does not change user or machine policy. If Scoop is found but cannot run, check `scoop --version` and your organization's PowerShell policy before retrying. DotAi refreshes the machine and user `PATH` so newly installed shims are visible to later commands, preserving inherited entries without accumulating duplicate registry paths.

The Pi extension is independent of RTK's optional Codex integration.

### OMP Hide Secrets

The recommended recipe sets `secrets.enabled` to `on` during installation and updates. This requires [OMP 19.4.2](https://github.com/can1357/oh-my-pi/blob/v19.4.2/packages/coding-agent/src/secrets/settings.ts) or newer. `on` adds scanning for environment secrets, configured secrets and credential patterns to `auto`'s pasted and saved secret protection. `off` disables protection. This redacts supported content sent to model providers; it does not sandbox tools, extensions or MCP servers.

OMP can migrate a saved boolean, but its CLI expects a mode when setting it. For a legacy recipe, change the `true` argument to `on` and add `"minimumVersion": "19.4.2"` to the Oh My Pi package, preserving any higher minimum and unrelated customizations. Alternatively, [adopt the recommended package](#check-hide-secrets-before-updating). With this minimum, `apply` requests an update for an older or unparseable installed version before configuration.

```sh
./dotai.py plan --target "Oh My Pi"
./dotai.py apply --target "Oh My Pi"
./dotai.py doctor
```

Check the Oh My Pi package and Hide Secrets results; `doctor` also checks the rest of the stack. It compares the effective mode in the current OMP context with the last recognized array-form `omp config set secrets.enabled MODE` step for this platform, including `--json`. Shell strings and wrappers are not parsed. Without a recognized step there is no privacy diagnostic; check manually with `omp config get secrets.enabled --json` if needed.

A legacy recipe or mismatched mode reports `DRIFT`; an unreadable or unsupported setting reports `FAIL`. Check for project or environment overrides if the effective mode differs.

## Optional Graphify

The recommended stack installs the Graphify CLI, but does not install its Pi skill or generate project graphs automatically. Invoke `graphify extract . --code-only` in a project only when you want a graph; it writes `graphify-out/` there.

Existing `stack.json` files are user-owned and are not updated automatically. If your Graphify package still has a `configure` command that runs `graphify install --platform pi`, adopt the updated baseline recipe with `./dotai.py recommendations apply --enforce` (preview first with `recommendations --enforce`) before your next `apply` or `update`. To retire the previously installed broad Pi skill, run `graphify pi uninstall` yourself. These steps leave the CLI available for explicit use.

## Skill environment defaults

Skill entries may declare `ompEnvironment`, an object of environment defaults for OMP child commands. Names must match `[A-Za-z_][A-Za-z0-9_]*`; values must be nonempty strings containing only letters, digits, `_`, `.`, `/`, `:`, or `-`. These are literal, non-secret settings, not shell expressions or credential storage.

During `apply` and `update`, DotAi reconciles these defaults before installing skills, including when an installed skill needs no refresh. It also supplies them to the installer process. The persistent defaults live in a DotAi-managed block in `~/.omp/agent/.env`; unrelated content is preserved, existing files receive private timestamped backups before changes, and unchanged runs create no backup. Dry runs preview without writing. Conflicting declarations fail rather than choosing a source silently.

The recommended `modern-web-guidance` entry sets `DISABLE_TELEMETRY=1`. This disables its default-on search-query and usage telemetry for commands launched by a restarted OMP session. OMP preserves nonempty inherited environment variables: remove a contrary shell export such as `DISABLE_TELEMETRY=0` rather than expecting this default to override it. Direct CLI use outside OMP requires the same opt-out in that process's environment. The managed block is rebuilt from the active manifest; removing a declaration removes it from that block on the next reconciliation, without changing unrelated dotenv content.

When a scoped run (`--only` / `--target`) reconciles only a subset of declared skills, DotAi leaves existing managed defaults from other skills intact and applies active declarations. A later full `apply` rebuilds the block exactly from the manifest.

Keep the generated DotAi block last in the file. Reconciliation refuses malformed, duplicated, nonterminal, or symlinked managed files instead of rewriting ambiguous user content; resolve the reported conflict before retrying.

Modern Web Guidance requires Node.js 22 or newer and invokes its npm CLI at runtime; the skill installation alone does not establish that runtime requirement. Update an older Node installation explicitly using the platform's supported installation method; normal DotAi updates skip present dependency tools unless `--include-dependencies` is supplied. No experimental API opt-ins or Chrome Extensions skill are enabled by this recommendation.

## Doctor diagnostics

`./dotai.py doctor` runs every read-only `status` check and adds secret-safe prerequisite diagnostics:

- **Config target and package manager:** verifies the nearest existing ancestor of `mcp.target` is writable and checks the platform package manager (`scoop`, `brew`, `apt-get`, or `pacman` when applicable).
- **Interactive shell `PATH`:** on Linux, WSL, and macOS, reports `DRIFT` when `~/.local/bin` contains installed binaries (such as `rtk` or `uv`) while absent from the caller's shell `PATH`, warning that tools installed there are invisible outside DotAi.
- **Skill runtime and inherited environment conflicts:** checks `node --version` is 22.0 or newer when `modern-web-guidance` is declared (`FAIL` if missing or older), and reports `DRIFT` naming any declared `ompEnvironment` variable whose non-empty inherited shell value overrides `~/.omp/agent/.env` (without displaying environment values).
- **MCP environment readiness and backup hygiene:** checks boolean presence in the caller's environment for uppercase environment-variable references declared in MCP `headers` or `env` (without inspecting or logging secret values, and ignoring non-sensitive literals such as `LOG_LEVEL=warning`), and notes retained `*.bak.*` counts alongside `mcp.target`, `~/.omp/agent/.env`, and `stack.json` as non-failing `INACTIVE` reminders.

## Configure OMP provider routing

**Optional, post-authentication setup:** run the routing commands only after installing the stack, opening OMP for the first time, and authenticating at least one supported provider. DotAi does not perform provider login.

Routing is never enabled automatically by `apply` or `update`. Until it is configured, `status` and `doctor` display a non-failing `INACTIVE` hint with the preview command; they do not inspect credentials or change OMP configuration.

1. Run `./dotai.py apply` (or `python dotai.py apply` on Windows).
2. Run `omp` to open OMP for the first time.
3. Inside OMP, use `/login` to authenticate GitHub Copilot, OpenAI Codex, Anthropic, or any combination of them, then return to your shell. See [OMP's provider authentication guide](https://github.com/can1357/oh-my-pi/blob/main/packages/ai/README.md#oauth-providers) for supported login flows. Authentication belongs to OMP, not to `stack.json`.
4. Only after those prerequisites, preview the detected providers, resolved roles, changed routing-intent fields, and pending OMP setting names (without dumping configuration values):

   ```sh
   ./dotai.py configure omp-routing --dry-run
   ```

5. If both Anthropic and OpenAI Codex are authenticated, choose the interactive primary when prompted or pass `--primary anthropic` or `--primary openai-codex`. Use the same flag while previewing and applying when a non-interactive shell cannot prompt.
6. Apply the routing only if you want DotAi to manage it:

   ```sh
   ./dotai.py configure omp-routing
   ```

In PowerShell, substitute `python dotai.py` for `./dotai.py`; `omp` is the same command on all supported platforms.

The `default` and `slow` interactive roles prefer the selected premium primary, then the other available premium provider, then Copilot. The `task` and `smol` worker roles prefer Copilot, then Anthropic, then Codex. When no premium provider is available, Copilot serves as the primary.

The tracked `routing-recommendations.json` selects the first available model in each role's ordered list. Recommendations refreshed on December 3, 2026:

| Provider | `default` | `task` | `smol` | `slow` |
| --- | --- | --- | --- | --- |
| GitHub Copilot | GPT-6.2 Sol | GPT-6.2 Sol | GPT-6 Luna | GPT-6.2 Astra, high effort |
| OpenAI Codex | GPT-6.2 Sol | GPT-6.2 Sol | GPT-6 Luna | GPT-6.2 Astra, high effort |
| Anthropic | Claude Opus 5.5 | Claude Sonnet 5.5 | Claude Haiku 5.5 | Claude Fable 5.2, high effort |

[GPT-6.2 Astra and Sol](https://openai.com/index/introducing-gpt-6-2-astra-sol/) lead `slow`, `default`, and `task` on Copilot and Codex: GPT-6.2 Sol matches GPT-6.1 Sol's per-token pricing at higher capability, while GPT-6.2 Astra leads demanding reasoning at lower rates than GPT-6 Astra. [Claude Fable 5.2](https://www.anthropic.com/claude-fable-and-mythos-5-2) leads Anthropic `slow` ahead of [Opus 5.5](https://www.anthropic.com/claude-opus-5-5), which remains the Anthropic `default` recommendation; [Sonnet 5.5](https://www.anthropic.com/claude-sonnet-5-5) remains the worker recommendation. [Haiku 5.5](https://www.anthropic.com/claude-haiku-5-5) leads Anthropic `smol`, with Haiku 4.5 retained for restricted availability. These are curated role choices, not runtime price comparisons.

Copilot and Codex `task` retain the Sol recommendations ahead of GPT-6.1 Terra (`github-copilot/gpt-6.1-terra` and `openai-codex/gpt-6.1-terra`), which precedes GPT-5.6 Terra. Terra targets well-scoped coding at lower token rates; adding a fallback does not reduce normal costs while Sol is selected. Copilot `smol` retains `github-copilot/claude-haiku-5.5` immediately after GPT-6 Luna. Haiku's higher pricing tier begins above 100k input tokens, versus Luna's 272k threshold, so Luna remains first pending workload-specific comparisons. See [Copilot pricing](https://docs.github.com/en/copilot/reference/copilot-billing/models-and-pricing).

Codex omits `gpt-5.4-mini`, which [retired for ChatGPT-sign-in Codex on August 31](https://learn.chatgpt.com/docs/models#deprecated-codex-models); API-key access is unaffected.

Older recommendations remain fallbacks for staged rollouts or restricted subscriptions; unavailable models are omitted. Exact IDs follow OMP's [model catalog](https://github.com/can1357/oh-my-pi/blob/main/packages/catalog/src/models.json) and live `omp models --json` output, not display names (Anthropic uses `claude-opus-5-5` and `claude-sonnet-5-5`). After pulling recommendation updates, preview and rerun `./dotai.py configure omp-routing` to apply them; pulling alone does not change your manifest or OMP settings.

DotAi stores only compact routing intent in `stack.json`: the detected provider set, selected primary, agent overrides, and usage/fallback policies. Expanded model routes stay in OMP. DotAi discovers availability from OMP without reading provider credentials, and it preserves unrelated OMP roles, fallback chains, agent overrides, extensions, and other settings.

Routing intent is saved and backed up before OMP settings are applied. If a setting command fails, successful settings and the saved intent remain; status exposes the resulting drift. Rerun `configure omp-routing` to apply the missing settings. Unchanged intent does not create another manifest backup, and a fully converged configuration performs no setting writes. Managed fallback flags must be JSON booleans and the usage reserve an integer; numerically equal values of the wrong type are drift and are corrected by explicit configuration.

If an existing manifest still contains static `ompRouting.roles`, run `./dotai.py configure omp-routing` to perform the backed-up, one-way migration to compact intent. Provider authentication changes appear as `DRIFT` while at least one persisted provider remains available; if none remains, `./dotai.py status` reports `INACTIVE`. Rerun `./dotai.py configure omp-routing` to refresh the persisted intent and managed OMP routes. Status is observational and never prompts or writes.

Credentials belong in environment variables or a secret manager, not in `stack.json` or version control.
