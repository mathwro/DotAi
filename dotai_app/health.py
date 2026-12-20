"""Read-only stack status and platform diagnostics."""

from __future__ import annotations

from pathlib import Path
from typing import Any
import os
import re
from . import lsp
from . import manifest as manifests
from . import mcp as mcp_config
from . import omp as omp_config
from . import packages as package_manager
from . import recommendations
from . import releases
from . import routing as model_routing
from . import runtime
from . import skills as skill_manager
from . import state as app_state
from . import terminal


def _recommendation_summary(manifest: dict[str, Any], manifest_path: Path) -> tuple[bool, str]:
    try:
        _, changes, conflicts, preserved = recommendations.recommended_stack_plan(manifest, manifest_path)
    except (OSError, runtime.DotAiError):
        return False, "Curated recommendations unavailable (local checkout)"
    count = len(changes)
    label = "UPDATE" if count else "DRIFT" if conflicts else "OK"
    summary = f"{terminal.badge(label)} {count} curated recommendation{'s' if count != 1 else ''} available (local checkout)"
    if preserved:
        summary += f"; MCP servers with personal settings: {len(preserved)}"
    if conflicts:
        path = manifest_path if manifest_path != manifests.DEFAULT_MANIFEST else None
        summary += f"; unresolved conflicts: {len(conflicts)} — see {terminal.command_hint(path, 'recommendations')}"
    return bool(count), summary


def _component_counts(manifest: dict[str, Any]) -> str:
    def count(n: int, name: str) -> str:
        return f"{n} {name}{'s' if n != 1 else ''}"

    sources = manifest["skills"]
    skills = count(len(sources), "skill source")
    if sources and all(skill.get("skills") and "*" not in skill["skills"] for skill in sources):
        skills = f"{count(sum(len(skill['skills']) for skill in sources), 'skill')} from {count(len(sources), 'source')}"
    counts = [
        count(len(manifest["packages"]), "package"), skills,
        count(len(manifest["mcp"]["servers"]), "MCP server"),
        count(len(manifest.get("ompExtensions", [])), "extension"),
    ]
    if manifest.get("lsp"):
        counts.append(count(len(set(manifest["lsp"].values())), "language server"))
    for section, label in (("marketplaces", "marketplace"), ("plugins", "plugin")):
        if manifest[section]:
            counts.append(count(len(manifest[section]), label))
    return ", ".join(counts)


def _print_package(package: dict[str, Any], runner: runtime.Runner, path: Path | None) -> bool:
    healthy, present, version = package_manager.probe_package(package, runner)
    name = package["name"]
    if healthy:
        runner.say(f"  {terminal.badge('OK')} {name}: {version.splitlines()[0] if version else 'installed'}")
        return True
    if present:
        match = package_manager.PACKAGE_VERSION_PATTERN.search(version)
        current = match.group() if match else "version unknown"
        runner.say(f"  {terminal.badge('DRIFT')} {name}: {current}; requires {package['minimumVersion']} or newer")
    else:
        runner.say(f"  {terminal.badge('MISSING')} {name}: not found")
    hint = terminal.command_hint(
        path, "update" if present else "apply", "packages", name,
        include_dependencies=present and package.get("updateGroup") == "dependency",
    )
    runner.say(f"    Fix: {hint}")
    return False


def print_status(
    manifest: dict[str, Any],
    runner: runtime.Runner,
    sections: set[str] | None = None,
    *,
    manifest_path: Path | None = None,
    maintenance: bool = True,
) -> bool:
    healthy = True
    path = manifest_path if manifest_path != manifests.DEFAULT_MANIFEST else None
    overview = maintenance and sections is None and manifest_path is not None
    runner.say(f"{terminal.heading('Platform:')} {runner.platform}")
    if overview:
        runner.say(terminal.heading("Maintenance:"))
        newer, release = releases.release_status(persist_cache=not runner.dry_run)
        runner.say(f"  {release}")
        pending, baseline = _recommendation_summary(manifest, manifest_path)
        runner.say(f"  {baseline}")
        last = app_state.last_full_update(manifest_path, runner.platform)
        when = last.strftime("%Y-%m-%d %H:%M UTC") if last else "not recorded"
        runner.say(f"  Last successful full update: {when}")
        if newer or pending:
            runner.say(f"  Review updates: {terminal.command_hint(path, 'update')}")
        runner.say("")
    if sections is None or "packages" in sections:
        runner.say(terminal.heading("Packages:"))
        for package in manifest["packages"]:
            healthy &= _print_package(package, runner, path)
    if (sections is None and manifest["skills"]) or (sections is not None and "skills" in sections):
        runner.say(terminal.heading("Skills:"))
        for skill in manifest["skills"]:
            installed, detail = skill_manager.skill_status(skill)
            legacy = skill.get("agent") == "pi"
            healthy &= installed and not legacy
            if legacy and installed:
                label = "DRIFT"
            elif installed:
                label = "OK"
            elif detail.startswith("unverified for "):
                label = "UNVERIFIED"
            elif detail.startswith("installed as"):
                label = "INACTIVE"
            else:
                label = "MISSING"
            runner.say(f"  {terminal.badge(label)} {skill['source']}: {detail}")
            if legacy and manifest_path is not None:
                runner.say(f"    Legacy Pi target; review migration: {terminal.command_hint(path, 'fix')}")
            elif label == "UNVERIFIED":
                runner.say("    Set checkSkills to the installed skill directory names in the manifest.")
            elif not installed:
                runner.say(f"    Fix: {terminal.command_hint(path, 'apply', 'skills', skill['source'])}")
        if manifest_path is None:
            skill_manager.print_legacy_skill_notice(manifest)
    if sections is None or "plugins" in sections:
        if manifest["marketplaces"]:
            runner.say(terminal.heading("Marketplaces:"))
            registry = runtime.home_dir() / ".omp" / "marketplaces.json"
            for marketplace in manifest["marketplaces"]:
                installed = omp_config.registry_contains(registry, marketplace["name"])
                healthy &= installed
                label = "OK" if installed else "MISSING"
                runner.say(f"  {terminal.badge(label)} {marketplace['name']}")
                if not installed:
                    runner.say(f"    Fix: {terminal.command_hint(path, 'apply', 'plugins', marketplace['name'])}")
        if manifest["plugins"]:
            runner.say(terminal.heading("Plugins:"))
            for plugin in manifest["plugins"]:
                registry = (
                    runtime.ROOT / ".omp" / "plugins" / "installed_plugins.json"
                    if plugin.get("scope") == "project"
                    else runtime.home_dir() / ".omp" / "plugins" / "installed_plugins.json"
                )
                installed = omp_config.registry_contains(registry, plugin["id"])
                healthy &= installed
                label = "OK" if installed else "MISSING"
                runner.say(f"  {terminal.badge(label)} {plugin['id']}")
                if not installed:
                    runner.say(f"    Fix: {terminal.command_hint(path, 'apply', 'plugins', plugin['id'])}")
        elif sections is not None and not manifest["marketplaces"]:
            runner.say(f"{terminal.heading('Plugins:')}\n  {terminal.badge('OK')} no managed marketplaces or plugins")
    if sections is None or "extensions" in sections:
        if manifest.get("ompExtensions") or sections is not None:
            extensions_ok, detail = omp_config.omp_extension_status(manifest, runner)
            healthy &= extensions_ok
            label = "OK" if extensions_ok else "MISSING"
            runner.say(f"{terminal.heading('OMP extensions:')}\n  {terminal.badge(label)} {detail}")
            if not extensions_ok:
                if detail.startswith("source missing:"):
                    runner.say("    Restore the missing extension source before restarting OMP.")
                else:
                    runner.say(f"    Check registration: {terminal.command_hint(path, 'plan', 'extensions')}")
    if sections is None or "routing" in sections:
        if manifest.get("ompRouting"):
            label, detail = model_routing.omp_routing_status(manifest, runner)
            healthy &= label == "OK"
            runner.say(f"{terminal.heading('OMP routing:')}\n  {terminal.badge(label)} {detail}")
        else:
            hint = terminal.command_hint(path, "configure omp-routing --dry-run")
            runner.say(f"{terminal.heading('OMP routing:')}\n  {terminal.badge('INACTIVE')} optional routing not configured; preview with {hint}")
    if sections is None or "mcp" in sections:
        mcp_ok, detail = mcp_config.mcp_status(manifest, runner.platform)
        healthy &= mcp_ok
        label = "OK" if mcp_ok else "DRIFT"
        runner.say(f"{terminal.heading('MCP:')}\n  {terminal.badge(label)} {detail}")
        if not mcp_ok:
            runner.say(f"    Check configuration: {terminal.command_hint(path, 'plan', 'mcp')}")
    selections = manifest.get("lsp", {})
    if (sections is None and selections) or (sections is not None and "lsp" in sections):
        runner.say(terminal.heading("Language servers (LSP):"))
        if selections:
            try:
                healthy &= lsp.health(selections, runner) == 0
            except (OSError, runtime.DotAiError) as exc:
                healthy = False
                runner.say(f"  {terminal.badge('FAIL')} LSP: {exc}")
        else:
            runner.say(f"  {terminal.badge('OK')} no managed language servers")
    if overview:
        runner.say(f"\n{terminal.heading('Summary:')}\n  {_component_counts(manifest)}")
        if healthy:
            runner.say(f"  {terminal.badge('OK')} All managed components are healthy.")
        else:
            runner.say(f"  {terminal.badge('FAIL')} Some managed components need attention.")
    return healthy


def writable_parent(path: Path) -> bool:
    parent = path.parent
    while not parent.exists() and parent != parent.parent:
        parent = parent.parent
    return os.access(parent, os.W_OK)


_UPPER_ENV_REF = re.compile(r"^[A-Z_][A-Z0-9_]*$")


def _path_entries(raw_path: str) -> set[str]:
    entries: set[str] = set()
    for entry in raw_path.split(os.pathsep):
        if entry:
            try:
                entries.add(os.path.normcase(str(Path(entry).expanduser().resolve())))
            except OSError:
                entries.add(os.path.normcase(entry))
    return entries


def _declares_modern_web_guidance(manifest: dict[str, Any]) -> bool:
    for skill in manifest.get("skills", []):
        source = skill_manager.github_repository_source(skill.get("source")) or str(skill.get("source", "")).lower()
        selected = skill.get("skills", [])
        checks = skill.get("checkSkills", [])
        if (
            source == "googlechrome/modern-web-guidance"
            or "modern-web-guidance" in selected
            or "modern-web-guidance" in checks
        ):
            return True
    return False


def _mcp_env_references(manifest: dict[str, Any]) -> list[tuple[str, str]]:
    refs: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    servers = manifest.get("mcp", {}).get("servers", {})
    for server_name, server in servers.items():
        if not isinstance(server, dict):
            continue
        for section in ("headers", "env"):
            mapping = server.get(section)
            if not isinstance(mapping, dict):
                continue
            for key, value in mapping.items():
                if (
                    isinstance(key, str)
                    and isinstance(value, str)
                    and _UPPER_ENV_REF.fullmatch(value)
                    and (key == value or bool(terminal._SECRET_NAME.search(key)))
                    and (server_name, value) not in seen
                ):
                    seen.add((server_name, value))
                    refs.append((server_name, value))
    return refs


def _backup_files_for(target: Path) -> set[Path]:
    parent = target.parent
    if not parent.is_dir():
        return set()
    try:
        return {path.resolve() for path in parent.glob(f"{target.name}.bak.*") if path.is_file()}
    except OSError:
        return set()


def doctor(manifest: dict[str, Any], runner: runtime.Runner, manifest_path: Path | None = None) -> bool:
    sections = set(manifest["managedSections"]) if "managedSections" in manifest else None
    healthy = print_status(manifest, runner, sections, manifest_path=manifest_path, maintenance=False)
    privacy = omp_config.hide_secrets_status(manifest, runner)
    if privacy is not None:
        label, detail = privacy
        healthy &= label == "OK"
        runner.say(f"{terminal.heading('OMP privacy:')}\n  {terminal.badge(label)} Hide Secrets. {detail}")
    target, _ = mcp_config.desired_mcp(manifest)
    writable = writable_parent(target)
    healthy &= writable
    runner.say(f"{terminal.heading('Config target:')}\n  {terminal.badge('OK' if writable else 'FAIL')} writable parent for {target}")
    manager_checks = {
        "windows": ["scoop", "--version"],
        "macos": ["brew", "--version"],
        "ubuntu": ["apt-get", "--version"],
        "wsl": ["apt-get", "--version"],
        "arch": ["pacman", "--version"],
    }
    manager = manager_checks.get(runner.platform)
    if manager:
        available = runner.succeeds(manager)
        healthy &= available
        runner.say(f"{terminal.heading('Package manager:')}\n  {terminal.badge('OK' if available else 'FAIL')} {manager[0]}")
    if runner.platform != "windows":
        local_bin = runtime.home_dir() / ".local" / "bin"
        try:
            has_entries = local_bin.is_dir() and any(
                entry.is_file() and os.access(entry, os.X_OK) for entry in local_bin.iterdir()
            )
        except OSError:
            has_entries = False
        if has_entries:
            normalized_local = os.path.normcase(str(local_bin.resolve()))
            if normalized_local not in _path_entries(os.environ.get("PATH", "")):
                healthy = False
                runner.say(
                    f"{terminal.heading('Shell PATH:')}\n  {terminal.badge('DRIFT')} {local_bin} is missing from your shell PATH; tools installed there will not be found outside DotAi"
                )
    if manifest["skills"]:
        checks: dict[str, str | None] = {}
        sources: dict[str | None, list[str]] = {}
        for skill in manifest["skills"]:
            with skill_manager.skill_installer_runtime(skill, runner, checks) as error:
                sources.setdefault(error, []).append(skill["source"])
        runner.say(terminal.heading("Skill installer:"))
        for error, names in sources.items():
            healthy &= error is None
            detail = error or f"Skills CLI: Node.js >= {skill_manager.SKILLS_NODE_MINIMUM} and npx available"
            runner.say(f"  {terminal.badge('FAIL' if error else 'OK')} {detail} ({', '.join(names)})")
    if _declares_modern_web_guidance(manifest):
        node_ok, node_detail = package_manager.package_version_check(
            {"minimumVersion": "22.0"}, runner, ["node", "--version"]
        )
        healthy &= node_ok
        first_line = node_detail.splitlines()[0] if node_detail else "not found"
        if node_ok:
            runner.say(
                f"{terminal.heading('Skill runtime:')}\n  {terminal.badge('OK')} Modern Web Guidance Node.js 22+ requirement satisfied ({first_line})"
            )
        else:
            runner.say(
                f"{terminal.heading('Skill runtime:')}\n  {terminal.badge('FAIL')} Modern Web Guidance requires Node.js 22+ (found: {first_line})"
            )
    conflicting_skill_env: list[str] = []
    seen_skill_env: set[str] = set()
    for skill in manifest.get("skills", []):
        for key, declared in skill.get("ompEnvironment", {}).items():
            inherited = os.environ.get(key)
            if inherited and inherited != declared and key not in seen_skill_env:
                seen_skill_env.add(key)
                conflicting_skill_env.append(key)
    if conflicting_skill_env:
        healthy = False
        runner.say(
            f"{terminal.heading('Skill environment:')}\n  {terminal.badge('DRIFT')} inherited shell environment overrides managed OMP defaults: {', '.join(sorted(conflicting_skill_env))}"
        )
    mcp_refs = _mcp_env_references(manifest)
    if mcp_refs:
        unset_refs = [f"{server} ({var})" for server, var in mcp_refs if not (var in os.environ and bool(os.environ[var]))]
        if unset_refs:
            runner.say(
                f"{terminal.heading('MCP environment:')}\n  {terminal.badge('INACTIVE')} unset environment variable reference(s): {', '.join(unset_refs)}"
            )
        else:
            runner.say(
                f"{terminal.heading('MCP environment:')}\n  {terminal.badge('OK')} {len(mcp_refs)} referenced environment variable(s) set in shell"
            )
    backups: set[Path] = set()
    for watched in (target, runtime.home_dir() / ".omp" / "agent" / ".env", manifests.DEFAULT_MANIFEST):
        backups.update(_backup_files_for(watched))
    if backups:
        runner.say(
            f"{terminal.heading('Backups:')}\n  {terminal.badge('INACTIVE')} {len(backups)} backup file(s) retained (*.bak.*); review and prune old copies after rotating credentials"
        )
    return healthy
