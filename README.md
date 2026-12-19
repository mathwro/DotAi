# DotAi

Set up the same AI development environment on macOS, Ubuntu, Arch Linux, WSL or Windows. DotAi installs a curated set of tools and skills for [Oh My Pi](https://github.com/can1357/oh-my-pi) (OMP). You decide which recommendations to keep.

## Quick start

You need Git and Python 3.10+ on your `PATH`. If [Homebrew](https://brew.sh/) on macOS or [Scoop](https://scoop.sh/) on Windows is missing, `apply` and `update` ask before installing it in an interactive terminal.

**macOS, Linux or WSL**

```sh
git clone https://github.com/mathwro/DotAi.git
cd DotAi
./dotai.py plan
./dotai.py apply
./dotai.py status
```

**Windows PowerShell**

```powershell
git clone https://github.com/mathwro/DotAi.git
cd DotAi
python dotai.py plan
python dotai.py apply
python dotai.py status
```

`plan` previews the setup without creating files. `apply` installs missing tools and configures the stack. `status` checks the result. If anything is missing, run `./dotai.py doctor` for diagnostics.

**Start coding:** run `omp` and use `/login` to connect your provider. You can ignore the `INACTIVE` hint about [optional model routing](docs/configuration.md#configure-omp-provider-routing). Authentication stays in OMP.

## What you get

- **Tools:** Oh My Pi, RTK, Graphify, GitHub CLI, Node.js, uv and curl. [Project graph generation](docs/configuration.md#optional-graphify) is opt-in.
- **Skills:** selected guidance for implementation, review, testing, planning and web development. See [the exact selections](stack.example.json).
- **Documentation servers:** Context7 and Microsoft Learn via MCP.

## Everyday use

Run commands from the DotAi directory. In PowerShell, replace `./dotai.py` with `python dotai.py`.

| I want to… | Command |
| --- | --- |
| Preview what my machine needs | `./dotai.py plan` |
| Install or repair my declared setup | `./dotai.py apply` |
| Check my setup | `./dotai.py status` |
| Refresh existing tools and skills | `./dotai.py update` |
| See what's new in the curated stack | `./dotai.py recommendations` |

**Updating tools and adopting recommendations are separate.** Your first `apply` copies [the curated stack](stack.example.json) to a private, Git-ignored `stack.json` if it's missing. Pulling this repository never replaces your choices.

The curated recipes install missing tools, but never retry a failed Scoop, Homebrew or Graphify upgrade as an install. If the manager says it doesn't own a detected tool, check how you installed it before retrying.

To adopt changes after a `git pull`:

```sh
./dotai.py recommendations apply   # Review and accept all, some or none
./dotai.py apply                   # Install your selections
```

Accepted skill removals also retire verified installed copies during review. Local edits and personal additions are preserved by default.

## Go further

- [Customize your stack](docs/extending.md) — add or remove tools, skills, plugins and MCP servers.
- [Configuration and safety](docs/configuration.md) — previews, scoped commands, backups, diagnostics and routing.
- [Project-specific skills](docs/project-skills.md) and [when to use agents, skills or commands](docs/agents-skills-commands.md).
- [Development and testing](docs/development.md).

Run `./dotai.py --help` for all commands or `./dotai.py apply --help` for options.
