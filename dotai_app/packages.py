"""Package presence, minimum versions, and install/update reconciliation."""

from __future__ import annotations

from pathlib import PurePath
from typing import Any
import re
import subprocess
import sys
from . import manifest as manifests
from . import runtime
from . import terminal


PACKAGE_VERSION_PATTERN = re.compile(r"(?<![\w.])v?(\d+)\.(\d+)(?:\.(\d+))?(?![\w.-])")


_PREREQUISITE_MANAGERS: dict[str, dict[str, Any]] = {
    "windows": {
        "name": "Scoop",
        "binary": "scoop",
        "check": ["scoop", "--version"],
        "install": (
            "$response = Invoke-WebRequest -UseBasicParsing -Uri https://get.scoop.sh -ErrorAction Stop; "
            "$length = $response.Headers['Content-Length']; "
            "if ($response.StatusCode -ne 200 -or "
            '($null -ne $length -and "$length" -ne $response.RawContentLength) -or '
            "[string]::IsNullOrWhiteSpace($response.Content)) { throw 'Incomplete Scoop download' }; "
            "$Global:LASTEXITCODE = 0; "
            "do { Invoke-Expression -Command $response.Content -ErrorAction Stop } while ($false); "
            "if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }"
        ),
        "interactive": False,
        "manual": "Install Scoop from https://scoop.sh/ and retry.",
        "blocked": "Run scoop --version and check whether your PowerShell execution policy permits Scoop.",
    },
    "macos": {
        "name": "Homebrew",
        "binary": "brew",
        "check": ["brew", "--version"],
        "install": (
            "response=$(curl -q -fsSL --proto '=https' -w '%{http_code}' "
            "https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh) || exit $?; "
            'case "$response" in *[![:space:]]*200) ;; '
            '*) echo "Incomplete Homebrew download" >&2; exit 1 ;; esac; '
            'installer=${response%200}; /bin/bash -n -c "$installer" && /bin/bash -c "$installer"'
        ),
        "interactive": True,
        "manual": "Install Homebrew from https://brew.sh/ and retry.",
    },
}


def _steps_use_command(steps: Any, binary: str) -> bool:
    names = {binary, f"{binary}.cmd", f"{binary}.exe", f"{binary}.ps1"}
    pattern = re.compile(
        rf"(?:^|[;|&({{\n])\s*(?:sudo\s+)?(?:[A-Za-z_][A-Za-z0-9_]*=[^\s;|&({{]+\s+)*"
        rf"(?:[^\s;|&({{]*[/\\])?{re.escape(binary)}(?:\.cmd|\.exe|\.ps1)?(?![\w.-])",
        re.I,
    )
    for step in steps or []:
        if isinstance(step, list) and step:
            first = str(step[0]).replace("\\", "/")
            if PurePath(first).name.lower() in names:
                return True
        elif isinstance(step, str) and pattern.search(step):
            return True
    return False


def _ensure_prerequisite_manager(runner: runtime.Runner, manager: dict[str, Any]) -> bool:
    name = manager["name"]
    if runner.succeeds(manager["check"]):
        return True
    if "blocked" in manager and runner.tool_path(manager["binary"]):
        detail = f"{name} was found but could not run. {manager['blocked']}"
        runner.failures.append(detail)
        runner.say(f"{terminal.badge('FAIL')} {detail}")
        return False
    if runner.dry_run:
        runner.run(manager["install"], f"Install {name}", interactive=manager["interactive"])
        return True
    if not sys.stdin.isatty():
        detail = f"{name} is required on {runner.platform} but is not installed ({manager['manual']})"
        runner.failures.append(detail)
        runner.say(f"{terminal.badge('FAIL')} {detail}")
        return False
    try:
        answer = input(f"{name} is required to install packages on {runner.platform}, but was not found. Install {name} now? [y/N] ")
    except (EOFError, KeyboardInterrupt):
        answer = ""
    if answer.strip().lower() not in {"y", "yes"}:
        detail = f"{name} installation declined; required packages on {runner.platform} cannot be installed ({manager['manual']})"
        runner.failures.append(detail)
        runner.say(f"{terminal.badge('FAIL')} {detail}")
        return False
    result = runner.run(manager["install"], f"Install {name}", interactive=manager["interactive"])
    if result is None or result.returncode != 0:
        return False
    if not runner.succeeds(manager["check"]):
        detail = f"{name}: verification failed after installation ({manager.get('blocked', manager['manual'])})"
        runner.failures.append(detail)
        runner.say(f"{terminal.badge('FAIL')} {detail}")
        return False
    return True

def _run_probe(runner: runtime.Runner, command: Any, *, exit_only: bool = False) -> tuple[bool, str, str]:
    if not command:
        return False, "", ""
    runner.secrets.update(terminal.credential_values(runner.env))
    runner.secrets.update(terminal.credential_values(command))
    try:
        result = subprocess.run(
            runner.argv(command), env=runner.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
            cwd=runner.cwd,
        )
        # Verification without a minimum version has always depended on exit status alone.
        errors = "replace" if exit_only else "strict"
        stdout = (result.stdout or b"").decode("utf-8", errors=errors).strip()
        stderr = (result.stderr or b"").decode("utf-8", errors=errors).strip()
    except (OSError, UnicodeError) as exc:
        if runner.verbose:
            runner.say(f"  probe: {runner.display_command(command)}: {terminal.diagnostic(str(exc), runner.secrets)}")
        return False, "", ""
    if runner.verbose:
        runner.say(f"  probe: {runner.display_command(command)} (exit {result.returncode})")
        for name, text in (("stdout", stdout), ("stderr", stderr)):
            detail = terminal.diagnostic(text, runner.secrets)
            if detail:
                runner.say(f"  {name}: {detail}")
    return result.returncode == 0, stdout, stderr

def _evaluate_minimum_version(
    minimum_value: Any, succeeded: bool, stdout: str, stderr: str
) -> tuple[bool, bool, str]:
    minimum = manifests.VERSION_MINIMUM_PATTERN.fullmatch(minimum_value) if isinstance(minimum_value, str) else None
    if not minimum:
        return False, False, "not found"
    version = PACKAGE_VERSION_PATTERN.search(stdout)
    if version:
        output = stdout
    else:
        version = PACKAGE_VERSION_PATTERN.search(stderr)
        output = stderr if version else stdout or stderr
    if not succeeded or not version:
        return False, succeeded, output or "not found"
    actual_parts = tuple(int(part or 0) for part in version.groups())
    minimum_parts = tuple(int(part or 0) for part in minimum.groups())
    return actual_parts >= minimum_parts, True, output


def _probe_package(
    package: dict[str, Any], runner: runtime.Runner, *, verify: bool = False,
) -> tuple[bool, bool, str, str]:
    """Return health, presence, status detail and diagnostic output from one check."""
    command = runtime.selected(package.get("check", []), runner.platform)
    if "minimumVersion" in package:
        if not (isinstance(package["minimumVersion"], str) and manifests.VERSION_MINIMUM_PATTERN.fullmatch(package["minimumVersion"])) or not command:
            return False, False, "not found", ""
        succeeded, stdout, stderr = _run_probe(runner, command)
        return (*_evaluate_minimum_version(package["minimumVersion"], succeeded, stdout, stderr), stderr or stdout)
    succeeded, stdout, stderr = _run_probe(runner, command, exit_only=verify)
    return succeeded, succeeded, stdout if succeeded else "not found", stderr or stdout


def probe_package(package: dict[str, Any], runner: runtime.Runner) -> tuple[bool, bool, str]:
    return _probe_package(package, runner)[:3]


def package_version_check(package: dict[str, Any], runner: runtime.Runner, command: Any) -> tuple[bool, str]:
    minimum_value = package["minimumVersion"]
    if not (isinstance(minimum_value, str) and manifests.VERSION_MINIMUM_PATTERN.fullmatch(minimum_value)) or not command:
        return False, "not found"
    succeeded, stdout, stderr = _run_probe(runner, command)
    healthy, _, detail = _evaluate_minimum_version(minimum_value, succeeded, stdout, stderr)
    return healthy, detail


def package_check(package: dict[str, Any], runner: runtime.Runner) -> bool:
    command = runtime.selected(package.get("check", []), runner.platform)
    if "minimumVersion" in package:
        return package_version_check(package, runner, command)[0]
    return bool(command) and runner.succeeds(command)


def _observed_version(detail: str, diagnostic: str, runner: runtime.Runner) -> str | None:
    for stream in (detail, diagnostic):
        # A bare 1.2 is a version, but numbers inside protocol payloads aren't.
        if "{" in stream or "[" in stream or stream.startswith('"'):
            stream = terminal.omit_structured(stream)
        match = PACKAGE_VERSION_PATTERN.search(terminal.redact(stream, runner.secrets))
        if match:
            return match.group().removeprefix("v")
        if detail is diagnostic:
            break
    return None


def _update_result(name: str, present: bool, before: str | None, after: str | None) -> str:
    if not present:
        return f"Installed: {name}" + (f" {after}" if after else "")
    if not before or not after:
        return f"Checked: {name} (version unknown)"
    if before == after or before + ".0" == after or before == after + ".0":
        return f"Unchanged: {name} {after}"
    return f"Updated: {name} {before} -> {after}"


def reconcile_packages(
    manifest: dict[str, Any],
    runner: runtime.Runner,
    mode: str,
    force: bool = False,
    include_dependencies: bool = False,
    *,
    section: str = "packages",
) -> None:
    manager = _PREREQUISITE_MANAGERS.get(runner.platform)
    manager_ready: bool | None = None
    reporting = mode == "update" and not runner.dry_run
    for package in manifest["packages"]:
        name = package["name"]
        failures_before = len(runner.failures)
        target = name if section == "packages" else package["language"]
        blocked = False
        installed, present, version, diagnostic = _probe_package(package, runner)
        dependency = package.get("updateGroup") == "dependency"
        skipped = mode == "update" and present and dependency and not include_dependencies
        if skipped:
            if reporting:
                runner.update_results.append(f"Skipped dependency: {name}")
            if not installed and (runner.planning or reporting):
                runner.say(f"{terminal.badge('DRIFT')} {name}: dependency update skipped; minimum {package['minimumVersion']} not verified (use --include-dependencies)")
            else:
                runner.say(f"{terminal.badge('OK')} {name}: dependency update skipped (use --include-dependencies)")
        elif mode == "install" and installed and not force:
            runner.say(f"{terminal.badge('OK')} {name}: already installed")
        else:
            operation = "update" if present and (mode == "update" or not installed) else "install"
            steps = runtime.selected(package.get(operation, package.get("install", {})), runner.platform)
            if not steps and operation == "update" and installed:
                runner.say(f"{terminal.badge('OK')} {name}: no managed update required")
            elif not steps:
                runner.failures.append(f"{name}: no {operation} commands for {runner.platform}")
                runner.say(f"{terminal.badge('FAIL')} {name}: unsupported platform {runner.platform}")
                if reporting:
                    runner.update_failed(section, target, dependency=dependency)
                continue
            else:
                if manager is not None and _steps_use_command(steps, manager["binary"]):
                    if manager_ready is None:
                        manager_ready = _ensure_prerequisite_manager(runner, manager)
                    if not manager_ready:
                        badge = "MISSING" if not present else "FAIL"
                        runner.say(f"{terminal.badge(badge)} {name}: {operation} skipped ({manager['name']} unavailable)")
                        if not present:
                            if reporting:
                                runner.update_failed(section, target, dependency=dependency)
                            continue
                        blocked = True
                if not blocked:
                    label = f"Check/update {name}" if operation == "update" else f"Install {name}"
                    if runner.planning and not present:
                        label += " (not detected)"
                    elif runner.planning and "minimumVersion" in package:
                        match = PACKAGE_VERSION_PATTERN.search(version)
                        current = match.group() if match else "unknown"
                        label += f" (current {current}, minimum {package['minimumVersion']})"
                    runtime.run_steps(steps, runner, label)
                    if runner.dry_run and section == "packages":
                        check = runtime.selected(package["check"], runner.platform)
                        if isinstance(check, list) and check:
                            runner.planned_tools.add(check[0])
                            if check[0] == "node":
                                runner.planned_tools.add("npm")
        if package.get("configure"):
            configure_steps = runtime.selected(package["configure"], runner.platform)
            if manager is None or manager_ready is not False or not _steps_use_command(configure_steps, manager["binary"]):
                runtime.run_steps(configure_steps, runner, f"Configure {name}")
            else:
                blocked = True
        if runner.dry_run:
            continue
        healthy, detected, final, cause = _probe_package(package, runner, verify=True)
        if not healthy:
            if detected:
                current = _observed_version(final, cause, runner) or "unknown"
                cause = f"minimum {package['minimumVersion']} not verified (current {current})"
            cause = terminal.diagnostic(
                cause or "no output captured, or the command could not start", runner.secrets, limit=400, lines=3
            )
            runner.failures.append(f"{name}: verification command failed after reconciliation: {cause}")
            runner.say(f"{terminal.badge('FAIL')} {name}: verification failed: {cause}")
            runner.say("  Next step: Run the check command directly or retry with --verbose for sanitized diagnostics.")
        if reporting:
            if blocked or len(runner.failures) > failures_before:
                runner.update_failed(section, target, dependency=dependency and (include_dependencies or not healthy))
            elif not skipped:
                before = _observed_version(version, diagnostic, runner) if present else None
                after = _observed_version(final, cause, runner)
                runner.update_results.append(_update_result(name, present, before, after))
