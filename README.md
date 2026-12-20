# DotAi

Set up the same AI development environment on macOS, Ubuntu, Arch Linux, WSL or Windows. DotAi installs a curated set of tools and skills for [Oh My Pi](https://github.com/can1357/oh-my-pi) (OMP). You decide which recommendations to keep.

## Quick start

You need Git and Python 3.10+ on your `PATH`. If [Homebrew](https://brew.sh/) on macOS or [Scoop](https://scoop.sh/) on Windows is missing, `apply` and `update` ask before installing it in an interactive terminal.

Skill installation needs [Node.js 22.20.0 or newer and npx](docs/configuration.md#skills-cli-prerequisites). On Ubuntu 24.04 and corresponding WSL distributions, activate a compatible Node.js release before `apply`; the default distribution package is too old.

**macOS, Linux or WSL**

```sh
git clone --branch stable https://github.com/mathwro/DotAi.git
cd DotAi
./dotai.py plan
./dotai.py apply
./dotai.py status
```

**Windows PowerShell**

```powershell
git clone --branch stable https://github.com/mathwro/DotAi.git
cd DotAi
python dotai.py plan
python dotai.py apply
python dotai.py status
```

`plan` previews the setup without creating files. `apply` installs missing tools and configures the stack. `status` checks the result. If anything is missing, run `./dotai.py doctor` for diagnostics.

**Start coding:** run `omp` and use `/login` to connect your provider. You can ignore the `INACTIVE` hint about [optional model routing](docs/configuration.md#configure-omp-provider-routing). Authentication stays in OMP.

## What you get

- **Tools:** Oh My Pi, Graphify, GitHub CLI, Node.js, uv and curl. [RTK and automatic shell rewriting](docs/configuration.md#optional-rtk) and [project graph generation](docs/configuration.md#optional-graphify) are opt-in.
- **Language servers:** [opt in by language](docs/extending.md#language-servers) with `./dotai.py lsp install python`. Normal updates maintain only your selections.
- **Skills:** [development workflow](docs/extending.md#development-workflow), review, planning and web development. The branch skill calls for verified local commits unless you ask to leave changes uncommitted. Publishing requires separate approval.
- **Documentation:** `documentation-research` guides when to use Context7 and Microsoft Learn. Their tools stay available without [server-provided instructions](docs/configuration.md#mcp-server-instructions).

## Everyday use

Run commands from the DotAi directory. In PowerShell, replace `./dotai.py` with `python dotai.py`.

| I want to… | Command |
| --- | --- |
| Preview what my machine needs | `./dotai.py plan` |
| Install or repair my declared setup | `./dotai.py apply` |
| Check my setup | `./dotai.py status` |
| Review new releases and refresh my setup | `./dotai.py update` |
| Refresh only my declared stack | `./dotai.py update --stack-only` |
| See what's new in the curated stack | `./dotai.py recommendations` |

**Upgrading from v0.9.0?** Check the [Hide Secrets recipe before updating](docs/configuration.md#upgrading-from-v090). Accept only the Oh My Pi compatibility change during guided review. Verify the new research skill before disabling server instructions. RTK is now optional.

**For routine maintenance, run `./dotai.py update`.** In a terminal, DotAi offers a newer published release, lets you accept all, some or none of its curated changes, then refreshes your stack and checks the result. No `git pull` needed.

The curated recipes install missing tools, but never retry a failed Scoop, Homebrew or Graphify upgrade as an install. If the manager says it doesn't own a detected tool, check how you installed it before retrying.

Your first `apply` copies the curated stack to a private, Git-ignored `stack.json`. Local edits and personal additions are preserved by default. Accepted skill removals retire verified copies during review. See [release channels and update safeguards](docs/configuration.md#routine-maintenance) if you already have a `main` checkout.

## Go further

- [Customize your stack](docs/extending.md) — add or remove tools, skills, plugins and MCP servers.
- [Configuration and safety](docs/configuration.md) — previews, scoped commands, backups, diagnostics and routing.
- [Project-specific skills](docs/project-skills.md) and [when to use agents, skills or commands](docs/agents-skills-commands.md).
- [Development and testing](docs/development.md).

Run `./dotai.py --help` for all commands or `./dotai.py apply --help` for options.
