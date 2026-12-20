"""Terminal formatting and credential-safe display boundaries."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any, Iterable
import os
import sys


_COLOR_ENABLED = False


_ANSI = {
    "bold": "1",
    "dim": "2",
    "red": "31",
    "green": "32",
    "yellow": "33",
    "blue": "34",
    "cyan": "36",
}


def configure_color(mode: str) -> None:
    global _COLOR_ENABLED
    if mode == "always":
        _COLOR_ENABLED = True
    elif mode == "never":
        _COLOR_ENABLED = False
    else:
        forced = os.environ.get("FORCE_COLOR")
        _COLOR_ENABLED = (
            "NO_COLOR" not in os.environ
            and os.environ.get("TERM") != "dumb"
            and (forced != "0" and (forced is not None or sys.stdout.isatty()))
        )
    if _COLOR_ENABLED and os.name == "nt":
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32
            handle = kernel32.GetStdHandle(-11)
            mode_value = ctypes.c_uint()
            if kernel32.GetConsoleMode(handle, ctypes.byref(mode_value)):
                kernel32.SetConsoleMode(handle, mode_value.value | 0x0004)
        except (AttributeError, OSError):
            pass


def styled(text: str, *styles: str) -> str:
    if not _COLOR_ENABLED or not styles:
        return text
    codes = ";".join(_ANSI[style] for style in styles)
    return f"\033[{codes}m{text}\033[0m"


def badge(label: str) -> str:
    color = {
        "OK": "green",
        "RUN": "cyan",
        "INACTIVE": "yellow",
        "DRIFT": "yellow",
        "UNVERIFIED": "yellow",
        "UPDATE": "yellow",
        "MISSING": "red",
        "FAIL": "red",
    }.get(label, "blue")
    return styled(f"[{label}]", color, "bold")


def heading(text: str) -> str:
    return styled(text, "blue", "bold")


def command_hint(
    manifest_path: Path | None, command: str, section: str | None = None,
    target: str | None = None, *, include_dependencies: bool = False,
) -> str:
    """Format a trusted command and section without expanding user-supplied arguments."""
    windows = os.name == "nt"
    invocation = "python dotai.py" if windows else "./dotai.py"
    if section:
        command += f" --only {section}"
    extra = " --include-dependencies" if include_dependencies else ""
    manifest = str(manifest_path) if manifest_path is not None else None
    for value in (manifest, target):
        if value is None:
            continue
        safe = value.replace("\\", "/") if windows else value
        if safe.startswith("-") or not re.fullmatch(r"[\w./:@+ -]+", safe) or value.endswith("\\"):
            # Never offer a copyable command with a wider scope than the original.
            scope = " with the same --manifest" if manifest is not None else ""
            if target is not None:
                scope += " and --target" if scope else " with the same --target"
            return f"use {command}{extra}{scope}"

    def argument(value: str) -> str:
        return f'"{value}"' if " " in value or value.startswith("@") else value

    if manifest is not None:
        invocation += f" --manifest {argument(manifest)}"
    if target is not None:
        command += f" --target {argument(target)}"
    return f"{invocation} {command}{extra}"


_SECRET_NAME = re.compile(r"token|password|passwd|secret|credential|authorization|cookie|(?:api|access|private)[_-]?key", re.I)
_CREDENTIAL = re.compile(
    r'''(?P<prefix>[\w-]*(?:token|password|passwd|secret|credential|authorization|cookie|api[_-]?key|access[_-]?key|private[_-]?key)[\w-]*["']?\s*(?:[:=]\s*|\s+))'''
    r'''(?P<value>"[^"\n]*"|'[^'\n]*'|[^\s,;}\]&]+)''', re.I,
)
_HEADER = re.compile(r"(?im)(\b(?:authorization|proxy-authorization|cookie|set-cookie)\s*[:=]\s*)([^\r\n]+)")
_BEARER = re.compile(r"(?i)(\b(?:bearer|basic)\s+)([^\s'\",;]+)")
_URL_PASSWORD = re.compile(r"(https?://[^\s/:@]+:)([^\s/@]+)(@)", re.I)
_ESCAPE = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*(?:\x07|\x1b\\))")


def credential_values(value: Any) -> list[str]:
    """Collect explicitly named credentials, without resolving secret commands."""
    found: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            if _SECRET_NAME.search(str(key)) and isinstance(item, str) and item:
                found.append(item)
            else:
                found.extend(credential_values(item))
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            if isinstance(item, str) and item.startswith("--") and "=" not in item and _SECRET_NAME.search(item) and index + 1 < len(value):
                found.append(str(value[index + 1]))
            if item in ("--header", "-H", "--env", "-e") and index + 1 < len(value):
                separator = ":" if item in ("--header", "-H") else "="
                _, found_separator, payload = str(value[index + 1]).partition(separator)
                if found_separator and payload.strip():
                    found.append(payload.strip())
            found.extend(credential_values(item))
    elif isinstance(value, str):
        found.extend(match.group("value").strip("\"'") for match in _CREDENTIAL.finditer(value))
        found.extend(match.group(2) for match in _BEARER.finditer(value))
        found.extend(match.group(2) for match in _URL_PASSWORD.finditer(value))
    return found


def redact(text: str, secrets: Iterable[str] = ()) -> str:
    """Mask known values and recognizable credential syntax, only for display."""
    for secret in sorted(set(credential_values(dict(os.environ))) | set(secrets), key=len, reverse=True):
        if secret:
            text = text.replace(secret, "<redacted>")
    text = _HEADER.sub(r"\1<redacted>", text)
    text = _BEARER.sub(r"\1<redacted>", text)
    text = _URL_PASSWORD.sub(r"\1<redacted>\3", text)
    return _CREDENTIAL.sub(lambda match: match.group("prefix") + "<redacted>", text)


def omit_structured(text: str) -> str:
    """Omit JSON values, including multiline objects embedded in diagnostics."""
    try:
        json.loads(text)
    except (ValueError, TypeError):
        pass
    else:
        return "<structured content omitted>"
    decoder = json.JSONDecoder()
    parts: list[str] = []
    start = 0
    index = 0
    while index < len(text):
        if text[index] in "[{":
            try:
                _, length = decoder.raw_decode(text[index:])
            except ValueError:
                index += 1
                continue
            parts.extend((text[start:index], "<structured content omitted>"))
            index += length
            start = index
        else:
            index += 1
    parts.append(text[start:])
    return "".join(parts)


def diagnostic(text: str, secrets: Iterable[str] = (), *, limit: int = 2000, lines: int = 12, tail: bool = True) -> str:
    # Sanitize before truncating: truncation must not expose part of a credential.
    text = _ESCAPE.sub("", text)
    text = "".join(char for char in text if char in "\n\t" or char.isprintable())
    text = redact(omit_structured(text), secrets).strip()
    # Output keeps its tail, where tracebacks and most tool errors state the cause; commands keep their head.
    all_lines = text.splitlines()
    joined = "\n".join(all_lines)
    if len(all_lines) <= lines and len(joined) <= limit:
        return joined
    if tail:
        return "<diagnostic truncated>\n" + "\n".join(all_lines[-lines:])[-limit:]
    return "\n".join(all_lines[:lines])[:limit] + "\n<diagnostic truncated>"


def say(text: str, *, secrets: Iterable[str] = (), file: Any = None) -> None:
    print(redact(text, secrets), file=file, flush=True)


def describe_skill_changes(before: list[dict[str, Any]], after: list[dict[str, Any]]) -> str:
    """Describe selections and changed fields, never arbitrary manifest values."""
    old = {skill["source"]: skill for skill in before}
    new = {skill["source"]: skill for skill in after}
    rows: list[str] = []
    for source in dict.fromkeys([*old, *new]):
        previous, current = old.get(source), new.get(source)
        if previous == current:
            continue
        action = "Add" if previous is None else "Remove" if current is None else "Update"
        rows.append(f"  {action} skills from {source}")
        for label, skill in (("before", previous), ("after", current)):
            if skill is not None:
                selections = ", ".join(skill.get("skills", ["*"]))
                rows.append(f"    {label}: {selections}; agent: {skill.get('agent', 'universal')}")
        if previous is not None and current is not None:
            fields = sorted(key for key in previous.keys() | current.keys() if previous.get(key) != current.get(key))
            rows.append(f"    changed fields: {', '.join(fields)}")
    return redact("\n".join(rows))


def describe_package_changes(before: list[dict[str, Any]], after: list[dict[str, Any]]) -> str:
    """Describe package additions, updates, and removals without dumping commands."""
    old = {package["name"]: package for package in before}
    new = {package["name"]: package for package in after}
    rows: list[str] = []
    for name in dict.fromkeys([*old, *new]):
        previous, current = old.get(name), new.get(name)
        if previous == current:
            continue
        action = "Add" if previous is None else "Remove" if current is None else "Update"
        note = " (manifest only; does not uninstall)" if current is None else ""
        rows.append(f"  {action} package {name}{note}")
        if previous is not None and current is not None:
            fields = sorted(key for key in previous.keys() | current.keys() if previous.get(key) != current.get(key))
            rows.append(f"    changed fields: {', '.join(fields)}")
    return redact("\n".join(rows))


def mcp_instruction_label(server: dict[str, Any] | None, previous: dict[str, Any] | None = None) -> str:
    if server is None:
        return ""
    if "instructions" not in server:
        if previous is not None and "instructions" in previous:
            return " (instructions removed from manifest; installed value unchanged)"
        return ""
    if previous is not None and previous.get("instructions") is server["instructions"]:
        return ""
    return " (instructions=true)" if server["instructions"] else " (instructions=false)"


def describe_mcp_changes(before: dict[str, dict[str, Any]], after: dict[str, dict[str, Any]]) -> str:
    """Describe MCP server additions, updates, and removals without header/env values."""
    rows: list[str] = []
    for name in dict.fromkeys([*before, *after]):
        previous, current = before.get(name), after.get(name)
        if previous == current:
            continue
        action = "Add" if previous is None else "Remove" if current is None else "Update"
        active = current if current is not None else previous
        transport = active.get("type", "http" if "url" in active else "stdio")
        rows.append(f"  {action} MCP server {name} ({transport}){mcp_instruction_label(current, previous)}")
        if previous is not None and current is not None:
            fields = sorted(key for key in previous.keys() | current.keys() if previous.get(key) != current.get(key))
            rows.append(f"    changed fields: {', '.join(fields)}")
    return redact("\n".join(rows))


def describe_extension_changes(before: list[str], after: list[str]) -> str:
    """Describe OMP extension path additions and removals."""
    old_set = set(before)
    new_set = set(after)
    rows: list[str] = []
    for item in dict.fromkeys([*before, *after]):
        if item in old_set and item not in new_set:
            rows.append(f"  Remove OMP extension {item} (manifest only; does not unregister or delete)")
        elif item in new_set and item not in old_set:
            rows.append(f"  Add OMP extension {item}")
    return redact("\n".join(rows))


def describe_stack_changes(before: dict[str, Any], after: dict[str, Any]) -> str:
    """Describe baseline stack changes across packages, skills, MCP, and OMP extensions."""
    sections = [
        describe_package_changes(before["packages"], after["packages"]),
        describe_skill_changes(before["skills"], after["skills"]),
        describe_mcp_changes(before["mcp"]["servers"], after["mcp"]["servers"]),
        describe_extension_changes(before.get("ompExtensions", []), after.get("ompExtensions", [])),
    ]
    return "\n".join(section for section in sections if section)
