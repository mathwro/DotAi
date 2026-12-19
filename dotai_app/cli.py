"""Argument parsing and command dispatch."""

from __future__ import annotations

from pathlib import Path
import argparse
import os
import sys
from . import health
from . import integrations
from . import manifest as manifests
from . import recommendations as skill_recommendations
from . import reconcile as reconciliation
from . import releases
from . import routing as model_routing
from . import runtime
from . import skills as skill_manager
from . import state as app_state
from . import terminal


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="dotai", description="Install and reconcile a portable AI development stack.")
    parser.add_argument("--manifest", type=Path, default=manifests.DEFAULT_MANIFEST, help="Stack manifest (default: stack.json)")
    parser.add_argument("--platform", choices=["windows", "wsl", "ubuntu", "arch", "macos", "linux", "unix"], help=argparse.SUPPRESS)
    parser.add_argument("--verbose", action="store_true", help="Show sanitized commands and bounded diagnostic output")
    parser.add_argument(
        "--color",
        choices=["auto", "always", "never"],
        default="auto",
        help="Color output: auto for terminals, always, or never (default: auto)",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    install = sub.add_parser("install", help="Install missing components and synchronize configuration")
    install.add_argument("--force", action="store_true", help="Reinstall components already present")
    install.add_argument("--dry-run", action="store_true", help="Print actions without changing the machine")
    install.add_argument(
        "--recommended",
        action="store_true",
        help="Review repository-recommended baseline additions, updates, and removals",
    )
    install.add_argument(
        "--enforce",
        action="store_true",
        help="Propose exact baseline entries for locally differing recommended items",
    )
    install.add_argument(
        "--only",
        dest="only_sections",
        action="append",
        choices=list(integrations.COMMAND_SECTIONS["install"]),
        help="Restrict execution to selected stack sections; repeatable",
    )
    install.add_argument(
        "--target",
        dest="targets",
        action="append",
        metavar="IDENTIFIER",
        help="Restrict execution to matching declared components; repeatable",
    )
    update = sub.add_parser("update", help="Update core components, refresh declared skills, and synchronize configuration")
    update.add_argument("--dry-run", action="store_true")
    update.add_argument(
        "--include-dependencies",
        action="store_true",
        help="Also update installed packages marked as dependencies",
    )
    update.add_argument(
        "--recommended",
        action="store_true",
        help="Review repository-recommended baseline additions, updates, and removals",
    )
    update.add_argument(
        "--enforce",
        action="store_true",
        help="Propose exact baseline entries for locally differing recommended items",
    )
    update.add_argument(
        "--only",
        dest="only_sections",
        action="append",
        choices=list(integrations.COMMAND_SECTIONS["update"]),
        help="Restrict execution to selected stack sections; repeatable",
    )
    update.add_argument(
        "--target",
        dest="targets",
        action="append",
        metavar="IDENTIFIER",
        help="Restrict execution to matching declared components; repeatable",
    )
    sync = sub.add_parser("sync", help="Synchronize skills, plugins, and MCP configuration")
    sync.add_argument("--dry-run", action="store_true")
    sync.add_argument("--update-skills", action="store_true", help="Refresh already installed skills")
    sync.add_argument(
        "--recommended",
        action="store_true",
        help="Review repository-recommended baseline additions, updates, and removals",
    )
    sync.add_argument(
        "--recommended-skills",
        action="store_true",
        help="Review repository-recommended skill additions, updates, and removals",
    )
    sync.add_argument(
        "--enforce",
        action="store_true",
        help="Enforce exact recommendations (and offer user-skill cleanup with --recommended-skills)",
    )
    sync.add_argument(
        "--only",
        dest="only_sections",
        action="append",
        choices=list(integrations.COMMAND_SECTIONS["sync"]),
        help="Restrict execution to selected stack sections; repeatable",
    )
    sync.add_argument(
        "--target",
        dest="targets",
        action="append",
        metavar="IDENTIFIER",
        help="Restrict execution to matching declared components; repeatable",
    )
    configure = sub.add_parser("configure", help="Configure explicit post-authentication integrations")
    configure_sub = configure.add_subparsers(dest="configure_target", required=True)
    configure_routing = configure_sub.add_parser("omp-routing", help="Configure OMP multi-provider model routing")
    configure_routing.add_argument("--dry-run", action="store_true")
    configure_routing.add_argument(
        "--primary",
        choices=["anthropic", "openai-codex"],
        help="Interactive primary when both Anthropic and Codex are authenticated",
    )
    sub.add_parser("version", help="Print the current DotAi version")
    sub.add_parser("init", help="Generate a new manifest from stack.example.json")
    fix = sub.add_parser("fix", help="Review and migrate legacy Pi-targeted skills to OMP")
    fix.add_argument("--dry-run", action="store_true", help="Show the migration without changing files or machine state")
    add = sub.add_parser("add", help="Add a tool, skill, marketplace, plugin, or MCP server to the manifest")
    add_sub = add.add_subparsers(dest="kind", required=True)

    add_tool = add_sub.add_parser("tool", help="Add or replace a command-line tool")
    add_tool.add_argument("name")
    add_tool.add_argument("--check", dest="check_command", required=True, help="Command that exits zero when installed")
    add_tool.add_argument("--install", dest="install_commands", action="append", required=True, metavar="PLATFORM=COMMAND")
    add_tool.add_argument("--update", dest="update_commands", action="append", metavar="PLATFORM=COMMAND")
    add_tool.add_argument("--configure", dest="configure_commands", action="append", metavar="PLATFORM=COMMAND")
    add_tool.add_argument("--minimum-version", metavar="VERSION", help="Minimum major.minor[.patch] version required")
    add_tool.add_argument(
        "--update-group",
        choices=["core", "dependency"],
        default="core",
        help="Whether normal updates include this tool (default: core)",
    )

    add_skill = add_sub.add_parser("skill", help="Add or replace a skills.sh source")
    add_skill.add_argument("source")
    add_skill.add_argument("--agent", default="universal")
    add_skill.add_argument("--skill", dest="skills", action="append")
    add_skill.add_argument("--check-skill", dest="check_skills", action="append")
    add_skill.add_argument(
        "--omp-env", dest="omp_environment", action="append", metavar="NAME=VALUE",
        help="Persistent OMP child-command environment default (simple literals only); repeatable",
    )

    add_marketplace = add_sub.add_parser("marketplace", help="Add or replace an OMP marketplace")
    add_marketplace.add_argument("name")
    add_marketplace.add_argument("source")

    add_plugin = add_sub.add_parser("plugin", help="Add or replace an OMP marketplace plugin")
    add_plugin.add_argument("id")
    add_plugin.add_argument("--scope", choices=["user", "project"], default="user")

    add_mcp = add_sub.add_parser("mcp", help="Add or replace an OMP MCP server")
    add_mcp.add_argument("name")
    mcp_transport = add_mcp.add_mutually_exclusive_group(required=True)
    mcp_transport.add_argument("--url")
    mcp_transport.add_argument("--command", dest="server_command")
    add_mcp.add_argument("--transport", choices=["http", "sse"], default="http")
    add_mcp.add_argument("--arg", dest="server_args", action="append")
    add_mcp.add_argument(
        "--header",
        dest="headers",
        action="append",
        metavar="NAME=VALUE",
        help="HTTP header NAME=VALUE; VALUE may name an environment variable; repeatable",
    )
    add_mcp.add_argument(
        "--env",
        dest="server_env",
        action="append",
        metavar="NAME=VALUE",
        help="stdio environment NAME=VALUE; repeatable",
    )
    add_mcp.add_argument("--cwd", help="Working directory for stdio servers")
    add_mcp.add_argument("--timeout", type=int, metavar="SECONDS", help="Server timeout in non-negative seconds")

    remove = sub.add_parser("remove", help="Remove a tool, skill, marketplace, plugin, or MCP server from the manifest")
    remove_sub = remove.add_subparsers(dest="kind", required=True)

    remove_tool = remove_sub.add_parser("tool", help="Remove a command-line tool from the manifest")
    remove_tool.add_argument("name")
    remove_tool.add_argument("--uninstall", action="store_true", help=argparse.SUPPRESS)
    remove_tool.add_argument("--dry-run", action="store_true", help="Show actions without changing files or machine state")

    remove_skill = remove_sub.add_parser("skill", help="Remove a skills.sh source")
    remove_skill.add_argument("source")
    remove_skill.add_argument("--uninstall", action="store_true", help="Also retire installed skill copies and managed OMP environment defaults")
    remove_skill.add_argument("--dry-run", action="store_true", help="Show actions without changing files or machine state")

    remove_marketplace = remove_sub.add_parser("marketplace", help="Remove an OMP marketplace")
    remove_marketplace.add_argument("name")
    remove_marketplace.add_argument("--uninstall", action="store_true", help="Also remove the marketplace registration from OMP")
    remove_marketplace.add_argument("--dry-run", action="store_true", help="Show actions without changing files or machine state")

    remove_plugin = remove_sub.add_parser("plugin", help="Remove an OMP marketplace plugin")
    remove_plugin.add_argument("id")
    remove_plugin.add_argument("--uninstall", action="store_true", help="Also uninstall the plugin from its configured OMP scope")
    remove_plugin.add_argument("--dry-run", action="store_true", help="Show actions without changing files or machine state")

    remove_mcp = remove_sub.add_parser("mcp", help="Remove an OMP MCP server")
    remove_mcp.add_argument("name")
    remove_mcp.add_argument("--uninstall", action="store_true", help="Also remove the server entry from the managed MCP target file")
    remove_mcp.add_argument("--dry-run", action="store_true", help="Show actions without changing files or machine state")
    status = sub.add_parser("status", help="Show installed and configured components")
    status.add_argument(
        "--only",
        dest="only_sections",
        action="append",
        choices=list(integrations.COMMAND_SECTIONS["status"]),
        help="Restrict status output to selected stack sections; repeatable",
    )
    status.add_argument(
        "--target",
        dest="targets",
        action="append",
        metavar="IDENTIFIER",
        help="Restrict status output to matching declared components; repeatable",
    )
    sub.add_parser("doctor", help="Check commands, configuration, and platform prerequisites")
    sub.add_parser("validate", help="Validate the manifest")
    sub.add_parser("platform", help="Print the detected platform")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    only_sections = getattr(args, "only_sections", None)
    targets = getattr(args, "targets", None)
    is_scoped = bool(only_sections or targets)
    if is_scoped and (
        getattr(args, "recommended", False)
        or getattr(args, "recommended_skills", False)
        or getattr(args, "enforce", False)
    ):
        parser.error("--only and --target cannot be combined with --recommended, --recommended-skills, or --enforce")
    if args.command == "sync" and args.recommended and args.recommended_skills:
        parser.error("--recommended and --recommended-skills cannot be combined")
    if args.command == "sync" and args.enforce and not (args.recommended or args.recommended_skills):
        parser.error("--enforce requires --recommended or --recommended-skills")
    if args.command in {"install", "update"} and args.enforce and not args.recommended:
        parser.error("--enforce requires --recommended")
    terminal.configure_color(args.color)
    if args.platform:
        os.environ["DOTAI_PLATFORM"] = args.platform
    if args.command == "version":
        terminal.say(releases.VERSION)
        releases.print_release_notice(force_refresh=True)
        return 0
    platform_name = runtime.detect_platform()
    if args.command == "platform":
        terminal.say(platform_name)
        return 0
    if args.command == "init":
        try:
            if not manifests.initialize_manifest(args.manifest, allow_custom=True):
                raise runtime.DotAiError(f"Manifest already exists: {args.manifest}")
            app_state.record_initialized_baseline(args.manifest)
        except (OSError, runtime.DotAiError) as exc:
            terminal.say(f"{terminal.styled('dotai:', 'red', 'bold')} {exc}", file=sys.stderr)
            return 2
        return 0
    allow_legacy_routing = (
        args.command == "configure" and args.configure_target == "omp-routing"
    )
    try:
        if manifests.initialize_default_manifest(args.manifest):
            app_state.record_initialized_baseline(args.manifest)
        manifest = manifests.load_manifest(
            args.manifest, allow_legacy_routing=allow_legacy_routing
        )
    except (OSError, runtime.DotAiError) as exc:
        terminal.say(f"{terminal.styled('dotai:', 'red', 'bold')} {exc}", file=sys.stderr)
        return 2
    if args.command == "validate":
        terminal.say(f"{terminal.badge('OK')} Valid manifest: {args.manifest}")
        return 0
    if args.command == "add":
        try:
            return integrations.add_integration(args, manifest, args.manifest)
        except (OSError, runtime.DotAiError) as exc:
            terminal.say(f"{terminal.styled('dotai:', 'red', 'bold')} {exc}", file=sys.stderr)
            return 2
    runner = runtime.Runner(platform_name, getattr(args, "dry_run", False), args.verbose)
    if args.command == "remove":
        try:
            return integrations.remove_integration(args, manifest, args.manifest, runner)
        except (OSError, runtime.DotAiError) as exc:
            terminal.say(f"{terminal.styled('dotai:', 'red', 'bold')} {exc}", file=sys.stderr)
            return 2
    if args.command == "configure":
        try:
            return model_routing.configure_omp_routing(
                manifest, args.manifest, runner, args.primary
            )
        except (OSError, runtime.DotAiError) as exc:
            terminal.say(f"{terminal.styled('dotai:', 'red', 'bold')} {exc}", file=sys.stderr)
            return 2
    if args.command == "fix":
        try:
            return skill_manager.fix_legacy_skills(manifest, args.manifest, runner)
        except (OSError, runtime.DotAiError) as exc:
            terminal.say(f"{terminal.styled('dotai:', 'red', 'bold')} {exc}", file=sys.stderr)
            return 2
    active_sections: set[str] | None = None
    preserve_skill_env = False
    unselected_mcp_servers = None
    if is_scoped:
        try:
            scoped_manifest, active_sections = integrations.scope_manifest(
                manifest, args.command, only_sections, targets
            )
        except runtime.DotAiError as exc:
            terminal.say(f"{terminal.styled('dotai:', 'red', 'bold')} {exc}", file=sys.stderr)
            return 2
        preserve_skill_env = len(scoped_manifest["skills"]) < len(manifest["skills"])
        if targets and "mcp" in active_sections and args.command != "status":
            selected = scoped_manifest["mcp"]["servers"]
            unselected_mcp_servers = {
                name: server for name, server in manifest["mcp"]["servers"].items() if name not in selected
            }
        manifest = scoped_manifest
    if args.command in {"install", "status", "sync"}:
        releases.print_release_notice(persist_cache=not runner.dry_run)
    if args.command == "status":
        return 0 if health.print_status(manifest, runner, sections=active_sections) else 1
    if args.command == "doctor":
        return 0 if health.doctor(manifest, runner) else 1
    managed_skills = None
    managed_baseline = None
    refresh_sources: set[str] = set()
    if args.command == "update" and (active_sections is None or "skills" in active_sections):
        skill_manager.print_legacy_skill_notice(manifest)
    if getattr(args, "recommended", False):
        try:
            old_skills = manifest["skills"]
            manifest, managed_skills, managed_baseline = skill_recommendations.review_recommended_stack(
                manifest, args.manifest, runner, args.enforce, mode=args.command
            )
            if runner.failures:
                return 1
            previous = {skill["source"]: skill for skill in old_skills}
            refresh_sources = {
                skill["source"] for skill in manifest["skills"]
                if previous.get(skill["source"]) != skill
            }
        except (OSError, runtime.DotAiError) as exc:
            terminal.say(f"{terminal.styled('dotai:', 'red', 'bold')} {exc}", file=sys.stderr)
            return 2
    elif args.command == "sync":
        if not args.recommended_skills:
            if not is_scoped:
                try:
                    skill_recommendations.print_recommended_skill_notice(manifest, args.manifest)
                except (OSError, runtime.DotAiError) as exc:
                    terminal.say(f"{terminal.styled('dotai:', 'red', 'bold')} {exc}", file=sys.stderr)
                    return 2
        else:
            try:
                old_skills = manifest["skills"]
                manifest, managed_skills = skill_recommendations.review_recommended_skills(
                    manifest, args.manifest, runner, args.enforce
                )
                if runner.failures:
                    return 1
                previous = {skill["source"]: skill for skill in old_skills}
                refresh_sources = {
                    skill["source"] for skill in manifest["skills"]
                    if previous.get(skill["source"]) != skill
                }
            except (OSError, runtime.DotAiError) as exc:
                terminal.say(f"{terminal.styled('dotai:', 'red', 'bold')} {exc}", file=sys.stderr)
                return 2
    elif args.command in {"install", "update"} and not is_scoped:
        try:
            skill_recommendations.print_recommended_stack_notice(
                manifest, args.manifest, args.command
            )
        except (OSError, runtime.DotAiError) as exc:
            terminal.say(f"{terminal.styled('dotai:', 'red', 'bold')} {exc}", file=sys.stderr)
            return 2
    if args.command == "sync":
        return reconciliation.reconcile(
            manifest, args.manifest, runner, "sync", managed_skills=managed_skills,
            update_skills=args.update_skills, refresh_sources=refresh_sources,
            recommended_only=args.recommended_skills and args.enforce,
            managed_baseline=managed_baseline,
            active_sections=active_sections,
            preserve_skill_env=preserve_skill_env,
            unselected_mcp_servers=unselected_mcp_servers,
        )
    return reconciliation.reconcile(
        manifest,
        args.manifest,
        runner,
        args.command,
        getattr(args, "force", False),
        getattr(args, "include_dependencies", False),
        managed_skills=managed_skills,
        refresh_sources=refresh_sources,
        managed_baseline=managed_baseline,
        active_sections=active_sections,
        preserve_skill_env=preserve_skill_env,
        unselected_mcp_servers=unselected_mcp_servers,
    )
