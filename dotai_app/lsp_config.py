"""Add only required OMP server overrides to the active user profile."""

import json
import os
import re
import stat
import tempfile
from pathlib import Path

from . import lsp_catalog, manifest, runtime, terminal


def agent_dir() -> Path:
    profile = os.environ.get("OMP_PROFILE", os.environ.get("PI_PROFILE", "")).strip()
    root = runtime.home_dir() / (os.environ.get("PI_CONFIG_DIR") or ".omp")
    if profile and profile != "default":
        if (not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", profile) or profile.endswith(".")
                or re.match(r"(?:con|prn|aux|nul|com\d|lpt\d)(?:\.|$)", profile)):
            raise runtime.DotAiError("Invalid OMP profile; correct OMP_PROFILE or PI_PROFILE")
        return root / "profiles" / profile / "agent"
    override = os.environ.get("PI_CODING_AGENT_DIR")
    return runtime.expand_path(override).absolute() if override else root / "agent"


def _unique_object(pairs: list) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate keys")
    return result


def _read(path: Path) -> dict:
    if path.is_symlink():
        raise runtime.DotAiError(f"Review symlink {path}; configure its target manually")
    try:
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_object)
        if isinstance(data, dict) and isinstance(data.get("servers", {}), dict):
            return data
    except (ValueError, RecursionError):
        pass
    if path.suffix != ".json":
        raise runtime.DotAiError(f"Cannot safely merge YAML in {path}; convert its server overrides to JSON")
    raise runtime.DotAiError(f"Correct {path}: expected a UTF-8 JSON object with unique keys and a server map")


def _write(path: Path, data: dict, runner: runtime.Runner) -> None:
    payload = json.dumps(data, indent=2, allow_nan=False) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        backup = manifest.backup_manifest(path)
        runner.say(f"{terminal.badge('OK')} LSP: backup written to {backup}")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(payload)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _sync(selections: dict, runner: runtime.Runner, *, apply: bool) -> tuple[int, bool]:
    if not selections:
        return 0, False
    servers = lsp_catalog.catalog()["servers"]
    required = {name: servers[name]["config"] for name in selections.values() if servers[name].get("config")}
    if not required:
        return 0, False

    def report(detail: str) -> None:
        if apply:
            runner.failures.append(detail)
        runner.say(f"{terminal.badge('DRIFT')} {detail}")

    try:
        directory = agent_dir()
        for parent in (directory, *directory.parents):
            if parent == runtime.home_dir():
                break
            if parent.is_symlink() or (os.name == "nt" and parent.exists()
                                       and parent.stat(follow_symlinks=False).st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                raise runtime.DotAiError(f"Refusing redirected profile directory {parent}")
        target = directory / "lsp.json"
        data = {"servers": {}}
        effective = {name: {} for name in required}
        # OMP merges all variants shallowly. Never shadow an unreadable user override.
        for base in (runtime.home_dir(), directory):
            for filename in (".lsp.yml", "lsp.yml", ".lsp.yaml", "lsp.yaml", ".lsp.json", "lsp.json"):
                path = base / filename
                if not path.exists() and not path.is_symlink():
                    continue
                source = _read(path)
                if path == target:
                    data = source
                entries = source.get("servers", source)
                for name, current in effective.items():
                    entry = entries.get(name, {})
                    if not isinstance(entry, dict):
                        raise runtime.DotAiError(f"Correct {name} in {path}: expected a server object")
                    current.update(entry)

        changes = []
        conflicts = 0
        entries = data.get("servers", data)
        for name, fields in required.items():
            current = effective[name]
            different = [key for key, value in fields.items() if key in current and
                         (type(current[key]) is not type(value) or current[key] != value)]
            if "disabled" not in fields and current.get("disabled", False) is not False:
                different.append("disabled")
            if different:
                report(f"LSP {name}: resolve conflicting {', '.join(different)} in user LSP files "
                       f"under {directory} or {runtime.home_dir()} before retrying")
                conflicts += 1
                continue
            missing = {key: value for key, value in fields.items() if key not in current}
            if missing:
                entries.setdefault(name, {}).update(missing)
                changes.append(f"{name} ({', '.join(missing)})")
        if not changes or (apply and conflicts):
            return conflicts, False
        detail = f"LSP: add {', '.join(changes)} in {target}"
        if not apply:
            report(f"{detail}; run apply --only lsp")
            return conflicts + len(changes), False
        if runner.dry_run:
            runner.plan_step(detail)
        else:
            _write(target, data, runner)
            runner.say(f"{terminal.badge('OK')} LSP: updated {target}; reload LSP in running OMP sessions")
        return conflicts, True
    except (runtime.DotAiError, OSError, ValueError, RecursionError) as exc:
        report(f"LSP: {exc}; review user LSP configuration and permissions")
        return len(required), False


def reconcile(selections: dict, runner: runtime.Runner) -> bool:
    return _sync(selections, runner, apply=True)[1]


def health(selections: dict, runner: runtime.Runner) -> int:
    return _sync(selections, runner, apply=False)[0]
