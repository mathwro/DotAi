"""MCP provider discovery, semantic health, and safe reconciliation."""

from __future__ import annotations

from pathlib import Path
from typing import Any
import json
import os
import tempfile
from . import manifest as manifests
from . import runtime
from . import terminal


def desired_mcp(manifest: dict[str, Any]) -> tuple[Path, dict[str, Any]]:
    mcp = manifest["mcp"]
    target = runtime.expand_path(mcp.get("target", "~/.omp/agent/mcp.json"))
    return target, mcp


def mcp_config_paths(target: Path) -> list[Path]:
    if target.name in ("mcp.json", ".mcp.json"):
        return [target.with_name("mcp.json"), target.with_name(".mcp.json")]
    return [target]


def load_mcp_config(path: Path, *, read_only_primary: bool = False) -> dict[str, Any]:
    try:
        config = manifests.load_json_object(path)
    except OSError as exc:
        raise runtime.DotAiError(f"Unable to read MCP configuration at {path}: {exc}") from exc
    except UnicodeError as exc:
        raise runtime.DotAiError(f"Invalid UTF-8 MCP configuration at {path}") from exc
    if not isinstance(config.get("mcpServers", {}), dict):
        raise runtime.DotAiError(f"Invalid MCP configuration at {path}: 'mcpServers' must be an object")
    for field in ("disabledServers", "enabledServers"):
        names = config.get(field, [])
        if not isinstance(names, list) or any(not isinstance(name, str) for name in names):
            if not read_only_primary:
                raise runtime.DotAiError(f"Invalid MCP configuration at {path}: '{field}' must be an array of server names")
            # OMP treats non-arrays as empty; only strings can match server names.
            config[field] = [name for name in names if isinstance(name, str)] if isinstance(names, list) else []
    return config


def _provider_configs(target: Path) -> dict[Path, dict[str, Any]]:
    configs = {}
    for path in mcp_config_paths(target):
        if path == target:
            configs[path] = load_mcp_config(path)
        elif path.name == "mcp.json":
            # Never guess the override lists when writing the compatibility file.
            configs[path] = load_mcp_config(path, read_only_primary=True)
        else:
            try:
                configs[path] = load_mcp_config(path)
            except runtime.DotAiError:
                configs[path] = {}
    return configs


NATIVE_PLATFORMS = {
    "aix", "android", "cygwin", "darwin", "freebsd", "haiku", "linux", "netbsd", "openbsd", "sunos", "win32",
}


def discover_mcp_servers(
    configs: dict[Path, dict[str, Any]], platform: str,
) -> list[tuple[str, dict[str, Any], Path, str, bool]]:
    discovered = []
    seen: set[str] = set()
    primary = next(iter(configs.values()))
    disabled = set(primary.get("disabledServers", []))
    forced = set(primary.get("enabledServers", []))
    native = {"windows": "win32", "macos": "darwin"}.get(platform, "linux")
    for path, config in configs.items():
        for name, server in config.get("mcpServers", {}).items():
            if name in seen or not isinstance(server, dict):
                continue
            seen.add(name)
            platforms = server.get("platforms")
            # OMP ignores the entire filter if any platform name is invalid.
            restricted = isinstance(platforms, list) and all(
                isinstance(item, str) and item in NATIVE_PLATFORMS for item in platforms
            )
            enabled = name not in disabled and (
                name in forced or (server.get("enabled") is not False and (not restricted or native in platforms))
            )
            if enabled and server.get("enabled") is False:
                server = {**server, "enabled": True}
            discovered.append((name, server, path, "mcpServers", enabled))
    return discovered


def server_identity_matches(found: dict[str, Any], required: dict[str, Any]) -> bool:
    found_type = found.get("type", "http" if "url" in found else "stdio")
    required_type = required.get("type", "http" if "url" in required else "stdio")
    if found_type == "remote":
        found_type = "http"
    if required_type == "remote":
        required_type = "http"
    if found_type != required_type:
        return False
    if "url" in required:
        return str(found.get("url", "")).rstrip("/") == str(required["url"]).rstrip("/")
    found_args = found.get("args", [])
    required_args = required.get("args", [])
    if not isinstance(found_args, list) or not isinstance(required_args, list):
        return False
    return found.get("command") == required.get("command") and found_args == required_args


def _same_connection(left: dict[str, Any], right: dict[str, Any]) -> bool:
    # Native OMP deduplication is stricter than DotAi's endpoint matching.
    transport = left.get("type", "stdio" if "command" in left else "http")
    if transport != right.get("type", "stdio" if "command" in right else "http"):
        return False
    if left.get("requestIdFormat", "number") != right.get("requestIdFormat", "number"):
        return False
    inputs = ("command", "args", "env", "cwd") if transport == "stdio" else ("url", "headers")
    return all(left.get(key) == right.get(key) for key in (*inputs, "auth", "oauth"))


def instruction_conflict(left: dict[str, Any], right: dict[str, Any]) -> bool:
    return (
        "instructions" in left and "instructions" in right
        and left["instructions"] is not right["instructions"]
        and _same_connection(left, right)
    )


def server_satisfies(found: dict[str, Any], required: dict[str, Any]) -> bool:
    if not server_identity_matches(found, required):
        return False
    if "instructions" in required and found.get("instructions") is not required["instructions"]:
        return False
    for field in ("cwd", "timeout", "enabled"):
        if field in required and found.get(field, True if field == "enabled" else None) != required[field]:
            return False
    for section in ("env", "headers"):
        expected = required.get(section, {})
        actual = found.get(section, {})
        if not isinstance(actual, dict) or any(actual.get(key) != value for key, value in expected.items()):
            return False
    return True


def _shadowed(
    discovered: list[tuple[str, dict[str, Any], Path, str, bool]],
    path: Path, alias: str, server: dict[str, Any],
) -> bool:
    for name, found, source, _, enabled in discovered:
        if name == alias:
            return source != path
        if enabled and _same_connection(found, server):
            return True
    return False


def _matching_provider(
    discovered: list[tuple[str, dict[str, Any], Path, str, bool]], required: dict[str, Any],
) -> tuple[Path, str, str] | None:
    for alias, found, path, section, enabled in discovered:
        if not enabled or not server_satisfies(found, required):
            continue
        if _shadowed(discovered, path, alias, found):
            continue
        return path, section, alias
    return None


def sync_mcp(
    manifest: dict[str, Any], runner: runtime.Runner, unselected_servers: dict[str, Any] | None = None,
) -> bool:
    target, mcp = desired_mcp(manifest)
    configs = _provider_configs(target)
    existing = configs[target]
    primary = next(iter(configs.values()))
    disabled = primary.get("disabledServers", [])
    forced = primary.get("enabledServers", [])
    servers = dict(existing.get("mcpServers", {}))
    discovered = discover_mcp_servers(configs, runner.platform)
    protected = {
        name: required for name, required in (unselected_servers or {}).items()
        if _matching_provider(discovered, required)
    }
    selected = dict(mcp["servers"])
    changes = 0
    planned: dict[str, str] | None = {} if runner.dry_run else None
    conflicts: list[str] = []
    used: set[tuple[Path, str, str]] = set()
    if unselected_servers:
        # Keep these slots available for healthy matches, but never repurpose them as writable aliases.
        for alias, found, path, section, enabled in discovered:
            if path != target or section != "mcpServers":
                continue
            if alias in unselected_servers or (
                enabled and any(server_satisfies(found, other) for other in unselected_servers.values())
            ):
                used.add((path, section, alias))
    # A connection has only one effective timeout and prompt policy. Combine
    # compatible constraints before reserving a less restrictive provider.
    matches = {name: _matching_provider(discovered, server) for name, server in selected.items()}
    for name, required in mcp["servers"].items():
        for other_name, other in mcp["servers"].items():
            if name == other_name or (matches[name] and matches[other_name]):
                continue
            if not _same_connection(required, other):
                continue
            for field in ("timeout", "instructions"):
                if field in other and field not in required:
                    required = {**required, field: other[field]}
        selected[name] = required
    # Reserve healthy policies before any edit, including aliases needed later.
    for name, required in selected.items():
        if required is not mcp["servers"][name]:
            matches[name] = _matching_provider(discovered, required)
        if "instructions" in required and matches[name] is not None:
            used.add(matches[name])
    for name, required in selected.items():
        match = _matching_provider(discovered, required) if changes else matches[name]
        if match is not None:
            used.add(match)
            if planned is not None:
                path, section, alias = match
                if path == target and section == "mcpServers" and alias in planned:
                    planned[alias] += f" (also serves {name})"
                elif runner.planning:
                    provider = f" via {alias}" if alias != name else ""
                    runner.say(f"{terminal.badge('OK')} {name}{provider} in {path}")
            continue
        if "instructions" in required and any(
            instruction_conflict(required, other)
            for group in (selected, unselected_servers or {}) for other in group.values()
        ):
            conflicts.append(f"{name} (conflicting instructions)")
            continue
        available = []
        for entry in discovered:
            alias, _, path, section, _ = entry
            if (path, section, alias) in used:
                continue
            if path == target and section == "mcpServers" and alias != name and alias in selected:
                if not _same_connection(selected[alias], required):
                    continue
            available.append(entry)
        if name in disabled or required.get("enabled") is False or any(
            not enabled and (alias == name or server_identity_matches(found, required))
            for alias, found, _, _, enabled in discovered
        ):
            conflicts.append(name)
            continue

        alias = name if name in servers else None
        if alias is not None and (target, "mcpServers", alias) in used:
            conflicts.append(name)
            continue
        if alias is None:
            candidates = [
                (alias, found) for alias, found, path, section, _ in available
                if path == target and section == "mcpServers" and server_identity_matches(found, required)
            ]
            if "cwd" in required:
                cwd_matches = [(alias, found) for alias, found in candidates if found.get("cwd") == required["cwd"]]
                if cwd_matches:
                    candidates = cwd_matches
            if len(candidates) > 1:
                conflicts.append(name)
                continue
            if candidates:
                alias = candidates[0][0]
        if alias is None:
            if any(alias == name or server_identity_matches(found, required) for alias, found, _, _, _ in available) or (
                any(_same_connection(found, required) for _, found, _, _, _ in discovered)
            ):
                conflicts.append(name)
                continue
            servers[name] = required
            used.add((target, "mcpServers", name))
            discovered.append((name, required, target, "mcpServers", True))
            changes += 1
            if planned is not None:
                planned[name] = f"Add {name}{terminal.mcp_instruction_label(required)}"
            continue

        used.add((target, "mcpServers", alias))
        current = servers[alias]
        same_server = isinstance(current, dict) and server_identity_matches(current, required)
        updated = dict(current) if same_server else {}
        for key, value in required.items():
            if key == "type" and same_server and current.get("type") == "remote" and value == "http":
                continue
            if key in ("env", "headers") and isinstance(updated.get(key), dict):
                updated[key] = {**updated[key], **value}
            else:
                updated[key] = value
        # A force-enable is effective only while the override exists.
        effective = updated
        if same_server and alias in forced and current.get("enabled") is False:
            updated["enabled"] = False
            effective = {**updated, "enabled": True}
        if _shadowed(discovered, target, alias, updated) or (
            "instructions" in required and not same_server
            and any(server_identity_matches(found, required) for _, found, _, _, _ in discovered)
        ):
            conflicts.append(name)
            continue
        if isinstance(current, dict) and any(
            server_satisfies(current, other) and not server_satisfies(effective, other) for other in selected.values()
        ):
            conflicts.append(name)
            continue
        # A dict comparison would silently equate 0/1 with false/true.
        if not server_satisfies(effective, required):
            conflicts.append(name)
            continue
        servers[alias] = updated
        if planned is not None:
            action = f"Update {name}" if name == alias else f"Update {alias} for {name}"
            planned[alias] = action + terminal.mcp_instruction_label(updated, current if same_server else None)
        for index, (found_alias, _, path, section, _) in enumerate(discovered):
            if path == target and section == "mcpServers" and found_alias == alias:
                discovered[index] = (alias, effective, target, "mcpServers", True)
                break
        else:
            discovered.append((alias, effective, target, "mcpServers", True))
        changes += 1
    if changes and not conflicts:
        # A repaired connection can shadow a later alias without editing that alias.
        configs[target] = {**existing, "mcpServers": servers}
        proposed = discover_mcp_servers(configs, runner.platform)
        for group in (mcp["servers"], protected):
            conflicts.extend(name for name, required in group.items() if not _matching_provider(proposed, required))
    if conflicts:
        detail = f"MCP servers unavailable or disabled: {', '.join(conflicts)}; resolve the provider configuration manually"
        runner.failures.append(detail)
        runner.say(f"{terminal.badge('DRIFT')} {detail}")
        return False
    if changes == 0:
        if not runner.planning:
            runner.say(f"{terminal.badge('OK')} MCP: all managed servers are available through discovered provider configs")
        elif not selected:
            runner.say(f"{terminal.badge('OK')} No managed servers")
        return False
    if planned is not None:
        for action in planned.values():
            runner.plan_step(f"{action} in {target}")
        return True
    merged = dict(existing)
    merged.setdefault(
        "$schema", mcp.get("$schema", "https://raw.githubusercontent.com/can1357/oh-my-pi/main/packages/coding-agent/src/config/mcp-schema.json")
    )
    merged["mcpServers"] = servers
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        backup = manifests.backup_manifest(target)
        runner.say(f"{terminal.badge('OK')} MCP: backup written to {backup}")
    payload = json.dumps(merged, indent=2) + "\n"
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=target.parent, delete=False) as handle:
        handle.write(payload)
        temp_path = Path(handle.name)
    os.replace(temp_path, target)
    runner.say(f"{terminal.badge('OK')} MCP: synchronized {target}")
    return True


def remove_mcp_server(
    manifest: dict[str, Any], name: str, runner: runtime.Runner,
) -> bool:
    target, _ = desired_mcp(manifest)
    if not target.exists():
        runner.say(f"{terminal.badge('OK')} MCP: target {target} does not exist; nothing to remove")
        return False
    existing = load_mcp_config(target)
    servers = dict(existing.get("mcpServers", {}))
    if name not in servers:
        runner.say(f"{terminal.badge('OK')} MCP: server {name} is not present in {target}")
        return False
    del servers[name]
    merged = dict(existing)
    merged["mcpServers"] = servers
    if runner.dry_run:
        runner.say(f"{terminal.badge('RUN')} MCP: remove server {name} from {target} (dry run)")
        return True
    backup = manifests.backup_manifest(target)
    runner.say(f"{terminal.badge('OK')} MCP: backup written to {backup}")
    payload = json.dumps(merged, indent=2) + "\n"
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=target.parent, delete=False) as handle:
            temp_path = Path(handle.name)
            handle.write(payload)
        os.replace(temp_path, target)
    except Exception:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
        raise
    runner.say(f"{terminal.badge('OK')} MCP: removed server {name} from {target}")
    return True


def mcp_status(manifest: dict[str, Any], platform: str | None = None) -> tuple[bool, str]:
    target, mcp = desired_mcp(manifest)
    try:
        configs = _provider_configs(target)
    except runtime.DotAiError as exc:
        return False, str(exc)
    discovered = discover_mcp_servers(configs, platform or runtime.detect_platform())
    missing: list[str] = []
    sources: set[Path] = set()
    for name, required in mcp["servers"].items():
        match = _matching_provider(discovered, required)
        if match is None:
            missing.append(name + terminal.mcp_instruction_label(required))
        else:
            sources.add(match[0])
    if missing:
        return False, f"unavailable: {', '.join(missing)}"
    return True, f"{len(mcp['servers'])} managed servers available across {len(sources)} discovered config(s)"
