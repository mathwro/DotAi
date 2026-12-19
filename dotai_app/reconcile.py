"""Coordinate package and integration reconciliation."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from . import mcp as mcp_config
from . import omp as omp_config
from . import packages as package_manager
from . import routing as model_routing
from . import runtime
from . import skills as skill_manager
from . import state as app_state
from . import terminal


def reconcile(
    manifest: dict[str, Any],
    manifest_path: Path,
    runner: runtime.Runner,
    mode: str,
    force: bool = False,
    include_dependencies: bool = False,
    managed_skills: list[dict[str, Any]] | None = None,
    update_skills: bool = False,
    refresh_sources: set[str] | None = None,
    recommended_only: bool = False,
    managed_baseline: dict[str, Any] | None = None,
    active_sections: set[str] | None = None,
    preserve_skill_env: bool = False,
    unselected_mcp_servers: dict[str, Any] | None = None,
) -> int:
    if mode != "sync" and (active_sections is None or "packages" in active_sections):
        if manifest["packages"]:
            runner.plan_section("Packages")
        package_manager.reconcile_packages(manifest, runner, mode, force, include_dependencies)
    if active_sections is None or "extensions" in active_sections:
        if manifest.get("ompExtensions"):
            runner.plan_section("OMP extensions")
        omp_config.reconcile_omp_extensions(manifest, runner)
    if active_sections is None or "skills" in active_sections:
        if manifest["skills"]:
            runner.plan_section("Skills")
        skill_manager.reconcile_skills(
            manifest, runner, update_skills=mode == "update" or force or update_skills,
            refresh_sources=refresh_sources,
            recommended_only=recommended_only,
            preserve_existing_env=preserve_skill_env,
        )
    if active_sections is None or "plugins" in active_sections:
        if manifest["plugins"] or manifest["marketplaces"]:
            runner.plan_section("Marketplaces and plugins")
        omp_config.reconcile_plugins(manifest, runner, "install" if mode == "sync" else mode)
    if active_sections is None or "mcp" in active_sections:
        runner.plan_section("MCP")
        try:
            mcp_config.sync_mcp(manifest, runner, unselected_mcp_servers)
        except (OSError, runtime.DotAiError) as exc:
            runner.failures.append(str(exc))
            runner.say(f"{terminal.badge('FAIL')} MCP: {exc}")
    if runner.planning:
        if active_sections is None:
            runner.plan_section("OMP routing (managed separately)")
            if manifest.get("ompRouting"):
                label, detail = model_routing.omp_routing_status(manifest, runner)
                runner.say(f"{terminal.badge(label)} {detail}")
            else:
                runner.say(f"{terminal.badge('INACTIVE')} optional routing not configured; preview with 'dotai configure omp-routing --dry-run'")
        count = runner.planned_steps
        blocked = f"; blocked by {len(runner.failures)} issue{'s' if len(runner.failures) != 1 else ''}" if runner.failures else ""
        runner.say(f"\n{count} planned step{'s' if count != 1 else ''}{blocked}. No changes applied.")
        return 1 if runner.failures else 0
    app_state.save_state(manifest_path, runner, mode, managed_skills, managed_baseline)
    if runner.failures:
        runner.say(f"\n{terminal.styled('Reconciliation failed:', 'red', 'bold')}")
        for failure in runner.failures:
            runner.say(f"  - {failure}")
        return 1
    if runner.dry_run:
        runner.say(f"\nDotAi {mode} preview complete for {runner.platform}; no changes applied.")
    else:
        runner.say(f"\n{terminal.styled(f'DotAi {mode} complete for {runner.platform}.', 'green', 'bold')}")
    return 0
