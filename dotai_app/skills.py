"""Agent-scoped skill installation, ownership, health, and migration."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator
import hashlib
import json
import os
import re
import shutil
import stat
from . import manifest as manifests
from . import omp as omp_config
from . import packages as package_manager
from . import runtime
from . import terminal


SKILLS_NODE_MINIMUM = "22.20.0"


def skill_runtime_error(runner: runtime.Runner) -> str | None:
    node_ok, _ = package_manager.package_version_check(
        {"minimumVersion": SKILLS_NODE_MINIMUM}, runner, ["node", "--version"]
    )
    npx_ok = runner.succeeds(["npx", "--version"])
    if node_ok and npx_ok:
        return None
    missing = []
    if not node_ok:
        missing.append(f"Node.js >= {SKILLS_NODE_MINIMUM}")
    if not npx_ok:
        missing.append("a working npx (included with npm)")
    return f"Skills CLI requires {' and '.join(missing)}. Install or activate it on PATH and retry."


def _require_skill_runtime(runner: runtime.Runner) -> bool:
    error = skill_runtime_error(runner)
    if error is None:
        return True
    runner.failures.append(error)
    runner.say(f"{terminal.badge('FAIL')} {error}")
    return False


def skill_command(skill: dict[str, Any]) -> list[str]:
    command = [
        "npx",
        "--yes",
        "skills@latest",
        "add",
        skill["source"],
        "--global",
        "--agent",
        skill.get("agent", "universal"),
    ]
    wanted = skill.get("skills", ["*"])
    for name in wanted:
        command.extend(["--skill", name])
    command.extend(["--copy", "--yes", "--no-telemetry"])
    return command


def skill_root(skill: dict[str, Any]) -> Path:
    agent = skill.get("agent", "universal")
    roots = {
        "pi": runtime.home_dir() / ".pi" / "agent" / "skills",
        "universal": runtime.home_dir() / ".agents" / "skills",
    }
    return roots.get(agent, runtime.home_dir() / f".{agent}" / "skills")


def github_repository_source(source: Any) -> str | None:
    """Normalize only public GitHub repository roots, not refs, subpaths or other hosts."""
    if not isinstance(source, str):
        return None
    if source.startswith("https://github.com/"):
        source = source[len("https://github.com/"):].removesuffix("/").removesuffix(".git")
    else:
        source = source.removeprefix("github:").removesuffix("/")
    if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", source):
        return None
    return source.lower()


def installed_skill_tree_hash(folder: Path) -> str:
    """Reconstruct the Git tree SHA recorded by skills.sh for GitHub skill folders."""
    entries = []
    for path in folder.iterdir():
        mode = path.lstat().st_mode
        name = path.name.encode("utf-8")
        if stat.S_ISDIR(mode):
            digest = bytes.fromhex(installed_skill_tree_hash(path))
            entry_mode, sort_name = b"40000", name + b"/"
        elif stat.S_ISREG(mode):
            content = path.read_bytes()
            digest = hashlib.sha1(b"blob " + str(len(content)).encode("ascii") + b"\0" + content).digest()
            entry_mode, sort_name = (b"100755" if mode & stat.S_IXUSR else b"100644"), name
        else:
            # Copies dereference symlinks; their original tree cannot be proven locally.
            raise ValueError("unsupported installed skill file type")
        entries.append((sort_name, entry_mode + b" " + name + b"\0" + digest))
    content = b"".join(entry for _, entry in sorted(entries))
    return hashlib.sha1(b"tree " + str(len(content)).encode("ascii") + b"\0" + content).hexdigest()


def skill_source_owned(skill: dict[str, Any], owners: dict[str, Any]) -> bool:
    source = github_repository_source(skill["source"])
    checks = skill.get("checkSkills", [])
    if source is None or not checks:
        return False
    # Shorthand can select an Enterprise host; never attribute it to a public GitHub lock.
    if not skill["source"].startswith("https://github.com/") and os.environ.get("GH_HOST", "").strip().lower() not in {"", "github.com"}:
        return False
    root = skill_root(skill)
    for name in checks:
        entry = owners.get(name)
        if not isinstance(entry, dict) or (
            entry.get("sourceType") != "github"
            or github_repository_source(entry.get("source")) != source
            or github_repository_source(entry.get("sourceUrl")) != source
            or entry.get("ref") is not None
        ):
            return False
        folder_hash = entry.get("skillFolderHash")
        if not isinstance(folder_hash, str) or not re.fullmatch(r"[0-9a-f]{40}", folder_hash):
            return False
        try:
            if installed_skill_tree_hash(root / name) != folder_hash:
                return False
        except (OSError, ValueError, UnicodeError):
            return False
    return True


def declared_skill_environment(
    manifest: dict[str, Any], runner: runtime.Runner,
) -> dict[str, str] | None:
    environment: dict[str, str] = {}
    for skill in manifest["skills"]:
        for name, value in skill.get("ompEnvironment", {}).items():
            if name in environment and environment[name] != value:
                detail = f"OMP skill environment: conflicting declarations for {name}"
                runner.failures.append(detail)
                runner.say(f"{terminal.badge('FAIL')} {detail}")
                return None
            environment[name] = value
    return environment


@contextmanager
def skill_installer_runtime(
    skill: dict[str, Any], runner: runtime.Runner, checks: dict[str, str | None] | None,
) -> Iterator[str | None]:
    """Scope probes and installation to the same environment; previews pass no cache."""
    previous = {}
    for name, value in skill.get("ompEnvironment", {}).items():
        key = name.upper() if runner.platform == "windows" else name
        inherited = runner.env.get(key)
        # Environment opt-outs also suppress assessment requests. Never undo one.
        if (key in ("DISABLE_TELEMETRY", "DO_NOT_TRACK")
                and inherited and inherited.strip().lower() not in ("0", "false")):
            continue
        previous.setdefault(key, inherited)
        runner.env[key] = value
    try:
        path = runner.env["PATH"]
        if checks is not None and path not in checks:
            checks[path] = skill_runtime_error(runner)
        yield checks[path] if checks is not None else None
    finally:
        for name, value in previous.items():
            if value is None:
                runner.env.pop(name, None)
            else:
                runner.env[name] = value


def reconcile_skills(
    manifest: dict[str, Any], runner: runtime.Runner, *, update_skills: bool = False,
    preserve_existing_env: bool = False, report_update: bool = False,
) -> None:
    environment = declared_skill_environment(manifest, runner)
    if environment is None or not omp_config.reconcile_skill_environment(
        environment, runner, preserve_existing=preserve_existing_env
    ):
        if report_update:
            skills = manifest["skills"]
            runner.update_failed("skills", skills[0]["source"] if len(skills) == 1 else None)
        return
    xdg_state = os.environ.get("XDG_STATE_HOME")
    lock_path = Path(xdg_state) / "skills" / ".skill-lock.json" if xdg_state else runtime.home_dir() / ".agents" / ".skill-lock.json"
    try:
        lock = manifests.load_json_object(lock_path)
    except (OSError, runtime.DotAiError):
        lock = {}
    owned = lock.get("skills") if lock.get("version") == 3 else None
    owners = owned if isinstance(owned, dict) else {}
    checks: dict[str, str | None] | None = None if runner.dry_run else {}
    for skill in manifest["skills"]:
        if not update_skills and skill_status(skill)[0] and skill_source_owned(skill, owners):
            terminal.say(f"{terminal.badge('OK')} Skills from {skill['source']}: already installed")
            continue
        with skill_installer_runtime(skill, runner, checks) as error:
            if error is not None:
                detail = f"Skills from {skill['source']}: {error}"
                runner.failures.append(detail)
                runner.say(f"{terminal.badge('FAIL')} {detail}")
                if report_update:
                    runner.update_failed("skills", skill["source"])
                continue
            label = f"Reconcile skills from {skill['source']}"
            if runner.planning:
                action = "Refresh" if update_skills else "Install or refresh"
                label = f"{action} {', '.join(skill.get('skills', ['*']))} from {skill['source']}"
            result = runner.run(skill_command(skill), label)
            if report_update:
                if result is not None and result.returncode == 0:
                    runner.update_results.append(f"Refreshed skills: {skill['source']}")
                else:
                    runner.update_failed("skills", skill["source"])


def agent_display_matches(agent: str, display: Any) -> bool:
    if not isinstance(display, str):
        return False
    expected = re.sub(r"[^a-z0-9]", "", agent.lower())
    actual = re.sub(r"[^a-z0-9]", "", display.lower())
    return actual == expected or (
        len(expected) >= 3 and (actual.startswith(expected) or actual.endswith(expected))
    )


def installed_skill_records(agent: str, runner: runtime.Runner, source: str | None = None) -> list[dict[str, Any]] | None:
    raw = runner.output(
        ["npx", "--yes", "skills@latest", "list", "--global", "--agent", agent, "--json"]
    )
    try:
        installed = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return None
    if not isinstance(installed, list) or any(not isinstance(skill, dict) for skill in installed):
        return None
    root = skill_root({"agent": agent}).resolve()
    canonical = skill_root({"agent": "universal"}).resolve()
    records = []
    for skill in installed:
        if source is not None and skill.get("source") != source:
            continue
        if (
            not isinstance(skill.get("name"), str) or not skill["name"]
            or skill.get("scope") not in ("global", "project")
            or not isinstance(skill.get("path"), str) or not skill["path"]
            or "\0" in skill["path"]
            or not isinstance(skill.get("agents"), list)
            or any(not isinstance(display, str) for display in skill["agents"])
        ):
            return None
        if skill["scope"] != "global":
            continue
        if agent != "universal" and not any(agent_display_matches(agent, display) for display in skill["agents"]):
            continue
        path = Path(skill["path"])
        parent = path.parent.resolve()
        if agent == "universal" and parent == skill_root({"agent": "pi"}).resolve() and any(agent_display_matches("pi", display) for display in skill["agents"]):
            continue
        if not path.is_absolute() or path.name in {"", ".", ".."}:
            return None
        if parent not in {root, canonical}:
            # The installer can include other agents despite --agent. Ignore
            # them for verification, but never trust foreign deletion targets.
            if source is not None:
                return None
            continue
        if agent == "universal" and parent != canonical:
            continue
        records.append(skill)
    return records


def retirement_directory(skill: dict[str, Any], record: dict[str, Any]) -> Path:
    """Allow copy retirement only inside the configured agent's unshared root."""
    agent = skill.get("agent", "universal")
    root = skill_root(skill)
    folder = root / Path(record["path"]).name
    if root.resolve() != root or folder.resolve() != folder:
        raise runtime.DotAiError(f"Cannot retire linked skill directory: {folder}")
    if agent == "universal":
        for display in record["agents"]:
            if agent_display_matches("universal", display):
                continue
            # Pi is an existing separately owned root. Unknown agent paths
            # cannot establish that the canonical folder is an independent copy.
            other = skill_root({"agent": "pi"}) / folder.name
            if not agent_display_matches("pi", display) or not other.is_dir() or other.resolve() == folder:
                raise runtime.DotAiError(f"Cannot retire shared or ambiguous skill directory: {folder}")
    return folder


def remove_retired_skills(changes: list[dict[str, Any]], runner: runtime.Runner) -> None:
    runtime_checked = False
    for change in changes:
        before = change["before"]
        after = change["after"]
        if before is None:
            continue
        wanted_before = before.get("skills", ["*"])
        wanted_after = after.get("skills", ["*"]) if after else []
        names_before = set(before.get("checkSkills") or [installed_skill_name(name) for name in wanted_before])
        names_after = set(after.get("checkSkills") or [installed_skill_name(name) for name in wanted_after]) if after else set()
        agent = before.get("agent", "universal")
        same_agent = after is not None and agent == after.get("agent", "universal")
        if same_agent and "*" in wanted_after:
            continue
        if runner.dry_run:
            if "*" in wanted_before:
                terminal.say(f"{terminal.badge('RUN')} Remove retired skills from {before['source']}: installed directories resolved when applied")
                continue
            for name in sorted(names_before - names_after if same_agent else names_before):
                terminal.say(f"{terminal.badge('RUN')} Remove retired {agent} skill directory: {skill_root(before) / name}")
            continue

        if not runtime_checked:
            if not _require_skill_runtime(runner):
                return
            runtime_checked = True
        installed = installed_skill_records(agent, runner, before["source"])
        if installed is None:
            runner.failures.append(f"Unable to list installed skills from {before['source']}")
            terminal.say(f"{terminal.badge('FAIL')} Unable to identify installed skills from {before['source']}")
            continue
        retired = {
            Path(record["path"]).name: record for record in installed
            if ("*" in wanted_before or Path(record["path"]).name in names_before)
            and (not same_agent or Path(record["path"]).name not in names_after)
        }
        if not retired:
            continue
        try:
            # Preflight every directory before removing any. The installer's
            # remove command can affect other agents even with an explicit scope.
            folders = [retirement_directory(before, record) for record in retired.values()]
            for folder in folders:
                terminal.say(f"{terminal.badge('RUN')} Remove retired {agent} skill directory: {folder}")
                if folder.exists():
                    shutil.rmtree(folder)
        except (OSError, runtime.DotAiError) as exc:
            runner.failures.append(str(exc))
            terminal.say(f"{terminal.badge('FAIL')} {exc}")
            continue
        remaining = installed_skill_records(agent, runner)
        if remaining is None:
            runner.failures.append(f"Unable to verify retired skills from {before['source']}")
            terminal.say(f"{terminal.badge('FAIL')} Unable to verify retired skills from {before['source']}")
            continue
        leftover = set(retired).intersection(Path(record["path"]).name for record in remaining)
        leftover.update(folder.name for folder in folders if folder.exists() or folder.is_symlink())
        if leftover:
            detail = f"Retired skills still installed for {agent}: {', '.join(sorted(leftover))}"
            runner.failures.append(detail)
            terminal.say(f"{terminal.badge('FAIL')} {detail}")


def legacy_skill_sources(manifest: dict[str, Any]) -> list[str]:
    return [skill["source"] for skill in manifest["skills"] if skill.get("agent") == "pi"]


def print_legacy_skill_notice(manifest: dict[str, Any]) -> bool:
    sources = legacy_skill_sources(manifest)
    if not sources:
        return False
    terminal.say(f"{terminal.badge('DRIFT')} Legacy Pi skill targets: {', '.join(sources)}")
    terminal.say("  Run 'dotai fix' to review and migrate them to the OMP universal target.")
    return True


def skill_status(skill: dict[str, Any]) -> tuple[bool, str]:
    agent = skill.get("agent", "universal")
    root = skill_root(skill)
    checks = skill.get("checkSkills", [])
    if not checks:
        return False, f"unverified for {agent}: no named skills configured to check"
    if "*" in checks:
        return False, f"unverified for {agent}: wildcard skills cannot be checked"
    if all((root / name / "SKILL.md").is_file() for name in checks):
        environment_ok, detail = omp_config.skill_environment_status(skill.get("ompEnvironment", {}))
        if not environment_ok:
            return False, f"installed for {agent}, but {detail}"
        return True, f"installed for {agent}"
    plugin_cache = runtime.home_dir() / ".codex" / "plugins" / "cache"
    if checks and plugin_cache.is_dir():
        found_elsewhere = all(next(plugin_cache.glob(f"**/skills/{name}/SKILL.md"), None) for name in checks)
        if found_elsewhere:
            return False, f"installed as a Codex plugin, but inactive in OMP; not installed for {agent}"
    return False, f"not installed for {agent}"


def legacy_skill_migration(manifest: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    updated = dict(manifest)
    migrated: list[str] = []
    skills = []
    for skill in manifest["skills"]:
        if skill.get("agent") == "pi":
            migrated.append(skill["source"])
            skills.append({**skill, "agent": "universal"})
        else:
            skills.append(skill)
    updated["skills"] = skills
    return updated, migrated


def fix_legacy_skills(manifest: dict[str, Any], path: Path, runner: runtime.Runner) -> int:
    updated, migrated = legacy_skill_migration(manifest)
    if not migrated:
        terminal.say(f"{terminal.badge('OK')} No legacy Pi-targeted skills found in {path}.")
        return 0

    terminal.say(f"{terminal.heading('Proposed skill migration:')}")
    runner.say(terminal.describe_skill_changes(manifest["skills"], updated["skills"]))
    terminal.say(f"\nMigrates {len(migrated)} skill source(s) from Pi to the OMP universal target.")
    if runner.dry_run:
        terminal.say(f"{terminal.badge('RUN')} Dry run: no manifest changes applied.")
        reconcile_skills(updated, runner)
        return 1 if runner.failures else 0
    try:
        answer = input("Apply these changes and install the migrated skills? [y/N] ")
    except (EOFError, KeyboardInterrupt):
        answer = ""
    if answer.strip().lower() not in {"y", "yes"}:
        terminal.say(f"{terminal.badge('OK')} No changes applied.")
        return 0

    backup = manifests.write_manifest(path, updated, backup=True)
    terminal.say(f"{terminal.badge('OK')} Manifest backup written to {backup}")
    reconcile_skills(updated, runner)
    if runner.failures:
        terminal.say(f"{terminal.styled('Skill migration failed:', 'red', 'bold')}")
        for failure in runner.failures:
            terminal.say(f"  - {failure}")
        return 1
    terminal.say(f"{terminal.styled('Skill migration complete.', 'green', 'bold')}")
    return 0


def installed_skill_name(name: str) -> str:
    """Match the skills installer's directory normalization for named selections."""
    sanitized = re.sub(r"[^a-z0-9._]+", "-", name.lower()).strip(".-")
    return sanitized[:255] or "unnamed-skill"
