"""Coordinate package and integration reconciliation."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from . import health
from . import lsp
from . import manifest as manifests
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
    update_skills: bool = False,
    active_sections: set[str] | None = None,
    preserve_skill_env: bool = False,
    unselected_mcp_servers: dict[str, Any] | None = None,
    guided: bool = False,
) -> int:
    reporting = mode == "update" and not runner.dry_run
    if runner.manifest_path is None and manifest_path != manifests.DEFAULT_MANIFEST:
        runner.manifest_path = manifest_path
    if active_sections is None or "packages" in active_sections:
        if manifest["packages"]:
            runner.plan_section("Packages")
        package_manager.reconcile_packages(manifest, runner, "install" if mode == "apply" else mode, force, include_dependencies)
    if active_sections is None or "extensions" in active_sections:
        if manifest.get("ompExtensions"):
            runner.plan_section("OMP extensions")
        failures_before = len(runner.failures)
        omp_config.reconcile_omp_extensions(manifest, runner)
        if reporting and manifest.get("ompExtensions"):
            extensions = manifest["ompExtensions"]
            if len(runner.failures) > failures_before:
                runner.update_failed("extensions", extensions[0] if len(extensions) == 1 else None)
            else:
                runner.update_results.append("Reconciled: OMP extensions")
    skills_failed = False
    if active_sections is None or "skills" in active_sections:
        if manifest["skills"]:
            runner.plan_section("Skills")
        failures_before = len(runner.failures)
        skill_manager.reconcile_skills(
            manifest, runner, update_skills=mode == "update" or force or update_skills,
            preserve_existing_env=preserve_skill_env, report_update=reporting,
        )
        skills_failed = bool(manifest["skills"]) and len(runner.failures) > failures_before
    if active_sections is None or "plugins" in active_sections:
        if manifest["plugins"] or manifest["marketplaces"]:
            runner.plan_section("Marketplaces and plugins")
        failures_before = len(runner.failures)
        omp_config.reconcile_plugins(manifest, runner, mode)
        if reporting and (manifest["plugins"] or manifest["marketplaces"]):
            if len(runner.failures) > failures_before:
                plugins, marketplaces = manifest["plugins"], manifest["marketplaces"]
                target = None
                if len(plugins) == 1 and len(marketplaces) <= 1:
                    target = plugins[0]["id"]
                elif not plugins and len(marketplaces) == 1:
                    target = marketplaces[0]["name"]
                runner.update_failed("plugins", target)
            else:
                runner.update_results.append("Reconciled: plugin configuration")
    if active_sections is None or "mcp" in active_sections:
        runner.plan_section("MCP")
        failures_before = len(runner.failures)
        try:
            mcp_config.sync_mcp(manifest, runner, unselected_mcp_servers)
        except (OSError, runtime.DotAiError) as exc:
            runner.failures.append(str(exc))
            runner.say(f"{terminal.badge('FAIL')} MCP: {exc}")
        servers = manifest["mcp"]["servers"]
        mcp_failed = len(runner.failures) > failures_before
        if (
            skills_failed and not mcp_failed and not runner.dry_run
            and any(server.get("instructions") is False for server in servers.values())
        ):
            runner.say(
                f"{terminal.badge('UNVERIFIED')} Some MCP server instructions are disabled, "
                "but skill installation failed, so replacement guidance may be missing. "
                f"Fix the skill error and retry {mode} --only skills with the same manifest, "
                "skill targets and refresh options, then restart OMP."
            )
        if reporting:
            if mcp_failed:
                runner.update_failed("mcp", next(iter(servers)) if len(servers) == 1 else None)
            elif servers:
                runner.update_results.append("Reconciled: MCP configuration")
    selections = manifest.get("lsp", {})
    if selections and (active_sections is None or "lsp" in active_sections):
        runner.plan_section("Language servers (LSP)")
        failures_before = len(runner.failures)
        try:
            unhealthy = lsp.reconcile(selections, runner, mode, force)
            if unhealthy and len(runner.failures) == failures_before:
                raise runtime.DotAiError("Some language servers need attention.")
        except (OSError, runtime.DotAiError) as exc:
            runner.failures.append(str(exc))
            runner.say(f"{terminal.badge('FAIL')} LSP: {exc}")
            if reporting:
                runner.update_failed("lsp", next(iter(selections)) if len(selections) == 1 else None)
        else:
            if reporting and len(runner.failures) == failures_before:
                runner.update_results.append("Reconciled: LSP configuration")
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
    if guided and not runner.failures:
        # Packages already verified their results; routing is a separate opt-in.
        checks = {"mcp"}
        if selections:
            checks.add("lsp")
        if manifest["skills"]:
            checks.add("skills")
        if manifest["marketplaces"] or manifest["plugins"]:
            checks.add("plugins")
        if manifest.get("ompExtensions"):
            checks.add("extensions")
        runner.say(terminal.heading("\nChecking integrations:"))
        if not health.print_status(manifest, runner, sections=checks, manifest_path=manifest_path):
            runner.failures.append("Some integrations need attention. Review the checks above before retrying.")
    app_state.save_state(manifest_path, runner, mode, scoped=active_sections is not None)
    if reporting and runner.update_results:
        runner.say(terminal.heading("\nUpdate summary:"))
        for result in runner.update_results:
            runner.say(f"  {result}")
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
