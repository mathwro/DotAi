"""Argument parsing and command dispatch."""

from __future__ import annotations

from pathlib import Path
import argparse
import os
import sys
from . import health
from . import integrations
from . import lsp
from . import manifest as manifests
from . import recommendations as skill_recommendations
from . import reconcile as reconciliation
from . import releases
from . import routing as model_routing
from . import runtime
from . import self_update
from . import skills as skill_manager
from . import state as app_state
from . import terminal


class _RootParser(argparse.ArgumentParser):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.groups: dict[str, list[tuple[str, str]]] = {}

    def format_help(self) -> str:
        lines = [
            "DotAi manages your AI development tools, skills and integrations.",
            "", terminal.heading("Quick start:"),
        ]
        for index, (name, hint) in enumerate((
            ("plan", "Preview setup without writing files."),
            ("apply", "Install and configure your stack."),
            ("status", "Check that everything is ready."),
        ), 1):
            example = terminal.styled(f"{self.prog} {name:<8}", "cyan")
            lines.append(f"  {index}. {example}  {hint}")
        for title, commands in self.groups.items():
            lines.extend(("", terminal.heading(f"{title}:")))
            for name, description in commands:
                lines.append(f"  {terminal.styled(name.ljust(16), 'cyan')}  {description}")
        self.description = "\n".join(lines)
        return super().format_help()


def build_parser() -> argparse.ArgumentParser:
    invocation = "python dotai.py" if os.name == "nt" else "./dotai.py"
    parser = _RootParser(
        prog=invocation, add_help=False,
        usage="%(prog)s [options] COMMAND [arguments]",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=f"For options and examples, try {invocation} apply --help.",
    )
    parser.add_argument("-h", "--help", action="store_true", help="Show this help and exit")
    parser.add_argument("--manifest", type=Path, default=manifests.DEFAULT_MANIFEST, help="Stack manifest (default: stack.json)")
    parser.add_argument("--platform", choices=["windows", "wsl", "ubuntu", "arch", "macos", "linux", "unix"], help=argparse.SUPPRESS)
    parser.add_argument("--verbose", action="store_true", help="Show sanitized commands and bounded diagnostic output")
    parser.add_argument(
        "--color",
        choices=["auto", "always", "never"],
        default="auto",
        help="Color output: auto for terminals, always, or never (default: auto)",
    )
    sub = parser.add_subparsers(dest="command", metavar="COMMAND", prog=invocation,
                               parser_class=argparse.ArgumentParser, help=argparse.SUPPRESS)

    def register(group: str, name: str, summary: str, **kwargs) -> argparse.ArgumentParser:
        parser.groups.setdefault(group, []).append((name, summary))
        kwargs.setdefault("description", summary)
        return sub.add_parser(name, **kwargs)

    plan = register("Manage your stack", "plan", "Preview setup or updates without applying changes")
    plan.add_argument(
        "operation", nargs="?", choices=("apply", "update"), default="apply",
        help="Operation to preview (default: apply)",
    )
    apply = register(
        "Manage your stack", "apply", "Install missing tools and synchronize your stack",
        description="Apply stack.json, creating it from the curated example on first use.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=f"Examples:\n  {invocation} apply --only skills\n  {invocation} apply --target Graphify",
    )
    status = register("Check your setup", "status", "Check installed tools and configured integrations")
    register("Check your setup", "doctor", "Diagnose problems and missing prerequisites")
    register("Check your setup", "validate", "Check your stack manifest for errors")
    apply.add_argument("--force", action="store_true", help="Reinstall present tools and refresh skills")
    apply.add_argument("--update-skills", action="store_true", help="Refresh already installed skills")
    update = register(
        "Manage your stack", "update", "Update your stack and review published DotAi changes",
        description="Refresh tools, skills and integrations. In a terminal, an unscoped update first offers "
                    "DotAi releases and curated changes. Scoped and non-interactive runs update only your stack.",
    )
    update.add_argument("--stack-only", action="store_true", help="Skip DotAi upgrades and recommendation review")
    update.add_argument("--include-dependencies", action="store_true", help="Also update installed dependencies")
    recommendations = register("Customize your stack", "recommendations", "Review or adopt changes to the curated stack")
    recommendations.add_argument("action", nargs="?", choices=("apply",), help="Review and adopt selected changes")
    recommendations.add_argument("--only", choices=("skills",), help="Review skill recommendations only")
    recommendations.add_argument("--enforce", action="store_true", help="Include local differences; with --only skills, offer cleanup separately")
    for command, sections in ((plan, "apply"), (apply, "apply"), (update, "update")):
        if command is not plan:
            command.add_argument("--dry-run", action="store_true", help="Preview without applying changes")
        command.add_argument(
            "--only", dest="only_sections", action="append", choices=integrations.COMMAND_SECTIONS[sections],
            help="Restrict execution to selected stack sections; repeatable",
        )
        command.add_argument(
            "--target", dest="targets", action="append", metavar="IDENTIFIER",
            help="Restrict execution to matching declared components; repeatable",
        )
    language = register("Customize your stack", "lsp", "Select language servers and check project navigation")
    commands = language.add_subparsers(dest="action", required=True)
    commands.add_parser("list", help="Show recommended, selected and detected servers")
    commands.add_parser("suggest", help="Suggest servers from files under the current directory")
    for action, description in (
        ("install", "Save selections and install missing servers"),
        ("remove", "Stop managing selections without uninstalling tools or deleting settings"),
    ):
        command = commands.add_parser(action, help=description)
        command.add_argument("languages", nargs="+", metavar="LANGUAGE", type=str.lower)
        command.add_argument("--dry-run", action="store_true")
        if action == "install":
            command.add_argument("--server", help="Choose a specific server for one language")
    check = commands.add_parser("check", help="Inspect project readiness without starting servers")
    check.add_argument("file", type=Path, nargs="?")
    test = commands.add_parser("test", help="Start a server in a trusted project and verify known locations")
    test.add_argument("file", type=Path)
    test.add_argument("--line", type=int, required=True)
    test.add_argument("--symbol", required=True)
    for location in ("definition", "reference"):
        test.add_argument(f"--{location}", metavar="FILE:LINE", required=True)
    configure = register("Customize your stack", "configure", "Set up optional OMP routing after sign-in")
    configure_sub = configure.add_subparsers(dest="configure_target", required=True)
    configure_routing = configure_sub.add_parser("omp-routing", help="Configure OMP multi-provider model routing")
    configure_routing.add_argument("--dry-run", action="store_true")
    configure_routing.add_argument(
        "--primary",
        choices=["anthropic", "openai-codex"],
        help="Interactive primary when both Anthropic and Codex are authenticated",
    )
    register("About", "version", "Show the DotAi version and check for updates")
    register("About", "platform", "Show the detected platform")
    register("Customize your stack", "init", "Create a manifest from the curated example")
    fix = register("Check your setup", "fix", "Review and migrate legacy Pi skills to OMP")
    fix.add_argument("--dry-run", action="store_true", help="Show the migration without changing files or machine state")
    add = register("Customize your stack", "add", "Add a tool, skill, marketplace, plugin or MCP server")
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
    add_mcp.add_argument(
        "--instructions", choices=["true", "false"],
        help="Include server instructions in OMP's prompt; omit to leave the provider setting unmanaged",
    )

    remove = register("Customize your stack", "remove", "Remove an entry and optionally uninstall it")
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
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    terminal.configure_color(args.color)
    if args.help or args.command is None:
        parser.print_help()
        return 0
    only_sections = getattr(args, "only_sections", None)
    targets = getattr(args, "targets", None)
    planning = args.command == "plan"
    mode = args.operation if planning else args.command
    preview = planning or (args.command == "recommendations" and not args.action)
    if args.command == "lsp":
        preview = args.action in ("list", "suggest", "check") or getattr(args, "dry_run", False)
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
        source = args.manifest
        if preview or (args.command == "lsp" and args.action == "test"):
            if not source.exists() and source.resolve() == manifests.DEFAULT_MANIFEST.resolve():
                source = manifests.EXAMPLE_MANIFEST
                terminal.say(f"Using {source.name} without creating {args.manifest}.")
        elif manifests.initialize_default_manifest(args.manifest):
            app_state.record_initialized_baseline(args.manifest)
        manifest = manifests.load_manifest(source, allow_legacy_routing=allow_legacy_routing)
        if args.command == "recommendations" and "managedSections" in manifest:
            raise runtime.DotAiError("Recommendations require a full manifest without 'managedSections'.")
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
    runner = runtime.Runner(platform_name, preview or getattr(args, "dry_run", False), args.verbose, planning=planning)
    if args.manifest != manifests.DEFAULT_MANIFEST:
        runner.manifest_path = args.manifest
    if args.command == "lsp":
        try:
            return lsp.command(args, manifest, runner)
        except (OSError, runtime.DotAiError) as exc:
            runner.say(f"{terminal.badge('FAIL')} {exc}")
            return 2
    is_scoped = bool(only_sections or targets) or (
        mode in integrations.COMMAND_SECTIONS and "managedSections" in manifest
    )
    guided = (
        args.command == "update" and not args.stack_only and not is_scoped and not runner.dry_run
        and sys.stdin.isatty() and sys.stdout.isatty()
    )
    if guided:
        try:
            restarted = self_update.offer(args.manifest, runner, sys.argv[1:] if argv is None else argv)
            if restarted is not None:
                return restarted
            if self_update.published_checkout(releases.VERSION):
                lsp.recommendations(manifest.get("lsp", {}), runner)
                manifest, _, _ = skill_recommendations.review_recommended_stack(
                    manifest, args.manifest, runner, during_update=True
                )
                if runner.failures:
                    return 1
            else:
                runner.say(f"{terminal.badge('INACTIVE')} Skipping curated changes: not a clean published checkout.")
        except (KeyboardInterrupt, EOFError):
            runner.say("Update cancelled.")
            return 1
        except (OSError, runtime.DotAiError) as exc:
            runner.say(f"{terminal.badge('FAIL')} Update stopped: {exc}")
            return 1
    if args.command == "recommendations":
        try:
            if not args.only:
                lsp.recommendations(manifest.get("lsp", {}), runner)
            if args.only == "skills":
                updated, _ = skill_recommendations.review_recommended_skills(manifest, args.manifest, runner, args.enforce)
            else:
                updated, _, _ = skill_recommendations.review_recommended_stack(manifest, args.manifest, runner, args.enforce)
        except (OSError, runtime.DotAiError) as exc:
            terminal.say(f"{terminal.styled('dotai:', 'red', 'bold')} {exc}", file=sys.stderr)
            return 2
        if runner.failures:
            return 1
        if updated != manifest:
            if preview:
                options = (" --only skills" if args.only else "") + (" --enforce" if args.enforce else "")
                runner.say(f"Review with 'dotai recommendations apply{options}'.")
            else:
                runner.say("Run 'dotai plan' to preview and 'dotai apply' to install the selected changes.")
        return 0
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
                manifest, mode, only_sections, targets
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
    if args.command == "apply" and "managedSections" not in manifest:
        releases.print_release_notice(
            persist_cache=not runner.dry_run,
            manifest_path=args.manifest if args.manifest != manifests.DEFAULT_MANIFEST else None,
        )
    if args.command == "status":
        return 0 if health.print_status(manifest, runner, sections=active_sections, manifest_path=args.manifest) else 1
    if args.command == "doctor":
        return 0 if health.doctor(manifest, runner, args.manifest) else 1
    if planning:
        runner.say(terminal.heading(f"Plan: {mode} on {runner.platform}"))
        if not is_scoped:
            try:
                skill_recommendations.print_recommended_stack_notice(manifest, args.manifest)
            except (OSError, runtime.DotAiError) as exc:
                terminal.say(f"{terminal.styled('dotai:', 'red', 'bold')} {exc}", file=sys.stderr)
                return 2
    if mode == "update" and (active_sections is None or "skills" in active_sections):
        skill_manager.print_legacy_skill_notice(manifest)
    return reconciliation.reconcile(
        manifest, args.manifest, runner, mode,
        force=getattr(args, "force", False),
        include_dependencies=getattr(args, "include_dependencies", False),
        update_skills=getattr(args, "update_skills", False),
        active_sections=active_sections,
        preserve_skill_env=preserve_skill_env,
        unselected_mcp_servers=unselected_mcp_servers,
        guided=guided,
    )
