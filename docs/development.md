# Development

The runtime uses only the Python standard library and supports Python 3.10 or newer.

[RTK](configuration.md#optional-rtk) is optional. If it isn't installed, omit the leading `rtk` from command examples: `rtk python3 dotai.py --manifest stack.example.json validate` becomes `python3 dotai.py --manifest stack.example.json validate`.

## Repository layout

```text
dotai.py             Executable Python CLI entry point
dotai_app/           Purpose-specific application modules
stack.example.json   Tracked baseline copied for new users
stack.rtk.json       Optional RTK package and Pi extension, separate from the baseline
stack.json           Ignored, user-owned stack configuration
stack.schema.json    JSON Schema for stack manifests
routing-recommendations.json  Tracked provider/model routing recommendations
lsp-recommendations.json      Language choices, server definitions and package recipes
scripts/             Maintainer verification utilities (not part of the installed runtime)
installers/          Installation recipes and public trust material used by the baseline
docs/                User and contributor documentation
tests/               Behavioral test suite
AGENTS.md             Repository guidance for coding agents
```

The Python entry point, manifests, and schema stay at the repository root because installation and operational commands address them there directly.

`dotai.py` delegates to `dotai_app.cli.main`. Its executable mode is tracked in Git: use `./dotai.py` on Unix or `python dotai.py` on Windows. Direct Unix execution requires `python3`; use `python dotai.py` if your Python 3.10+ interpreter is named `python` instead. On Windows, `py -3 dotai.py` or `python3 dotai.py` can be used when those commands provide the compatible interpreter. Running from a checkout needs no package installation.

| Module in `dotai_app/` | Responsibility |
| --- | --- |
| `cli.py` | Argument parsing and command dispatch |
| `runtime.py` | Repository/home/state paths, platform selection, shared errors, external command execution, and operation output |
| `terminal.py` | Color policy, headings, status badges, credential redaction, and safe display formatting |
| `releases.py` | Application version and best-effort release notices |
| `self_update.py` | Verify publication and fast-forward an eligible checkout to the selected release |
| `manifest.py` | Manifest validation, initialization, backups, and safe JSON writes |
| `integrations.py` | Parse, persist, remove, and scope declared integrations (`add`, `remove`, `--only`, `--target`) |
| `packages.py` | Package presence, minimum versions, and install/update decisions |
| `lsp_catalog.py` | Language and server selection validation, shared package recipes |
| `lsp.py` | Language-server selection, prerequisites, package reconciliation and reporting |
| `lsp_config.py` | Non-destructive OMP user server overrides and configuration health |
| `lsp_project.py` | Project suggestions, readiness and explicit navigation tests |
| `skills.py` | Agent-scoped installation, ownership checks, health, retirement, and legacy migration |
| `recommendations.py` | Plan, review, and apply recommended skill and baseline stack changes |
| `state.py` | Reconciliation history and baseline recommendation ownership persistence |
| `omp.py` | OMP marketplaces, plugins, extension registration, skill environment defaults, and registry checks |
| `routing.py` | Provider/model policy, availability, explicit routing configuration, and routing health |
| `mcp.py` | Provider discovery, semantic server matching, health, and reconciliation |
| `health.py` | Aggregate read-only status and doctor diagnostics |
| `reconcile.py` | Coordinate package and integration reconciliation |

Keep dependencies directed: CLI dispatch and orchestration call the domain modules; domain modules use manifest, runtime, and terminal helpers without importing the CLI or orchestration. Use explicit module imports rather than a package-wide re-export facade. Tests import and patch the module that owns a behavior, so the same patch applies to its callers.

The current user-facing contracts live in [Configuration](configuration.md) and [Extending the stack](extending.md). For the rationale behind the curated defaults and prompts for outstanding investigations, see the [curated stack implementation plan](curated-stack-implementation-plan.md). The [v0.9.0 audit](curated-stack-audit-09549f4.md) and dated files under `docs/superpowers/specs/` are historical records, not current defaults or active instructions.

## Command output conventions

DotAi owns normal command output: report the operation rather than echoing command arguments or upstream installer chatter. `Runner.say` flushes progress and redacts known credential values at the display boundary. Standalone CLI messages use `terminal.say`. Do not put credentials in labels or logs; keep manifest credentials as environment or secret-command references.

`Runner.run(command, label, *, capture=False, required=True, interactive=False)` captures separate stdout and stderr decoded as UTF-8 (`errors="replace"`) for every noninteractive command, including when `capture=False`, and closes stdin so box-drawing or progress characters from tools such as `npx skills` never crash Windows reader threads under legacy code pages (`cp1252`). `Runner.output` captures raw bytes without a text reader thread and decodes stdout strictly as UTF-8 (returning `""` on malformed bytes) so JSON protocol consumers never ingest `U+FFFD` replacement characters into managed configuration. `Runner.run`'s returned `CompletedProcess` retains the decoded streams and exit code; protocol consumers must parse stdout, not concatenate stderr warnings into JSON. `capture` does not opt into displaying raw output. Explicit `interactive=True` inherits terminal input/output and cannot be combined with `capture=True`; upstream interactive output (including tools that access the controlling terminal directly) is outside DotAi's capture/redaction boundary.

String commands run through `/bin/sh -c` or, on Windows, PowerShell. List commands run without a shell; on Windows, `Runner.argv` resolves the executable against the runner's `PATH` and `PATHEXT` because `CreateProcess` would otherwise miss script shims such as Scoop's `scoop.cmd` and npm's `npx.cmd`. A missing list-command executable fails as `command not found: <name>`.

Normal failures include the operation, nonzero exit code, a bounded sanitized cause (stderr preferred), and a next step; package verification failures report the cause from the final probe. Optional failures do not enter the required-failure list but are still reported as failures. `--verbose` adds sanitized command descriptions and the last 12 lines/2,000 characters of detail per diagnostic stream, with a truncation marker when needed. Output diagnostics and failure causes keep their tail because tracebacks and most tool errors end with the cause; command descriptions keep their head. JSON responses and structured configuration arguments are omitted rather than dumped. Sanitization precedes truncation and never rewrites the returned protocol. Raw probe stdout remains internal; verbose probe diagnostics follow the same rules without recording a mutation or required failure.

Redaction covers known secret-bearing environment values, credential flags/assignments, header/environment arguments, authorization/cookie headers, and URL passwords. It is protection for known credentials and recognizable syntax, not a guarantee to discover arbitrary unlabeled secrets. Tests generate synthetic credential values at runtime rather than storing credential-like fixtures.

Routing previews name providers, model primaries and fallback chains, changed intent fields, and pending setting names without exposing unmanaged OMP values. Skill and baseline stack previews describe package names, skill sources and selections, MCP server names and transports, changed field names, and extension paths instead of whole-manifest diffs or header/environment values. Cleanup-dependent recommendations stay explicitly conditional on the separate cleanup approval. Dry-run completion means a preview, never applied changes; do not add changed/unchanged totals unless every domain outcome can be accounted for truthfully.

Output regressions use real isolated Python children, including an outer subprocess to detect inherited file-descriptor leaks: `rtk python3 -m unittest discover -s tests -p test_output_contract.py -v`. Never run installers or authenticated personal tools just to test presentation.

## Verification

Run the behavioral suite:

```sh
rtk python3 -m unittest discover -s tests -v
```

Focused domain suites also live in `tests/test_*_coverage.py`; select one with `-p`, for example:

```sh
rtk python3 -m unittest discover -s tests -p test_installers_terminal_coverage.py -v
```

GitHub Actions runs the behavioral suite and tracked-baseline validation on Ubuntu, Windows, and macOS with Python 3.10 and 3.14. Native PowerShell tests run on Windows; Linux RTK shell tests run on Linux. Platform-specific skips do not establish behavior on another operating system.

The separate Linux coverage job publishes line/branch reports as the `linux-branch-coverage` artifact, without a percentage gate. Coverage is a development-only tool; the application remains standard-library-only. To measure locally without installing it into the runtime environment:

```sh
rtk uv tool run --from 'coverage>=7.6,<8' coverage run --branch --source=dotai_app -m unittest discover -s tests -v
rtk uv tool run --from 'coverage>=7.6,<8' coverage report -m
rtk uv tool run --from 'coverage>=7.6,<8' coverage html -d htmlcov
```

These figures measure application Python executed in the test process, not the entry-point wrapper, child processes, or shell installers. Installer tests execute isolated shell commands and assert their side effects separately.

The test script also supports direct execution, including a single selected test:

```sh
rtk python3 tests/test_dotai.py DotAiTests.test_validate_omp_routing_accepts_compact_intent_and_null
```

For invocation from another working directory, pass the absolute path to `tests/test_dotai.py`; the script establishes its repository import path before loading application modules.

Validate the tracked example and direct executable entry point without initializing a personal manifest:

```sh
rtk python3 dotai.py --manifest stack.example.json validate
rtk ./dotai.py --manifest stack.example.json validate
rtk python3 dotai.py --manifest stack.rtk.json validate
```

To check a local installation, `rtk python3 dotai.py validate` validates `stack.json` and initializes it from the example only if absent. First-use initialization also happens before dry-run previews.

When changing the manifest format or shared defaults, keep `stack.example.json`, `stack.schema.json`, CLI mutation commands, and runtime validation aligned. Never commit a generated `stack.json`. Behavioral changes should include a focused test that protects the user-visible contract.

Routing behavior tests use the shared synthetic catalog in `tests/test_dotai.py`, not current GPT or Claude versions. Keep expected provider precedence, fallback chains, and configuration effects explicit; do not calculate expected results with the production resolver. The repository catalog is validated separately and exercised for coverage of every managed role without pinning model IDs. Model refreshes should update `routing-recommendations.json` and the routing documentation, not the behavioral fixtures.

Release-notice tests use explicit synthetic current and available versions, including numeric ordering, equal/older releases, and network failures. Keep these behavioral fixtures independent of `dotai_app/releases.py`'s release version and exact notice wording; verify a release's real version with `./dotai.py version` before tagging it.

### Live language server checks

**LSP integration** runs ty, native TypeScript, Bash and Marksman on LSP-related pull requests across Ubuntu, Windows and macOS. Tuesday at 06:27 UTC and **Run workflow** exercise every catalog server on those runners and an Arch Linux container. Ubuntu does not verify native WSL integration. The workflow reports failures independently of release publishing.

Run `python scripts/check_lsp.py` (smoke) or `python scripts/check_lsp.py --full` **only on disposable machines** with the workflow prerequisites. Temporary manifests, projects and profiles isolate DotAi settings, but system package managers can install or upgrade real tools. Each server goes through selection, health, repeated installation, update and removal from management. Known-answer navigation tests use direct stdio, not OMP or a model provider.

### Publishing a release

From **Actions → Prepare release → Run workflow**, select `main` and **patch** for fixes or recommendation updates, **minor** for new functionality or pre-1.0 breaking changes, or **major** for a major milestone or stable breaking change. Include migration instructions for changed commands. Prepare only one release at a time; keep other changes off `main` until it merges so the notes cover the release.

The workflow increments `VERSION` in `dotai_app/releases.py` and drafts `RELEASE_NOTES.md` from first-parent history since the latest published tag. If Actions cannot create PRs, use the comparison link in the run summary. Edit the **file on the release branch**, not just the PR description: correct the suggested categories, remove internal changes and explain what existing users need to do. Approve CI runs if GitHub prompts you.

Merge the same-repository `release/vX.Y.Z` PR into `main` using a merge commit or squash. After the merged commit passes the test matrix and coverage job, **Tests** tags that exact commit, publishes the reviewed notes and fast-forwards `stable` to it. Do not merge development work into `stable`: it is the installation channel, not a second development branch. Ordinary pushes do not publish. If publication fails, resolve the reported problem and rerun the failed job; it can reuse a matching tag but never moves one.

### Upstream drift check

With no selectors, the weekly command runs every check. Combine `--check-*` flags to run a subset. If a source is unavailable, the other checks still run and appear in the terminal, JSON report and GitHub summary. Any `FAIL` takes precedence over `DRIFT` and exits `1`.

`rtk python3 scripts/check_upstream.py --check-reviewers` checks OMP `main` for the bundled [reviewer](https://github.com/can1357/oh-my-pi/blob/main/packages/coding-agent/src/prompts/agents/reviewer.md) and [security-reviewer](https://github.com/can1357/oh-my-pi/blob/main/packages/coding-agent/src/prompts/agents/security-reviewer.md) used by `finalize-branch`. The weekly workflow includes it. It reads public sources only; it does not run OMP, inspect profiles, call models or change routing.

- Check registration, required names and descriptions, patch vs assigned-repository scope, and how the [executor](https://github.com/can1357/oh-my-pi/blob/main/packages/coding-agent/src/task/executor.ts) expands tools and enforces delegation limits. The ordinary reviewer has Bash with read-only instructions and may delegate to `scout` if depth permits. The security reviewer has no built-in shell or child delegation. Both inherit the parent's [MCP scope](https://github.com/can1357/oh-my-pi/blob/main/packages/coding-agent/src/mcp/server-scope.ts) unless restricted further. Instructions are not a sandbox.
- Check structured findings (including rule IDs, categories, CWE lists and labeled evidence), verdicts, coverage, deferrals and schema precedence. Check how the [model resolver](https://github.com/can1357/oh-my-pi/blob/main/packages/coding-agent/src/config/model-resolver.ts) selects patterns from requests, operator overrides, agent defaults and the parent session. Ordinary review requests `@slow`; the specialist inherits. Structured fields do not guarantee a structured response when `task.structured` is off.
- Check [discovery and dispatch](https://github.com/can1357/oh-my-pi/blob/main/docs/task-agent-discovery.md) for shadowing, missing or disabled names, parent allowlists and depth restrictions. **`OK` is not a local availability or trust check.** Verify effective definitions and permissions separately. If a required reviewer is unavailable, untrusted or incomplete, report missing coverage; ordinary review cannot substitute for security review.

`DRIFT` names signals to compare with the installed release. Source refactoring, prompt wording or a new frontmatter format can trigger a warning; these checks do not prove runtime behavior. `--fail-on-outdated` makes drift exit `1`. `FAIL` always exits `1`: check source availability and paths before inferring a compatibility change. Use `--json` for the `reviewers` result.

`rtk python3 scripts/check_upstream.py --check-mcp` checks OMP `main` for the native agent directory, ordered user filenames, `mcpServers`, [connection equivalence](https://github.com/can1357/oh-my-pi/blob/main/packages/coding-agent/src/capability/mcp.ts) and the [documented exclusion of other tools' home files](https://github.com/can1357/oh-my-pi/blob/main/docs/mcp-config.md). The weekly workflow includes it.

It also checks how [native discovery](https://github.com/can1357/oh-my-pi/blob/main/packages/coding-agent/src/discovery/builtin.ts) [parses `platforms`](https://github.com/can1357/oh-my-pi/blob/main/packages/coding-agent/src/discovery/helpers.ts) and how [OMP applies user overrides](https://github.com/can1357/oh-my-pi/blob/main/packages/coding-agent/src/mcp/config.ts). Invalid lists are ignored. A valid list that omits the current OS suppresses the server even with `enabled: true`. In normal discovery, `enabledServers` in the primary `mcp.json` overrides both platform exclusion and `enabled: false`, but `disabledServers` in that file wins over both.

`DRIFT` means compare the reported signals with the installed release; refactoring or rewording can also trigger it. `FAIL` means the sources could not be checked. No upstream code runs or servers connect.

`rtk python3 scripts/check_upstream.py --check-skills` compares [`skills@latest`](https://registry.npmjs.org/skills/latest) `engines.node` with `>=` plus DotAi's `SKILLS_NODE_MINIMUM`. It also reads the [public CLI source](https://github.com/vercel-labs/skills) at the npm release's `gitHead`. The weekly check looks for `add --no-telemetry` disabling usage reporting while keeping assessments for confirmed-public repositories subject to `DISABLE_TELEMETRY`, `DO_NOT_TRACK`, audit settings and exclusions. It neither runs the CLI nor requests assessments. It cannot verify an installed revision or guarantee that assessments are available.

The check looks for guards and option values in the relevant functions and calls. Whitespace, single versus double quotes, property order and unrelated options in flat objects do not matter. This is a compatibility warning, not a privacy guarantee: a refactor can hide a signal, and a new reporting path can go unnoticed.

A version bump alone is `OK`. A changed range or source signal is `DRIFT` (exit `1` with `--fail-on-outdated`, otherwise `0`). Review the reported revision before changing DotAi. Unavailable sources, invalid metadata or missing `engines.node` or `gitHead` are `FAIL` (exit `1`). Add `--skills-file path/to/metadata.json` to check only the Node.js requirement offline, even if the saved response includes `gitHead`.

`rtk python3 scripts/check_upstream.py --check-rtk` checks the optional Linux RTK recipe in `stack.rtk.json`. Use `--manifest path/to/stack.json` to check another manifest that declares RTK.

The scheduled check covers the upstream Oh My Pi model catalog, the Linux `RTK` release recipe and Linux bootstrap sources. Run `--check-bootstraps` alone to compare `omp.sh/install` with its repository copy, sample the stable Linux x86_64 manifest and signature for availability, and check that the latest uv release lists `uv-installer.sh` with a SHA-256 digest. These checks do not read local recipes, execute installers, authenticate signatures or flag routine version changes.

```sh
rtk python3 scripts/check_upstream.py
rtk python3 scripts/check_upstream.py --fail-on-outdated
rtk python3 scripts/check_upstream.py --json
```

The script keeps maintainer verification outside `dotai_app/`, reuses `dotai_app.routing` and `dotai_app.manifest` validation, and honors `GITHUB_TOKEN` or `GH_TOKEN` when calling the GitHub API. Missing static catalog models, roles left with zero valid models, `install.linux`/`update.linux` inconsistencies, missing upstream Linux assets or `checksums.txt` entries, or SHA-256 mismatches exit `1` (`FAIL`). For manifests that pin a specific RTK release tag, newer upstream RTK releases print a `[DRIFT]` notice with the new `x86_64` and `aarch64` digests and exit `0` unless `--fail-on-outdated` is passed. `.github/workflows/upstream-drift.yml` runs `python scripts/check_upstream.py --fail-on-outdated` weekly (`0 7 * * 1`) and via `workflow_dispatch`, publishing a step summary when `GITHUB_STEP_SUMMARY` is set.

### GitHub CLI APT keyring

`rtk python3 scripts/check_gh_keyring.py` compares the bundled public keyring with GitHub CLI's published file. When the bytes differ, the check requires GnuPG and compares the SHA-256 and **all** primary fingerprints against the [Linux installation guide](https://github.com/cli/cli/blob/trunk/docs/install_linux.md). A mismatch blocks the proposal. Use `--prepare` to write the verified candidate and checksum to a local review branch.

The **GitHub CLI APT keyring** workflow checks weekly and on manual dispatch from the default branch. It opens or updates one draft PR for a verified change, never approves or merges. The repository must allow GitHub Actions to create pull requests for that step. If the keyring changes but verification or PR creation fails, the workflow opens a maintainer issue unless one is already open. An unavailable download fails the check without reporting a rotation. The repository owner is assigned by default; set the `KEYRING_MAINTAINER` Actions variable to a collaborator's username to override it.

Before merging, confirm the changed fingerprints against a separate [maintainer announcement](https://github.com/cli/cli/issues/13118), including any overlap between old and new keys. A matching download and guide alone are not authorization. Run `rtk python3 -m unittest discover -s tests -p test_gh_keyring.py` and the `GithubCliRecipeTests` installer fixtures. Close any outstanding alert after review.

## Behavioral fixtures and CLI smoke checks

For package-presence or minimum-version tests, use isolated commands that report known versions and exit codes. Mocking only `package_check` as false does not simulate a missing binary: reconciliation can separately probe command success to distinguish missing from outdated packages.

Package-version probes capture bytes and strictly decode both stdout and stderr as UTF-8 in the caller's exception handler. Malformed bytes in either stream make the probe unhealthy, even when the other stream contains a valid version, without leaking Windows subprocess reader-thread tracebacks. Probe regressions capture an outer Python process's stderr; run them on native Windows to exercise its reader threads, since a platform override on Unix does not do so.

Healthy-skill refresh fixtures need complete skills.sh v3 source metadata and an independently verified Git tree hash for the configured agent's entire installed folder, including supporting files and executable modes. Isolate `XDG_STATE_HOME` and `GH_HOST`; the authoritative lock path and source host affect ownership. Source-only locks or a matching `SKILL.md` do not prove ownership of an independent agent copy.

Exercise documented mutation commands against an initialized, explicit temporary manifest. Isolate `HOME`, `DOTAI_HOME`, `DOTAI_STATE_DIR`, and `XDG_STATE_HOME` when testing external tools or configuration writes; preserve personal manifests, credentials, and OMP settings. Follow additions with `validate` and the appropriate preview: `plan` for the whole stack or `plan --only skills` for a single section.

Routing smoke checks require OMP to be installed, opened at least once, and authenticated to a supported provider. Preview against an existing test manifest, not the personal `stack.json`:

```sh
rtk python3 dotai.py configure omp-routing --help
rtk python3 dotai.py --manifest path/to/test-stack.json configure omp-routing --dry-run
```

The preview should show discovered providers, available role primaries, fallback chains, changed manifest intent fields, and pending OMP setting names without dumping config JSON or applying changes. Missing providers or genuinely unhealthy components can produce nonzero exits; do not suppress those health failures.
