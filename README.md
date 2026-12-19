# DotAi

DotAi is a declarative, cross-platform manager for a personal AI development stack. It applies the same tools, skills, plugins, and MCP servers across Windows, WSL, Ubuntu, Arch Linux, and macOS while preserving configuration that DotAi does not own.

Repository defaults live in [`stack.example.json`](stack.example.json). On first use, DotAi copies that template to an ignored, user-owned `stack.json` and never overwrites it from the example. To preview setup before creating any files, run `./dotai.py plan install` (Windows: `python dotai.py plan install`).

## Installation

Python 3.10 or newer must already be installed and available on `PATH`.

### Linux, WSL, or macOS

```sh
git clone https://github.com/mathwro/DotAi.git
cd DotAi
./dotai.py install
```

Direct execution uses `python3` from `PATH`. If your Python 3.10+ interpreter is available only as `python`, use `python dotai.py install` and replace `./dotai.py` with `python dotai.py` in the examples below.

### Windows PowerShell

Install [Scoop](https://scoop.sh/) first, then run:

```powershell
git clone https://github.com/mathwro/DotAi.git
Set-Location DotAi
python dotai.py install
```

If Python is available through the Windows launcher instead, use `py -3 dotai.py install` and replace `python dotai.py` with `py -3 dotai.py` in subsequent commands. If your interpreter is named `python3`, use `python3 dotai.py` instead. The selected interpreter must be Python 3.10 or newer.

Native Windows uses Scoop for all managed package operations; Winget is intentionally not used.

## Optional: configure OMP routing

**Routing configuration is optional and must only run after installation, your first OMP launch, and provider authentication.** Skip it to keep OMP's existing model selection; `install`, `update`, and `sync` do not configure routing automatically.

1. Complete `./dotai.py install` (or `python dotai.py install` on Windows).
2. Run `omp` to open OMP for the first time.
3. Inside OMP, use `/login` and authenticate at least one supported provider: GitHub Copilot, OpenAI Codex, or Anthropic. Finish authentication and return to your shell.
4. Only then preview the proposed routing and, if you want it, apply it:

   ```sh
   ./dotai.py configure omp-routing --dry-run
   ./dotai.py configure omp-routing
   ```

   In PowerShell:

   ```powershell
   python dotai.py configure omp-routing --dry-run
   python dotai.py configure omp-routing
   ```

DotAi selects available models for interactive and worker roles and preserves unrelated OMP settings. See [OMP provider routing](docs/configuration.md#configure-omp-provider-routing) for provider selection, `--primary`, fallbacks, and migration details.

## Usage

Use `./dotai.py` on Linux, WSL, and macOS, or `python dotai.py` in PowerShell. The interpreter alternatives described under [Installation](#installation) apply to every command.

```sh
./dotai.py plan             # Preview a normal update without writing files
./dotai.py plan install     # Preview installation, even before stack.json exists
./dotai.py plan sync        # Preview integration changes only
./dotai.py install          # Install missing components and synchronize configuration
./dotai.py install --recommended  # Review and apply full baseline recommendations, then install
./dotai.py update           # Update core components, refresh declared skills, and synchronize configuration
./dotai.py update --recommended --enforce  # Review exact baseline recipes (including local drift), then update
./dotai.py sync             # Reconcile skills, plugins, and MCP servers; no package operations
./dotai.py sync --update-skills  # Explicitly refresh already installed skill sources
./dotai.py sync --recommended    # Review and apply baseline recommendations (prints package reminder if changed)
./dotai.py sync --recommended-skills  # Review and apply repository skill recommendations only
./dotai.py sync --recommended-skills --enforce  # Offer user-skill cleanup, then review exact skill recommendations
./dotai.py status           # Show installed, missing, inactive, or drifting components
./dotai.py doctor           # Check the stack plus platform prerequisites
./dotai.py validate         # Initialize when absent, then validate stack.json
./dotai.py version          # Print the version and warn about newer releases
./dotai.py platform         # Print the detected platform
```

`install` and `update` (including `--dry-run`) list pending baseline changes across `packages`, `skills`, `mcp.servers`, and `ompExtensions` without changing your manifest; `sync` lists pending skill changes. Use `--recommended` on `install`, `update`, or `sync` to review and accept full baseline changes (`[a]ll`, `[e]ach`, or `[n]one`), or `sync --recommended-skills` for skills only. User-added custom tools and custom MCP servers are preserved, and locally differing baseline entries remain preserved unless explicitly proposed with `--enforce`. When `sync --recommended` updates package entries, `sync` still skips package commands and prints a reminder to run `dotai install` or `dotai update`.

On `sync --recommended-skills --enforce`, DotAi first lists user-owned skill sources declared in your manifest but absent from the current recommendations as `owner/repository/skill` (or `owner/repository` for wildcard or unspecified selections), without a JSON diff, and asks whether to remove them. **Yes** removes their manifest entries and source-verified installed copies; **No** (the default) preserves them and skips their installation for this run. It then continues to the recommendation review, including exact selections for locally differing recommended sources. Old defaults without recorded recommendation ownership appear in the cleanup list too. Skills outside the manifest and other agents' independent copies are not removed. On `--recommended --enforce` (`install`, `update`, or `sync`), `--enforce` scopes proposals to adopting exact `stack.example.json` entries for locally differing baseline items while preserving custom user tools, custom MCP servers, and custom extensions. Add `--dry-run` to preview without prompts or mutations.

Common options:

```sh
./dotai.py install --dry-run
./dotai.py install --force
./dotai.py update --include-dependencies
./dotai.py update --target RTK
./dotai.py sync --only mcp
./dotai.py status --only mcp --only skills
./dotai.py --manifest path/to/stack.json status
./dotai.py --manifest path/to/new-stack.json init
```

Repeatable `--only` (`packages`, `extensions`, `skills`, `plugins`, `mcp`; plus `routing` on `status`, excluding `packages` on `sync`) and `--target IDENTIFIER` restrict `install`, `update`, `sync`, and `status` to selected sections or declared components without touching unselected items; they cannot be combined with `--recommended`, `--recommended-skills`, or `--enforce`.

`init` creates only a missing manifest and refuses to overwrite an existing file. Dependency tools such as Node.js and `uv` install when missing but update only with `--include-dependencies`. OMP updates use its version-aware `omp update` command.

`plan` groups proposed steps by section and shows optional recommendations separately. It accepts `--only` and `--target`, for example `./dotai.py plan sync --only mcp`. Update checks are not promises that newer versions exist. See [planning changes](docs/configuration.md#planning-changes) for what counts as a step.

Unlike `--dry-run`, `plan` reads the example in memory when the default `stack.json` is missing. Other manifest commands still initialize it on first use.

Linux RTK installs and updates fetch the latest GitHub release archive and verify its architecture-specific SHA-256 digest from the release's `checksums.txt` before extracting or installing the binary, rather than executing an installer script from a moving branch. Existing installations with an older pinned RTK entry can preview and adopt this baseline recipe with `./dotai.py update --recommended --enforce --dry-run` and `./dotai.py update --recommended --enforce`; DotAi never overwrites `stack.json` without confirmation.

Normal operations show flushed DotAi progress rather than raw command arguments or installer chatter. Failures retain the exit code, a sanitized cause, and a next step. Use `./dotai.py --verbose install` (or another command) for bounded, sanitized diagnostics; JSON configuration/protocol payloads are not dumped. Dry-run output describes planned work, not applied changes. Credential redaction recognizes known values and common credential syntax, but cannot identify every unlabeled secret—keep credentials out of command arguments and logs.

### Status output

| Label | Color | Meaning |
| --- | --- | --- |
| `OK` | Green | Installed and active in the intended agent |
| `RUN` | Cyan | An operation is planned or running |
| `INACTIVE` | Yellow | Installed elsewhere but inactive in OMP, or optional routing not configured |
| `DRIFT` | Yellow | Managed configuration is unavailable or differs |
| `UNVERIFIED` | Yellow | No named skill checks; installation cannot be confirmed |
| `MISSING` | Red | A declared component is not installed |
| `FAIL` | Red | An operation or prerequisite check failed |

Color can be controlled with `--color auto|always|never`. Automatic mode respects `NO_COLOR`, `FORCE_COLOR`, and `TERM=dumb`; `FORCE_COLOR=0` disables it even on a terminal. Explicit `always` or `never` takes precedence over the environment. `status` and `doctor` return a nonzero exit code when the declared stack is unhealthy.

The `INACTIVE` hints for unconfigured optional routing, unset MCP environment-variable references, and retained `*.bak.*` backup files are informational and do not make the stack unhealthy. `doctor` extends `status` with read-only checks for writable MCP target ancestors, platform package managers, `~/.local/bin` visibility on Unix shell `PATH`, Node.js 22+ when Modern Web Guidance is declared, inherited shell variables overriding `ompEnvironment` defaults, MCP environment-variable presence, and retained backup hygiene.

## Extending the stack

Use `add` to record a desired integration in your local `stack.json`; adding it does not install it yet. Replace these example names and URLs with your own:

```sh
./dotai.py add skill owner/repository --skill review
./dotai.py add mcp example --url https://example.com/mcp
./dotai.py add marketplace team owner/marketplace
./dotai.py add plugin review@team --scope user
```

Then preview with `./dotai.py sync --dry-run` and apply with `./dotai.py sync`. For command-line tools, use `./dotai.py add tool` with `--check` and platform-specific `--install` commands, then run `./dotai.py install`; `sync` does not install packages. Use `python dotai.py` instead of `./dotai.py` in PowerShell.

Reusing a skill source, MCP or marketplace name, plugin ID, or tool name replaces that manifest entry. See [Extending the stack](docs/extending.md) for tool examples, stdio/SSE servers, authentication headers and environment references, skill checks, and recommendation management.

Use `remove` to delete a declared entry from `stack.json` (with a private timestamped backup), and pass `--uninstall` to also retire the managed skill, MCP target entry, plugin, or marketplace registration (`--dry-run` previews without changing files or machine state):

```sh
./dotai.py remove skill owner/repository --uninstall --dry-run
./dotai.py remove skill owner/repository --uninstall
./dotai.py remove mcp example --uninstall
./dotai.py remove plugin review@team --uninstall
./dotai.py remove marketplace team --uninstall
./dotai.py remove tool Example
```

## Managed stack

| Type | Components |
| --- | --- |
| Harness | [Oh My Pi](https://github.com/can1357/oh-my-pi) |
| Tools | [RTK](https://github.com/rtk-ai/rtk), [Graphify](https://github.com/Graphify-Labs/graphify), [GitHub CLI](https://cli.github.com/), Node.js, `uv`, `curl` |
| Skills | [Ponytail](https://github.com/DietrichGebert/ponytail), [Superpowers](https://github.com/obra/superpowers), [Grilling and Writing for Agents](https://github.com/mattpocock/skills), [Choose Branch Structure](https://github.com/mathwro/Skills/tree/main/skills/choosing-branch-structure), [Commit and Document](https://github.com/mathwro/Skills), [Emil Design Engineering](https://github.com/emilkowalski/skills/tree/main/skills/emil-design-eng), [Web Design Guidelines](https://github.com/vercel-labs/agent-skills/tree/main/skills/web-design-guidelines), [Modern Web Guidance](https://github.com/GoogleChrome/modern-web-guidance), installed through [skills.sh](https://skills.sh/) |
| MCP servers | [Context7](https://context7.com/), [Microsoft Learn](https://learn.microsoft.com/training/support/mcp) |

RTK 0.43 or newer is configured for Pi and registered as an OMP global extension without replacing unrelated extensions. DotAi also enables OMP's **Hide Secrets** privacy setting during installation and updates.

DotAi installs the Graphify CLI, but its Pi skill and project graph generation are opt-in. Run `graphify extract . --code-only` in a project when you want a graph. Existing local manifests retain their earlier Graphify configuration until adopted with `./dotai.py update --recommended --enforce`; see [Optional Graphify](docs/configuration.md#optional-graphify) before your next `install` or `update`.

GitHub CLI (`gh`) is installed through Scoop on Windows, Homebrew on macOS, the official GitHub apt repository on Ubuntu/WSL, and `github-cli` on Arch. Authentication remains user-owned: installation and status do not log in or install extensions. Existing installations can adopt it with `./dotai.py install --recommended`; see [Adopt GitHub CLI](docs/extending.md#adopt-github-cli).

Web interface coverage selects `emil-design-eng` for component and interaction polish, `web-design-guidelines` for interface-quality review, and `modern-web-guidance` for modern browser APIs, performance, security, and compatibility—not their repositories' full skill bundles. The Modern Web Guidance recommendation automatically configures `DISABLE_TELEMETRY=1` for OMP child commands; see [environment defaults and Node.js 22+ requirements](docs/configuration.md#skill-environment-defaults). Existing users can preview these additions with `./dotai.py sync --recommended-skills --dry-run`, then review and apply them with `./dotai.py sync --recommended-skills`. Restart OMP after synchronization. These skills complement, rather than replace, project-specific decisions and real browser verification.

## Tests

Run all unit tests from the repository root:

```sh
rtk python3 -m unittest discover -s tests -v
```

RTK is optional for running tests; omit `rtk` if it is not installed. On Windows, replace `python3` with `python` or `py -3`, depending on your installed interpreter.

## Guides

- [Configuration](docs/configuration.md) — manifest lifecycle, safety guarantees, and OMP provider routing
- [Extending the stack](docs/extending.md) — add or remove skills, MCP servers, plugins, and command-line tools
- [Vetted project skills](docs/project-skills.md) — conditional recommendations, project-local installation commands, and runtime boundaries
- [Agents, skills, and commands](docs/agents-skills-commands.md) — when to use or create each, how they combine, and OMP-specific boundaries
- [Development](docs/development.md) — repository layout and contributor verification
