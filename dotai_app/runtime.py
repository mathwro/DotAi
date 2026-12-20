"""Repository paths, platform selection, and external command execution."""

from __future__ import annotations

from pathlib import Path
from typing import Any
import os
import re
import shutil
import subprocess
import sys
from . import terminal


ROOT = Path(__file__).resolve().parents[1]


PLACEHOLDER = re.compile(r"\{(home|repo|python)\}")


class DotAiError(RuntimeError):
    pass


def home_dir() -> Path:
    return Path(os.environ.get("DOTAI_HOME", Path.home())).expanduser().resolve()


def state_dir() -> Path:
    override = os.environ.get("DOTAI_STATE_DIR")
    if override:
        return Path(override).expanduser().resolve()
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", home_dir() / "AppData" / "Local"))
        return base / "DotAi"
    return Path(os.environ.get("XDG_STATE_HOME", home_dir() / ".local" / "state")) / "dotai"


def expand_path(value: str) -> Path:
    if value == "~":
        return home_dir()
    if value.startswith("~/") or value.startswith("~\\"):
        return home_dir() / value[2:]
    return Path(os.path.expandvars(value)).expanduser()


def detect_platform() -> str:
    override = os.environ.get("DOTAI_PLATFORM")
    if override:
        return override
    if os.name == "nt":
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    proc_version = Path("/proc/version")
    if proc_version.exists() and "microsoft" in proc_version.read_text(errors="ignore").lower():
        return "wsl"
    if Path("/etc/arch-release").exists():
        return "arch"
    release = Path("/etc/os-release")
    text = release.read_text(errors="ignore").lower() if release.exists() else ""
    if "ubuntu" in text or "debian" in text:
        return "ubuntu"
    return "linux"


def platform_keys(name: str) -> list[str]:
    aliases = {
        "wsl": ["wsl", "ubuntu", "linux", "default"],
        "ubuntu": ["ubuntu", "linux", "default"],
        "arch": ["arch", "linux", "default"],
        "macos": ["macos", "unix", "default"],
        "windows": ["windows", "default"],
        "linux": ["linux", "default"],
    }
    return aliases.get(name, [name, "default"])


def selected(value: Any, platform_name: str) -> Any:
    if not isinstance(value, dict):
        return value
    for key in platform_keys(platform_name):
        if key in value:
            return value[key]
    return []


class Runner:
    def __init__(self, platform_name: str, dry_run: bool = False, verbose: bool = False, *, planning: bool = False):
        self.platform = platform_name
        self.planning = planning
        self.planned_steps = 0
        self.planned_tools: set[str] = set()
        self.dry_run = dry_run or planning
        self.verbose = verbose
        self.failures: list[str] = []
        self.update_results: list[str] = []
        self.manifest_path: Path | None = None
        self.cwd: Path | None = None
        self.env = os.environ.copy()
        self.secrets: set[str] = set()
        self._omp_config_cache: dict[str, dict[str, Any]] | None = None
        if self.platform == "macos":
            brew_prefix = os.environ.get("HOMEBREW_PREFIX")
            brew_candidates = ([Path(brew_prefix) / "bin"] if brew_prefix else []) + [
                Path("/opt/homebrew/bin"),
                Path("/usr/local/bin"),
            ]
        else:
            brew_candidates = []
        candidates = [
            *brew_candidates,
            home_dir() / ".local" / "bin",
            home_dir() / ".cargo" / "bin",
            home_dir() / ".bun" / "bin",
            Path(os.environ.get("SCOOP", home_dir() / "scoop")) / "shims",
            Path(os.environ.get("APPDATA", "")) / "npm",
        ]
        self.env["PATH"] = os.pathsep.join(str(path) for path in candidates if str(path) != ".") + os.pathsep + self.env.get("PATH", "")

    def _format(self, value: str) -> str:
        values = {"home": str(home_dir()), "repo": str(ROOT), "python": sys.executable}
        return PLACEHOLDER.sub(lambda match: values[match.group(1)], value)

    def tool_path(self, name: str) -> str | None:
        # Windows shutil.which can prepend the calling project's cwd even with
        # an explicit PATH on Python 3.10/3.11. Only consider named directories.
        if os.name != "nt":
            return shutil.which(name, path=self.env["PATH"])
        suffixes = ("",) if Path(name).suffix else (".exe", ".cmd", ".bat")
        for directory in self.env["PATH"].split(os.pathsep):
            if os.path.isabs(directory):
                for suffix in suffixes:
                    path = os.path.join(directory, name + suffix)
                    if os.path.isfile(path):
                        return path
        return None

    def argv(self, command: str | list[str]) -> list[str]:
        if isinstance(command, str):
            text = self._format(command)
            if self.platform == "windows":
                return ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", text]
            return ["/bin/sh", "-c", text]
        argv = [self._format(str(part)) for part in command]
        if self.platform == "windows" and argv:
            # CreateProcess neither applies PATHEXT (scoop.cmd, npx.cmd) nor searches the child's PATH.
            if self.cwd is not None and not os.path.isabs(argv[0]):
                resolved = self.tool_path(argv[0])
                if not resolved:
                    raise FileNotFoundError(argv[0])
                argv[0] = resolved
            else:
                argv[0] = shutil.which(argv[0], path=self.env["PATH"]) or argv[0]
        return argv

    def say(self, text: str) -> None:
        terminal.say(text, secrets=self.secrets | set(terminal.credential_values(self.env)))

    def update_failed(self, section: str, target: str | None = None, *, dependency: bool = False) -> None:
        if target is None:
            # A section may be a subset selected by several --target arguments.
            hint = f"repeat update --only {section} with the original --manifest and --target options, if any"
        else:
            hint = terminal.command_hint(
                self.manifest_path, "update", section, target, include_dependencies=dependency,
            )
        self.update_results.append(f"{terminal.badge('FAIL')} {target or section}  Retry: {hint}")

    def plan_section(self, title: str) -> None:
        if self.planning:
            self.say(terminal.heading(f"\n{title}:"))

    def plan_step(self, label: str) -> None:
        self.planned_steps += 1
        self.say(f"{terminal.badge('RUN')} {label}")

    def display_command(self, command: str | list[str]) -> str:
        values = terminal.credential_values(self.env) + terminal.credential_values(command)
        if isinstance(command, str):
            return terminal.diagnostic(command, values, tail=False)
        return terminal.diagnostic(" ".join(terminal.omit_structured(str(part)) for part in command), values, tail=False)

    def _diagnostics(self, result: subprocess.CompletedProcess[str]) -> None:
        for stream in ("stdout", "stderr"):
            detail = terminal.diagnostic(getattr(result, stream) or "", self.secrets)
            if detail:
                self.say(f"  {stream}: {detail}")

    def _failure(self, label: str, detail: str, required: bool) -> None:
        detail = terminal.redact(detail, self.secrets)
        failure = terminal.redact(f"{label}: {detail}", self.secrets)
        if required:
            self.failures.append(failure)
        self.say(f"{terminal.badge('FAIL')} {failure}")
        lowered = detail.lower()
        if "permission" in lowered or "access denied" in lowered:
            hint = "Check the target's permissions and the tool's required privileges, then retry."
        elif "not found" in lowered or "no such file" in lowered:
            hint = "Check that the tool is installed and available on PATH, then retry."
        elif any(word in lowered for word in ("unauthorized", "authentication", "forbidden")):
            hint = "Authenticate with the upstream tool, then retry."
        else:
            hint = "Review the cause above and retry with --verbose for sanitized diagnostics."
        self.say(f"  Next step: {hint}")

    def run(self, command: str | list[str], label: str, *, capture: bool = False, required: bool = True, interactive: bool = False) -> subprocess.CompletedProcess[str] | None:
        if interactive and capture:
            raise ValueError("Interactive commands cannot capture protocol output")
        self.secrets.update(terminal.credential_values(self.env))
        self.secrets.update(terminal.credential_values(command))
        if self.planning:
            self.plan_step(label)
            return None
        self.say(f"{terminal.badge('RUN')} {label}" + (" (dry run)" if self.dry_run else ""))
        if self.verbose:
            self.say(f"  command: {self.display_command(command)}")
        if self.dry_run:
            return None
        self._omp_config_cache = None
        try:
            result = subprocess.run(
                self.argv(command),
                env=self.env,
                encoding="utf-8",
                errors="replace",
                stdin=None if interactive else subprocess.DEVNULL,
                cwd=self.cwd,
                stdout=None if interactive else subprocess.PIPE,
                stderr=None if interactive else subprocess.PIPE,
                check=False,
            )
        except OSError as exc:
            detail = f"command not found: {command[0]}" if isinstance(exc, FileNotFoundError) and isinstance(command, list) else str(exc)
            self._failure(label, detail, required)
            return None
        if result.returncode != 0:
            raw_cause = (result.stderr or "").strip() or (result.stdout or "").strip() or "No diagnostic output was captured."
            cause = terminal.diagnostic(raw_cause, self.secrets, limit=400, lines=3)
            self._failure(label, f"exit {result.returncode}: {cause}", required)
        if self.verbose and not interactive:
            self._diagnostics(result)
        if self.platform == "windows":
            self._refresh_windows_path()
        return result

    def _refresh_windows_path(self) -> None:
        script = (
            "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false); "
            "[Environment]::GetEnvironmentVariable('Path','Machine')+';'+"
            "[Environment]::GetEnvironmentVariable('Path','User')"
        )
        try:
            result = subprocess.run(
                ["powershell.exe", "-NoProfile", "-Command", script],
                encoding="utf-8",
                errors="replace",
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                check=False,
            )
            if result.returncode == 0 and result.stdout.strip():
                registered = result.stdout.strip().split(os.pathsep)
                inherited = self.env["PATH"].split(os.pathsep)
                self.env["PATH"] = os.pathsep.join(registered + [path for path in inherited if path not in registered])
        except OSError:
            pass

    def succeeds(self, command: str | list[str]) -> bool:
        try:
            return subprocess.run(
                self.argv(command), env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
                cwd=self.cwd,
            ).returncode == 0
        except OSError:
            return False

    def output(self, command: str | list[str]) -> str:
        self.secrets.update(terminal.credential_values(self.env))
        self.secrets.update(terminal.credential_values(command))
        try:
            result = subprocess.run(
                self.argv(command),
                env=self.env,
                cwd=self.cwd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            raw_stdout = result.stdout
            raw_stderr = result.stderr
            stdout = raw_stdout.decode("utf-8") if isinstance(raw_stdout, bytes) else (raw_stdout or "")
            stderr = raw_stderr.decode("utf-8", errors="replace") if isinstance(raw_stderr, bytes) else (raw_stderr or "")
            if self.verbose:
                self.say(f"  probe: {self.display_command(command)} (exit {result.returncode})")
                self._diagnostics(subprocess.CompletedProcess(result.args, result.returncode, stdout, stderr))
            return stdout.strip() if result.returncode == 0 else ""
        except (OSError, UnicodeError) as exc:
            if self.verbose:
                self.say(f"  probe: {self.display_command(command)}: {terminal.diagnostic(str(exc), self.secrets)}")
            return ""


def run_steps(steps: Any, runner: Runner, label: str) -> None:
    for index, step in enumerate(steps or [], start=1):
        step_label = label if runner.planning and len(steps) == 1 else f"{label} ({index}/{len(steps)})"
        if isinstance(step, (str, list)):
            runner.run(step, step_label)
        else:
            runner.failures.append(f"{step_label}: invalid command entry")
