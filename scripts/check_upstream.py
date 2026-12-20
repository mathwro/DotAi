#!/usr/bin/env python3
"""Maintainer drift checks for OMP contracts, package sources and runtime requirements."""

from __future__ import annotations

from http.client import HTTPException
from pathlib import Path
from typing import Any
from urllib import error as urlerror
from urllib import parse as urlparse
from urllib import request as urlrequest
import argparse
import hashlib
import json
import os
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotai_app import manifest as manifests
from dotai_app import mcp
from dotai_app import releases
from dotai_app import routing as model_routing
from dotai_app import runtime
from dotai_app import skills
from dotai_app import terminal


OMP_MAIN = "https://raw.githubusercontent.com/can1357/oh-my-pi/main/"
OMP_SRC = OMP_MAIN + "packages/coding-agent/src/"
SUMMARY_CHECKS = (("skills", "Skills CLI"), ("mcp", "OMP MCP Discovery"), ("reviewers", "OMP Reviewers"))
OMP_DISCOVERY_URL = OMP_MAIN + "packages/coding-agent/src/discovery/builtin.ts"
OMP_MCP_DOC_URL = OMP_MAIN + "docs/mcp-config.md"
OMP_CONNECTION_URL = OMP_MAIN + "packages/coding-agent/src/capability/mcp.ts"
DEFAULT_OMP_MODELS_URL = (
    "https://raw.githubusercontent.com/can1357/oh-my-pi/main/packages/catalog/src/models.json"
)
FALLBACK_OMP_MODELS_URL = (
    "https://raw.githubusercontent.com/can1357/oh-my-pi/main/packages/ai/src/models.json"
)
RTK_RELEASES_API_BASE = "https://api.github.com/repos/rtk-ai/rtk/releases"
RTK_LINUX_TARGETS = ("x86_64-unknown-linux-musl", "aarch64-unknown-linux-gnu")

_RTK_DOWNLOAD_URL_RE = re.compile(
    r"https://github\.com/rtk-ai/rtk/releases/download/(v\d+\.\d+\.\d+)/rtk-\$\{?target\}?\.tar\.gz"
)
_RTK_LATEST_CHECKSUMS_RE = re.compile(
    r"https://github\.com/rtk-ai/rtk/releases/(?:latest/download|download/\$\{?latest_tag\}?)/checksums\.txt"
)
_RTK_LATEST_ARCHIVE_RE = re.compile(
    r"https://github\.com/rtk-ai/rtk/releases/(?:latest/download|download/\$\{?latest_tag\}?)/(?:\$\{?asset\}?|rtk-\$\{?target\}?\.tar\.gz)"
)
_RTK_TARGET_DIGEST_RE = re.compile(
    r"target=([A-Za-z0-9_.-]+);\s*digest=([0-9a-fA-F]{64})"
)
_RTK_SORT_GUARD_RE = re.compile(
    r"printf\s+'%s\\n'\s+'(\d+\.\d+\.\d+)'\s+\"\$current\"\s*\|\s*sort\s+-V"
)
_RTK_EQUAL_GUARD_RE = re.compile(
    r"sed\s+-n\s+'1p'\)\"\s*=\s*'(\d+\.\d+\.\d+)'"
)
_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")


def _github_token() -> str | None:
    for var in ("GITHUB_TOKEN", "GH_TOKEN"):
        value = os.environ.get(var, "").strip()
        if value:
            return value
    return None


def github_request_headers(url: str, *, accept_json: bool = False) -> dict[str, str]:
    headers = {"User-Agent": f"DotAi-UpstreamCheck/{releases.VERSION}"}
    if accept_json:
        headers["Accept"] = "application/vnd.github+json"
    host = (urlparse.urlsplit(url).hostname or "").lower()
    token = _github_token()
    if token and host in {"api.github.com", "github.com", "raw.githubusercontent.com"}:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def fetch_bytes(url: str, *, timeout: int = 20, accept_json: bool = False) -> bytes:
    try:
        request = urlrequest.Request(url, headers=github_request_headers(url, accept_json=accept_json))
        with urlrequest.urlopen(request, timeout=timeout) as response:
            return response.read()
    except urlerror.HTTPError as exc:
        try:
            detail = f"HTTP {exc.code} {exc.reason}"
        finally:
            exc.close()
        raise runtime.DotAiError(f"Upstream request failed for {url}: {detail}") from exc
    except (OSError, HTTPException, ValueError) as exc:
        raise runtime.DotAiError(f"Upstream request failed for {url}: {exc}") from exc


def fetch_json(url: str, *, timeout: int = 20, accept_github_json: bool = False) -> Any:
    raw = fetch_bytes(url, timeout=timeout, accept_json=accept_github_json)
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise runtime.DotAiError(f"Invalid JSON from {url}: {exc}") from exc


def load_json_file(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise runtime.DotAiError(f"File not found: {path}") from exc
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise runtime.DotAiError(f"Unable to load JSON from {path}: {exc}") from exc


def parse_omp_catalog_models(payload: Any) -> dict[str, set[str]]:
    """Extract {provider: {'provider/model_id', ...}} from supported OMP catalog JSON shapes."""
    catalog: dict[str, set[str]] = {}

    if isinstance(payload, dict) and isinstance(payload.get("providers"), list):
        # Compact CatalogData format in packages/catalog/src/models.json:
        # providers: [[provider_name, base_meta, [[model_id, encoded_val, ...], ...]], ...]
        for row in payload["providers"]:
            if (
                isinstance(row, list)
                and len(row) >= 3
                and isinstance(row[0], str)
                and row[0]
                and isinstance(row[2], list)
            ):
                provider = row[0]
                bucket = catalog.setdefault(provider, set())
                for model_row in row[2]:
                    if isinstance(model_row, list) and model_row and isinstance(model_row[0], str) and model_row[0]:
                        bucket.add(f"{provider}/{model_row[0]}")
        if catalog:
            return catalog

    if isinstance(payload, list):
        for item in payload:
            if not isinstance(item, dict):
                continue
            selector = item.get("selector")
            provider = item.get("provider")
            model_id = item.get("id")
            if isinstance(selector, str) and "/" in selector:
                prov = selector.split("/", 1)[0]
                catalog.setdefault(prov, set()).add(model_routing.selector_identity(selector))
            elif isinstance(provider, str) and provider and isinstance(model_id, str) and model_id:
                ident = f"{provider}/{model_id}" if not model_id.startswith(f"{provider}/") else model_id
                catalog.setdefault(provider, set()).add(model_routing.selector_identity(ident))
        if catalog:
            return catalog

    if isinstance(payload, dict):
        models_list = payload.get("models")
        if isinstance(models_list, list):
            return parse_omp_catalog_models(models_list)

        source_dict = payload.get("providers") if isinstance(payload.get("providers"), dict) else payload
        if isinstance(source_dict, dict):
            for provider, entries in source_dict.items():
                if not isinstance(provider, str) or not provider:
                    continue
                if isinstance(entries, dict):
                    bucket = catalog.setdefault(provider, set())
                    for key, record in entries.items():
                        if isinstance(record, dict) and isinstance(record.get("id"), str) and record["id"]:
                            mid = record["id"]
                        elif isinstance(key, str) and key:
                            mid = key
                        else:
                            continue
                        ident = mid if mid.startswith(f"{provider}/") else f"{provider}/{mid}"
                        bucket.add(model_routing.selector_identity(ident))
                elif isinstance(entries, list):
                    bucket = catalog.setdefault(provider, set())
                    for item in entries:
                        if isinstance(item, str) and item:
                            ident = item if item.startswith(f"{provider}/") else f"{provider}/{item}"
                            bucket.add(model_routing.selector_identity(ident))
                        elif isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"]:
                            mid = item["id"]
                            ident = mid if mid.startswith(f"{provider}/") else f"{provider}/{mid}"
                            bucket.add(model_routing.selector_identity(ident))
        if catalog:
            return catalog

    raise runtime.DotAiError("Unrecognized OMP model catalog JSON schema")


def load_omp_catalog(
    *,
    models_file: Path | None,
    models_url: str | None,
    timeout: int,
) -> tuple[dict[str, set[str]], str]:
    if models_file is not None:
        return parse_omp_catalog_models(load_json_file(models_file)), str(models_file)
    if models_url:
        return parse_omp_catalog_models(fetch_json(models_url, timeout=timeout)), models_url

    last_error: runtime.DotAiError | None = None
    for candidate_url in (DEFAULT_OMP_MODELS_URL, FALLBACK_OMP_MODELS_URL):
        try:
            return parse_omp_catalog_models(fetch_json(candidate_url, timeout=timeout)), candidate_url
        except runtime.DotAiError as exc:
            last_error = exc
    assert last_error is not None
    raise last_error


def check_routing_catalog(
    routing_path: Path,
    *,
    models_file: Path | None = None,
    models_url: str | None = None,
    timeout: int = 20,
) -> dict[str, Any]:
    recommendations = model_routing.load_routing_recommendations(routing_path)
    catalog, source = load_omp_catalog(
        models_file=models_file,
        models_url=models_url,
        timeout=timeout,
    )

    provider_reports: dict[str, Any] = {}
    errors: list[str] = []
    notices: list[str] = []

    for provider, config in recommendations["providers"].items():
        if provider not in catalog:
            provider_reports[provider] = {
                "status": "UNVERIFIED",
                "inStaticCatalog": False,
                "catalogModelCount": 0,
                "missingModels": [],
                "emptyRoles": [],
                "roleValidCounts": {},
            }
            notices.append(
                f"Provider '{provider}' is absent from static OMP catalog (dynamic-only runtime discovery)"
            )
            continue

        available = catalog[provider]
        missing_models: list[str] = []
        empty_roles: list[str] = []
        role_valid_counts: dict[str, int] = {}

        for role in model_routing.ROUTING_ROLES:
            selectors = config["roles"][role]
            valid_count = 0
            for selector in selectors:
                identity = model_routing.selector_identity(selector)
                if identity in available:
                    valid_count += 1
                elif identity not in missing_models:
                    missing_models.append(identity)
            role_valid_counts[role] = valid_count
            if valid_count == 0:
                empty_roles.append(role)

        if missing_models or empty_roles:
            prov_status = "FAIL"
            if missing_models:
                errors.append(
                    f"Provider '{provider}' references missing OMP catalog model(s): {', '.join(missing_models)}"
                )
            if empty_roles:
                errors.append(
                    f"Provider '{provider}' has zero valid catalog models for role(s): {', '.join(empty_roles)}"
                )
        else:
            prov_status = "OK"

        provider_reports[provider] = {
            "status": prov_status,
            "inStaticCatalog": True,
            "catalogModelCount": len(available),
            "missingModels": missing_models,
            "emptyRoles": empty_roles,
            "roleValidCounts": role_valid_counts,
        }

    status = "FAIL" if errors else "OK"
    return {
        "status": status,
        "source": source,
        "providers": provider_reports,
        "errors": errors,
        "notices": notices,
    }


def _extract_linux_shell_script(package: dict[str, Any], phase: str) -> str:
    section = package.get(phase)
    if not isinstance(section, dict):
        raise runtime.DotAiError(f"RTK package '{phase}' must be a platform mapping")
    commands = section.get("linux")
    if (
        not isinstance(commands, list)
        or len(commands) != 1
        or not isinstance(commands[0], str)
        or not commands[0].strip()
    ):
        raise runtime.DotAiError(f"RTK package '{phase}.linux' must contain a single shell command string")
    return commands[0]


def _parse_rtk_linux_script(script: str, phase: str) -> tuple[str | None, dict[str, str], list[str]]:
    tags = set(_RTK_DOWNLOAD_URL_RE.findall(script))
    if len(tags) > 1:
        raise runtime.DotAiError(
            f"RTK '{phase}.linux' references multiple release tags: {', '.join(sorted(tags))}"
        )
    if not tags:
        if (
            _RTK_LATEST_CHECKSUMS_RE.search(script)
            and _RTK_LATEST_ARCHIVE_RE.search(script)
            and "sha256sum -c -" in script
            and all(target in script for target in RTK_LINUX_TARGETS)
        ):
            return None, {}, []
        raise runtime.DotAiError(
            f"RTK '{phase}.linux' has neither a checksums.txt-verified releases/latest recipe nor a pinned release URL"
        )
    tag = next(iter(tags))

    digests: dict[str, str] = {}
    for target, digest in _RTK_TARGET_DIGEST_RE.findall(script):
        lower_digest = digest.lower()
        if target in digests and digests[target] != lower_digest:
            raise runtime.DotAiError(
                f"RTK '{phase}.linux' defines conflicting SHA-256 digests for {target}"
            )
        digests[target] = lower_digest

    missing_targets = [target for target in RTK_LINUX_TARGETS if target not in digests]
    if missing_targets:
        raise runtime.DotAiError(
            f"RTK '{phase}.linux' is missing SHA-256 digest(s) for: {', '.join(missing_targets)}"
        )

    guard_versions = _RTK_SORT_GUARD_RE.findall(script) + _RTK_EQUAL_GUARD_RE.findall(script)
    return tag, digests, guard_versions


def extract_pinned_rtk_spec(manifest: dict[str, Any]) -> tuple[str | None, dict[str, str], list[str]]:
    rtk_pkg = next(
        (pkg for pkg in manifest.get("packages", []) if pkg.get("name") == "RTK"),
        None,
    )
    if rtk_pkg is None:
        raise runtime.DotAiError("Manifest does not declare an 'RTK' package")

    install_script = _extract_linux_shell_script(rtk_pkg, "install")
    update_script = _extract_linux_shell_script(rtk_pkg, "update")

    install_tag, install_digests, _ = _parse_rtk_linux_script(install_script, "install")
    update_tag, update_digests, update_guards = _parse_rtk_linux_script(update_script, "update")

    errors: list[str] = []
    if install_tag is None and update_tag is None:
        return None, {}, errors
    if install_tag is None or update_tag is None:
        errors.append(
            f"RTK install.linux ({install_tag or 'latest'}) disagrees with update.linux ({update_tag or 'latest'})"
        )
        return install_tag or update_tag, install_digests or update_digests, errors

    if install_tag != update_tag:
        errors.append(
            f"RTK install.linux tag ({install_tag}) disagrees with update.linux tag ({update_tag})"
        )

    expected_bare = update_tag.removeprefix("v")
    if not update_guards:
        errors.append("RTK update.linux is missing the version comparison guard")
    else:
        mismatched_guards = sorted({ver for ver in update_guards if ver != expected_bare})
        if mismatched_guards:
            errors.append(
                f"RTK update.linux version guard ({', '.join(mismatched_guards)}) disagrees with URL tag ({update_tag})"
            )

    for target in RTK_LINUX_TARGETS:
        if install_digests.get(target) != update_digests.get(target):
            errors.append(
                f"RTK install.linux and update.linux SHA-256 digests disagree for {target}: "
                f"{install_digests.get(target)} != {update_digests.get(target)}"
            )

    return install_tag, {target: install_digests[target] for target in RTK_LINUX_TARGETS}, errors

def _parse_checksums_text(text: str) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        digest = parts[0].lower()
        filename = parts[1].lstrip("*./")
        if _SHA256_HEX_RE.fullmatch(digest):
            parsed[Path(filename).name] = digest
    return parsed


def extract_release_linux_digests(
    release_payload: Any,
    *,
    require_checksums_asset: bool = False,
    verify_tarballs: bool = False,
    timeout: int = 20,
) -> tuple[str, dict[str, str], list[str]]:
    if not isinstance(release_payload, dict):
        raise runtime.DotAiError("GitHub release metadata must be a JSON object")
    tag = release_payload.get("tag_name")
    if not isinstance(tag, str) or not tag:
        raise runtime.DotAiError("GitHub release metadata is missing 'tag_name'")
    assets = release_payload.get("assets")
    if not isinstance(assets, list):
        raise runtime.DotAiError(f"GitHub release {tag} metadata is missing 'assets' list")

    asset_by_name: dict[str, dict[str, Any]] = {}
    for asset in assets:
        if isinstance(asset, dict) and isinstance(asset.get("name"), str):
            asset_by_name[asset["name"]] = asset

    checksums_map: dict[str, str] | None = None
    digests: dict[str, str] = {}
    errors: list[str] = []

    if require_checksums_asset:
        checksum_asset = asset_by_name.get("checksums.txt")
        download_url = checksum_asset.get("browser_download_url") if checksum_asset else None
        if not isinstance(download_url, str) or not download_url:
            errors.append(f"Upstream RTK release {tag} is missing checksums.txt asset")
            checksums_map = {}
        else:
            raw_checksums = fetch_bytes(download_url, timeout=timeout).decode("utf-8", errors="replace")
            checksums_map = _parse_checksums_text(raw_checksums)

    for target in RTK_LINUX_TARGETS:
        asset_name = f"rtk-{target}.tar.gz"
        asset = asset_by_name.get(asset_name)
        if asset is None:
            errors.append(f"Upstream RTK release {tag} is missing asset {asset_name}")
            continue

        digest_field = asset.get("digest")
        api_digest: str | None = None
        if isinstance(digest_field, str) and digest_field.lower().startswith("sha256:"):
            candidate = digest_field.split(":", 1)[1].lower()
            if _SHA256_HEX_RE.fullmatch(candidate):
                api_digest = candidate

        checksum_digest: str | None = None
        if api_digest is None or require_checksums_asset:
            if checksums_map is None:
                checksum_asset = asset_by_name.get("checksums.txt")
                download_url = checksum_asset.get("browser_download_url") if checksum_asset else None
                if isinstance(download_url, str) and download_url:
                    raw_checksums = fetch_bytes(download_url, timeout=timeout).decode("utf-8", errors="replace")
                    checksums_map = _parse_checksums_text(raw_checksums)
                else:
                    checksums_map = {}
            checksum_digest = checksums_map.get(asset_name)

        if require_checksums_asset:
            if checksum_digest is None:
                errors.append(f"Upstream RTK release {tag} checksums.txt is missing entry for {asset_name}")
                continue
            if api_digest is not None and checksum_digest != api_digest:
                errors.append(
                    f"Upstream RTK release {tag} checksums.txt digest ({checksum_digest}) disagrees with asset digest ({api_digest}) for {asset_name}"
                )
                continue

        resolved_digest = api_digest or checksum_digest
        if resolved_digest is None:
            errors.append(f"Upstream RTK release {tag} has no SHA-256 digest metadata for {asset_name}")
            continue
        if verify_tarballs:
            download_url = asset.get("browser_download_url")
            if not isinstance(download_url, str) or not download_url:
                errors.append(f"Upstream RTK asset {asset_name} is missing browser_download_url")
                continue
            tarball_bytes = fetch_bytes(download_url, timeout=max(timeout, 60))
            computed = hashlib.sha256(tarball_bytes).hexdigest()
            if computed != resolved_digest:
                errors.append(
                    f"Downloaded tarball {asset_name} SHA-256 ({computed}) disagrees with release metadata ({resolved_digest})"
                )
                continue

        digests[target] = resolved_digest

    return tag, digests, errors


def _version_tuple(tag: str) -> tuple[int, int, int] | None:
    match = releases.VERSION_PATTERN.fullmatch(tag.strip())
    if not match:
        return None
    return (int(match.group(1)), int(match.group(2)), int(match.group(3)))


def check_rtk_release(
    manifest_path: Path,
    *,
    pinned_release_file: Path | None = None,
    latest_release_file: Path | None = None,
    verify_tarballs: bool = False,
    timeout: int = 20,
) -> dict[str, Any]:
    manifest = manifests.load_manifest(manifest_path)
    pinned_tag, pinned_digests, errors = extract_pinned_rtk_spec(manifest)

    if latest_release_file is not None:
        latest_payload = load_json_file(latest_release_file)
    else:
        latest_payload = fetch_json(
            f"{RTK_RELEASES_API_BASE}/latest",
            timeout=timeout,
            accept_github_json=True,
        )

    if pinned_tag is None:
        latest_tag, latest_digests, latest_asset_errors = extract_release_linux_digests(
            latest_payload,
            require_checksums_asset=True,
            verify_tarballs=verify_tarballs,
            timeout=timeout,
        )
        errors.extend(latest_asset_errors)
        status = "FAIL" if errors else "OK"
        return {
            "status": status,
            "mode": "latest",
            "pinnedTag": None,
            "pinnedDigests": {},
            "upstreamPinnedDigests": {},
            "latestTag": latest_tag,
            "latestDigests": latest_digests,
            "outdated": False,
            "verifiedTarballs": verify_tarballs,
            "errors": errors,
        }

    if pinned_release_file is not None:
        pinned_payload = load_json_file(pinned_release_file)
    else:
        pinned_payload = fetch_json(
            f"{RTK_RELEASES_API_BASE}/tags/{pinned_tag}",
            timeout=timeout,
            accept_github_json=True,
        )

    upstream_pinned_tag, upstream_pinned_digests, pinned_asset_errors = extract_release_linux_digests(
        pinned_payload,
        verify_tarballs=verify_tarballs,
        timeout=timeout,
    )
    errors.extend(pinned_asset_errors)

    if upstream_pinned_tag != pinned_tag:
        errors.append(
            f"Upstream release tag ({upstream_pinned_tag}) disagrees with requested pinned tag ({pinned_tag})"
        )

    for target in RTK_LINUX_TARGETS:
        expected = pinned_digests.get(target)
        actual = upstream_pinned_digests.get(target)
        if expected and actual and expected != actual:
            errors.append(
                f"Pinned RTK {pinned_tag} SHA-256 mismatch for {target}: "
                f"manifest has {expected}, upstream has {actual}"
            )

    latest_tag, latest_digests, latest_asset_errors = extract_release_linux_digests(
        latest_payload,
        verify_tarballs=False,
        timeout=timeout,
    )

    pinned_ver = _version_tuple(pinned_tag)
    latest_ver = _version_tuple(latest_tag)
    if pinned_ver is not None and latest_ver is not None:
        outdated = latest_ver > pinned_ver
    else:
        outdated = latest_tag != pinned_tag

    if outdated and latest_asset_errors:
        errors.extend(latest_asset_errors)

    if errors:
        status = "FAIL"
    elif outdated:
        status = "DRIFT"
    else:
        status = "OK"

    return {
        "status": status,
        "mode": "pinned",
        "pinnedTag": pinned_tag,
        "pinnedDigests": pinned_digests,
        "upstreamPinnedDigests": upstream_pinned_digests,
        "latestTag": latest_tag,
        "latestDigests": latest_digests,
        "outdated": outdated,
        "verifiedTarballs": verify_tarballs,
        "errors": errors,
    }


def _check_omp_bootstrap(timeout: int) -> None:
    installer = fetch_bytes("https://omp.sh/install", timeout=timeout)
    if not installer.startswith(b"#!/bin/sh\n"):
        raise runtime.DotAiError("unexpected shell installer format at omp.sh/install")
    mirror = "https://raw.githubusercontent.com/can1357/oh-my-pi/main/scripts/install.sh"
    if installer != fetch_bytes(mirror, timeout=timeout):
        raise runtime.DotAiError("omp.sh/install differs from the upstream scripts/install.sh")

    # Sample the stable Linux feed. The installer, not this availability check,
    # authenticates the manifest and verifies the selected binary.
    base = "https://build.stencil.so"
    build = fetch_json(f"{base}/api/products/omp/latest/linux-x86_64?channel=stable", timeout=timeout)
    version = build.get("version") if isinstance(build, dict) else None
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?", version):
        raise runtime.DotAiError("invalid stable Linux build version")
    url = f"{base}/web/omp/{version}/omp-build-manifest.txt"
    manifest = fetch_bytes(url, timeout=timeout)
    required = {b"product omp", b"channel stable", f"version {version}".encode()}
    if len(manifest) > 65536 or not required.issubset(manifest.splitlines()):
        raise runtime.DotAiError("unexpected stable release manifest")
    if not re.search(rb"^file [0-9a-f]{64} [0-9]+ linux-x86_64 omp-linux-x64$", manifest, re.MULTILINE):
        raise runtime.DotAiError("stable release manifest lacks the Linux x86_64 checksum")
    if not 0 < len(fetch_bytes(f"{url}.sig", timeout=timeout)) <= 1024:
        raise runtime.DotAiError("missing or oversized release manifest signature")


def _check_uv_bootstrap(timeout: int) -> None:
    release = fetch_json(
        "https://api.github.com/repos/astral-sh/uv/releases/latest", timeout=timeout, accept_github_json=True
    )
    assets = release.get("assets") if isinstance(release, dict) else None
    if isinstance(assets, list):
        for asset in assets:
            if isinstance(asset, dict) and asset.get("name") == "uv-installer.sh":
                digest = asset.get("digest")
                if not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest):
                    raise runtime.DotAiError("uv-installer.sh lacks a valid SHA-256 digest")
                return
    raise runtime.DotAiError("latest GitHub release is missing uv-installer.sh")


def check_bootstrap_sources(timeout: int) -> dict[str, Any]:
    errors = []
    for name, check in (("OMP", _check_omp_bootstrap), ("uv", _check_uv_bootstrap)):
        try:
            check(timeout)
        except runtime.DotAiError as exc:
            errors.append(f"{name}: {exc}")
    return {"status": "FAIL" if errors else "OK", "errors": errors}


def check_mcp_discovery(timeout: int) -> dict[str, str]:
    try:
        source = fetch_bytes(OMP_DISCOVERY_URL, timeout=timeout).decode()
        helpers = fetch_bytes(OMP_SRC + "discovery/helpers.ts", timeout=timeout).decode()
        config = fetch_bytes(OMP_SRC + "mcp/config.ts", timeout=timeout).decode()
        guide = fetch_bytes(OMP_MCP_DOC_URL, timeout=timeout).decode()
        capability = fetch_bytes(OMP_CONNECTION_URL, timeout=timeout).decode()
    except (runtime.DotAiError, UnicodeError) as exc:
        return {"status": "FAIL", "message": f"Cannot read OMP discovery sources: {exc}"}
    if not guide.startswith("# ") or not all(s.strip() for s in (source, helpers, config, capability)):
        return {"status": "FAIL", "message": "Missing OMP discovery source or MCP guide"}

    paths = re.findall(r'path\.join\(\s*userAgentDir,\s*"([^"]+)"\s*\),\s*level:\s*"user"', source)
    changes = []
    if paths != ["mcp.json", ".mcp.json"] or "userAgentDir = getAgentDir()" not in source:
        changes.append("agent directory or user file precedence")
    if "data.mcpServers" not in source:
        changes.append("native mcpServers container")
    changes.extend(_mcp_activation_changes(_compact_ts(source), _compact_ts(helpers), _compact_ts(config)))
    comparator = re.search(r"function isSameMCPConnection\b(.*?)\n}", capability, re.S)
    body = " ".join(comparator[1].split()) if comparator else ""
    fields = set(re.findall(r"\b(?:left|right)\.(\w+)", body))
    if fields != {"auth", "oauth", "transport", "command", "args", "env", "cwd", "url", "headers", "requestIdFormat"} or not (
        "equivalent: isSameMCPConnection" in capability
        and 'left.requestIdFormat ?? "number"' in body
        and "leftTransport !== rightTransport" in body
        and all(f"left.{key} === right.{key}" in body for key in ("url", "command", "cwd"))
        and all(f"Bun.deepEquals(left.{key}, right.{key})" in body for key in ("args", "env", "headers", "auth", "oauth"))
    ):
        changes.append("connection equivalence")
    if "other tools' home-directory configs are never read" not in guide:
        changes.append("foreign home configuration policy")
    if changes:
        return {"status": "DRIFT", "message": "Review OMP MCP discovery: " + ", ".join(changes)}
    return {"status": "OK", "message": "Native files, activation, connection equivalence and foreign home exclusions match"}


def _mcp_activation_changes(source: str, helpers: str, config: str) -> list[str]:
    changes = []
    platforms = re.search(r"constMCP_PLATFORMS[^=]*=\{([^}]*)\}", helpers)
    if not (
        platforms and set(platforms[1].rstrip(",").split(",")) == {f"{name}:true" for name in mcp.NATIVE_PLATFORMS}
        and "if(!Array.isArray(value)||!value.every(entry=>typeofentry==='string'&&Object.hasOwn(MCP_PLATFORMS,entry)))"
            "{returnundefined;}returnvalueasNodeJS.Platform[];" in helpers
        and "constplatforms=parseMcpPlatforms(serverConfig.platforms);" in source
        and re.search(r"result\.push\(\{[^}]*,platforms[,}]", source)
    ):
        changes.append("native platforms parsing")

    if not (
        "constuserPath=getMCPConfigPath('user',cwd);" in config
        and "constconfig:unknown=awaitreadMCPConfigFile(userPath);" in config
        and "userConfig=configasMCPConfigFile;" in config
        and "constoverrideLists=mcpServerOverrideLists(userConfig);" in config
        and all(
            f"{key}:newSet(Array.isArray(userConfig.{key})?userConfig.{key}:[])" in config
            for key in ("disabledServers", "enabledServers")
        )
    ):
        changes.append("primary user disabledServers/enabledServers")
    if "return!lists.disabledServers.has(name)&&(config.enabled!==false||lists.enabledServers.has(name));" not in config:
        changes.append("disabledServers precedence over enabledServers")

    suppress = config.partition("constsuppressServer=")[2].partition("constresult=")[0]
    guard = (
        "if(server.name===options?.activate)returnfalse;"
        "if(!isMcpServerEnabled(server.name,server,overrideLists))returntrue;"
        "constforced=overrideLists.enabledServers.has(server.name);"
        "if(!forced&&server.platforms&&!server.platforms.includes(process.platform)){"
    )
    before, matched, after = suppress.partition(guard)
    platform_block = after.partition("if(!transformContext")[0]
    if not (
        matched and "return" not in before
        and platform_block.partition("return")[1:] == ("return", "true;}")
        and re.search(r"loadCapability<MCPServer>\(mcpCapability\.id,\{[^}]*suppress:suppressServer[,}]", config)
    ):
        changes.append("platforms suppression and enabledServers override")
    return changes


def _compact_ts(text: str) -> str:
    # Keep spaces inside flag names and string values significant.
    return re.sub(
        r"""('[^'\n]*'|"[^"\n]*")|//[^\n]*|/\*[\s\S]*?\*/|\s+""",
        lambda m: f"'{m[1][1:-1]}'" if m[1] else "",
        text,
    )


def _reviewer_changes(name: str, prompt: str) -> list[str]:
    # Only the bundled prompts' indented mappings and inline lists, not arbitrary user YAML.
    parts = re.split(r"^---\s*$", prompt, maxsplit=2, flags=re.M)
    if len(parts) != 3 or parts[0].strip():
        return [f"{name} frontmatter"]
    fields = {}
    parents: list[tuple[int, str]] = []
    for line in parts[1].splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        field = re.fullmatch(r"""( *)(['"]?)([\w-]+)\2 *:(?:[ \t]+(.*))?""", line)
        if not field:
            return [f"{name} frontmatter"]
        indent, _, key, raw = field.groups()
        while parents and parents[-1][0] >= len(indent):
            parents.pop()
        if indent and not parents:
            return [f"{name} frontmatter"]
        path = parents[-1][1] + "." + key if parents else key
        if path in fields:
            return [f"{name} duplicate field"]
        value = (raw or "").strip()
        if value.startswith(("'", '"')):
            quoted = re.fullmatch(r"""('(?:[^']|'')*'|"(?:[^"\\]|\\.)*")(?:\s+#.*)?""", value)
            if not quoted:
                return [f"{name} {path} frontmatter"]
            fields[path] = quoted[1][1:-1]
        else:
            value = re.split(r"(?:^|\s+)#", value, maxsplit=1)[0].rstrip()
            if path == "description" and (
                not value[:1].isalpha() or value.lower() in {"null", "true", "false"} or ": " in value
            ):
                return [f"{name} description"]
            fields[path] = value
            if not value:
                parents.append((len(indent), path))

    ordinary = name == "reviewer"
    tools = {"read", "find", "grep", "glob", "lsp", "ast_grep"}
    finding = "output.optionalProperties.findings.elements.properties."
    if ordinary:
        tools.update(("bash", "web_search"))
        scope = ("introduced in patch", "bash read-only", "never edit files")
        expected = {
            "output.properties.overall_correctness.enum": "[correct,incorrect]",
            "output.properties.explanation.type": "string",
            "output.properties.confidence.type": "number",
            finding + "title.type": "string",
            finding + "body.type": "string",
            finding + "confidence.type": "number",
            finding + "priority.type": "number",
            finding + "file_path.type": "string",
            finding + "line_start.type": "number",
            finding + "line_end.type": "number",
        }
    else:
        scope = ("assigned repository scope only", "do not edit", "or make network calls")
        expected = {
            "output.properties.coverage_summary.type": "string",
            "output.optionalProperties.reviewed_paths.elements.type": "string",
            "output.optionalProperties.deferred.elements.properties.reason.type": "string",
            finding + "title.type": "string",
            finding + "summary.type": "string",
            finding + "rule_id.type": "string",
            finding + "category.type": "string",
            finding + "cwe.elements.type": "string",
            finding + "evidence.elements.properties.label.type": "string",
            finding + "confidence.enum": "[high,medium,low]",
            finding + "severity.enum": "[critical,high,medium,low,informational]",
            finding + "locations.elements.properties.path.type": "string",
            finding + "locations.elements.properties.start_line.type": "number",
            finding + "evidence.elements.properties.explanation.type": "string",
        }
    body = " ".join(parts[2].lower().split())
    declared = fields.get("tools", "").removeprefix("[").removesuffix("]")
    checks = {
        "name": fields.get("name") == name,
        "description": bool(fields.get("description", "").strip()),
        "scope": all(phrase in body for phrase in scope),
        "tools": {tool.strip(" '\"") for tool in declared.split(",")} == tools,
        "MCP policy": "mcp" not in fields,
        "delegation": fields.get("spawns") == ("scout" if ordinary else None),
        "model": fields.get("model") == ("@slow" if ordinary else None),
        "output": "structured" not in fields and all(
            fields.get(key, "").replace(" ", "") == value for key, value in expected.items()
        ),
    }
    return [f"{name} {label}" for label, valid in checks.items() if not valid]


def check_reviewers(timeout: int) -> dict[str, str]:
    def source(path: str) -> str:
        text = fetch_bytes(OMP_SRC + path, timeout=timeout).decode()
        if not text.strip() or text.lstrip().startswith("<"):
            raise runtime.DotAiError(f"Missing OMP source: {path}")
        return text if path.endswith(".md") else _compact_ts(text)

    changes = []
    try:
        registry = source("task/agents.ts")
        definitions = registry.partition("EMBEDDED_AGENT_DEFS")[2].partition("=[")[2].partition("];")[0]
        for name in ("reviewer", "security-reviewer"):
            path = f"prompts/agents/{name}.md"
            imported = re.search(r"import(\w+)from'\.\./" + re.escape(path) + "'", registry)
            if not imported or not any(
                set(entry.rstrip(",").split(",")) == {f"fileName:'{name}.md'", f"template:{imported[1]}"}
                for entry in re.findall(r"\{([^{}]*)\}", definitions)
            ):
                changes.append(f"{name} registration")
                continue
            changes.extend(_reviewer_changes(name, source(path)))
        discovery = source("task/discovery.ts")
        spawn = source("task/spawn-policy.ts")
        executor = source("task/executor.ts")
        mcp_scope = source("mcp/server-scope.ts")
        dispatch = source("task/structured-subagent.ts")
        resolver = source("config/model-resolver.ts")
    except (runtime.DotAiError, UnicodeError) as exc:
        return {"status": "FAIL", "message": f"Cannot read OMP reviewer sources: {exc}"}

    # Check order only where it determines precedence. Avoid matching unrelated prose or comments.
    def ordered(text: str, *signals: str) -> bool:
        start = 0
        for signal in signals:
            signal = _compact_ts(signal)
            index = text.find(signal, start)
            if index < 0:
                return False
            start = index + len(signal)
        return True

    if not ordered(
        discovery, "loadBundledAgents().filter(", "if (seen.has(agent.name)) return false", "...loadedAgents, ...bundledAgents",
    ):
        changes.append("agent shadowing")
    # An empty string or undefined permits dispatch. Require a nonempty denial in each guard.
    denial = spawn.partition("functionspawnDenial(")[2].partition("exportfunction")[0]
    guards = (
        "!canSpawnAtDepth(maxDepth, depth)",
        "blockedAgent && blockedAgent === agent",
        "!policy.enabled || (policy.allowedAgents !== null && !policy.allowedAgents.includes(agent))",
    )
    if not (
        "constpolicy=resolveSpawnPolicy(session.getSessionSpawns());" in denial
        and all(
            re.search(re.escape(_compact_ts(f"if ({guard})")) + r"\{?return(?:'[^']+'|`[^`]+`);", denial)
            for guard in guards
        )
        and "denial=spawnDenial(request.session,agentName,request.blockedAgent);if(denial)throw" in dispatch
    ):
        changes.append("parent spawn restrictions")

    # Only initialization, task addition/removal, exec expansion and wait may rewrite the list.
    child = executor.partition("constchildDepth=parentDepth+1;")[2]
    tool_setup = child.partition("toolNames,outputSchema,")[0]
    if not ordered(
        child,
        "const atMaxDepth = maxRecursionDepth >= 0 && childDepth >= maxRecursionDepth;",
        "if (agent.tools) { toolNames = structured ? agent.tools : agent.tools.filter(name => name !== 'yield');"
        "if (agent.spawns !== undefined && !toolNames.includes('task') && !atMaxDepth) {"
        "toolNames = [...toolNames, 'task']; } }",
        "if (atMaxDepth && toolNames?.includes('task')) { toolNames = toolNames.filter(name => name !== 'task'); }",
        "if (toolNames?.includes('exec')) {",
        "expanded.push('bash'); toolNames = Array.from(new Set(expanded)); }",
        "if (toolNames && !options.restrictToolNames && !toolNames.includes('wait') &&"
        "(toolNames.includes('task') || toolNames.includes('bash'))) { toolNames = [...toolNames, 'wait']; }",
        "const spawnsEnv = atMaxDepth ? '' : agent.spawns === undefined ? '' :"
        "agent.spawns === '*' ? '*' : agent.spawns.join(',');",
        "toolNames, outputSchema,", "spawns: spawnsEnv, taskDepth: childDepth,",
    ) or len(re.findall(r"toolNames=(?!=|>)", tool_setup)) != 5 or re.search(
        r"toolNames\??\.(?:push|splice|unshift)\(", tool_setup
    ):
        changes.append("child tools and delegation")
    if not (
        ordered(
            executor, "const mcpOverrides = cfgTaskAgentMcp.get(settings);",
            "const declaredMcp = Object.hasOwn(mcpOverrides, agent.name)"
            "? parseAgentMcp(mcpOverrides[agent.name]) : agent.mcp;",
            "const mcpServers = intersectMCPServers(options.mcpServers, declaredMcp);",
            "const enableMCP = !restrictToolNames && (options.enableMCP ?? true) && mcpServers?.length !== 0;",
            "enableMCP, mcpManager, mcpServers", "scopeMCPManager(mcpManager, mcpServers)",
        )
        and ordered(
            mcp_scope, "function intersectMCPServers(",
            "if (inherited === undefined) return declared; if (declared === undefined) return inherited;"
            "const allowed = new Set(inherited); return declared.filter(name => allowed.has(name));",
        )
    ):
        changes.append("MCP scope inheritance")
    lookup, _, disabled = dispatch.partition("disabledAgents=cfgTaskDisabledAgents.get(")
    if not ordered(lookup, "agent = getAgent(agents, agentName)", "if (!agent)", "throw"):
        changes.append("missing agent guard")
    if not ordered(disabled.partition("consteffectiveAgent=")[0], "if (disabledAgents.includes(agentName))", "throw"):
        changes.append("disabled agent guard")
    if not ordered(
        dispatch, "if (!schemasAllowed)", "schema: request.outputSchema", "schema: agent.output", "schema: request.session.outputSchema",
    ):
        changes.append("output schema precedence")
    # Match the input, guard and returned patterns together, not just the source label.
    model_inputs = dispatch.partition("constmodelResolution={")[2].partition("}")[0]
    bindings = (
        "requestModel:request.model", "settingsOverride:agentModelOverrides[agentName]",
        "agentModel:effectiveAgent.model", "settings:request.session.settings",
        "activeModelPattern:parentActiveModelPattern", "fallbackModelPattern:request.session.getModelString?.()",
    )
    selection = resolver.partition("functionresolveEffectiveAgentModelSelection(")[2]
    selection = selection.partition("functionresolveAgentModelSelection(")[0].replace("){return", ")return")
    if not (
        ordered(
            dispatch, "agentModelOverrides = cfgTaskAgentModelOverrides.get(request.session.settings)",
            "parentActiveModelPattern = perCallModelGrants ? undefined : request.session.getActiveModelString?.();",
            "const modelResolution = {", "resolveAgentModelSelection(modelResolution)",
        )
        and set(model_inputs.rstrip(",").split(",")) == set(bindings)
        and ordered(
            selection,
            "const requestPatterns = resolveConfiguredModelPatterns(requestModel, settings);"
            "if (requestPatterns.length > 0) return {source: requestModel, patterns: requestPatterns};",
            "const overridePatterns = resolveConfiguredModelPatterns(settingsOverride, settings);"
            "if (overridePatterns.length > 0) return {source: settingsOverride, patterns: overridePatterns};",
            "const configuredAgentPatterns = resolveConfiguredModelPatterns(agentModel, settings);",
            "if (configuredAgentPatterns.length > 0)",
            "if (!agentInheritsSessionModel) return {source: agentModel, patterns: configuredAgentPatterns};",
            "const fallback = activeModelPattern?.trim() || fallbackModelPattern?.trim() ||",
            "return {patterns: resolveConfiguredModelPatterns(fallback, settings)};",
        )
        and ordered(
            resolver, "function resolveAgentModelSelection(",
            "const {source, patterns} = resolveEffectiveAgentModelSelection(options);",
            "return {patterns, role: resolveExplicitModelRole(source, options.settings)};",
        )
    ):
        changes.append("model precedence")
    if changes:
        return {"status": "DRIFT", "message": "Review OMP reviewer contracts: " + ", ".join(changes)}
    return {"status": "OK", "message": "Bundled reviewer and security-reviewer contracts match (upstream only)"}


def _skills_policy_changes(revision: str, timeout: int) -> list[str]:
    compact = _compact_ts

    def source(path: str) -> str:
        url = f"https://raw.githubusercontent.com/vercel-labs/skills/{revision}/src/{path}"
        text = fetch_bytes(url, timeout=timeout).decode()
        if not text.strip() or text.lstrip().startswith("<"):
            raise runtime.DotAiError(f"Missing Skills CLI source: {path}")
        return re.sub(r"'(\w+)':", r"\1:", compact(text))

    def has_fields(text: str, prefix: str, *fields: str, forbid_force: bool = False) -> bool:
        # Require complete properties in the same flat object, not fragments from unrelated calls.
        pattern = re.escape(compact(prefix)) + r"\{([^{}]*)\}"
        for match in re.finditer(pattern, text):
            body = f",{match[1]},"
            if forbid_force and ",forceEnabled:" in body:
                continue
            if all(f",{compact(field)}," in body for field in fields):
                return True
        return False

    def function_start(text: str, name: str) -> str:
        # Only inspect the leading guards, up to the first closing brace.
        match = re.search(r"function" + name + r"\([^)]*\)(?::\w+)?\{([^}]*)", text)
        return match[1] if match else ""

    cli = source("cli.ts")
    add = source("commands/add/add.ts")
    config = source("config/cli.ts")
    telemetry = source("utils/telemetry.ts")
    audit = source("security/audit.ts")

    changes = []
    if not (
        has_fields(add, "'no-telemetry':", "type: 'boolean'")
        and re.search(r"[{,]noTelemetry:values\['no-telemetry'\][,}]", add)
        and compact("if (overrides.noTelemetry) { setTelemetryEnabled(false);") in config
    ):
        changes.append("add --no-telemetry handling")
    if not (
        compact("configuredTelemetryEnabled = enabled;") in function_start(telemetry, "setTelemetryEnabled")
        and compact("return configuredTelemetryEnabled ?? true;") in function_start(telemetry, "isEnabled")
        and function_start(telemetry, "track").startswith(compact("if (!isEnabled()) return;"))
    ):
        changes.append("usage telemetry guard")
    if not (
        has_fields(cli, "loadCliConfig(restArgs,", "noTelemetry: addOpts.noTelemetry", "auditOverride: addOpts.audit")
        and has_fields(
            config, "applyRuntimeConfig(loaded.config,",
            "noTelemetry: options.noTelemetry || args.includes('--no-telemetry')", "auditOverride: options.auditOverride",
        )
    ):
        changes.append("add telemetry and assessment option forwarding")
    if not (
        has_fields(
            config, "if (overrides.auditOverride === true) { setAuditPolicy(",
            "forceEnabled: true", "enabled: true", "exclude: auditFields.exclude",
        )
        and has_fields(
            config, "else if (overrides.auditOverride === false) { setAuditPolicy(",
            "enabled: false", forbid_force=True,
        )
    ):
        changes.append("assessment overrides")
    if not (
        has_fields(
            config, "else if (auditFields.enabled !== undefined || auditFields.exclude !== undefined) { setAuditPolicy(",
            "enabled: auditFields.enabled ?? true", "exclude: auditFields.exclude", forbid_force=True,
        )
        and has_fields(
            config, "else if (config.telemetry === false || overrides.noTelemetry) { setAuditPolicy(",
            "enabled: true", forbid_force=True,
        )
    ):
        changes.append("assessment settings or telemetry independence")

    enabled = function_start(audit, "isAuditEnabled")
    if not (
        compact("if (auditPolicy?.forceEnabled) return true;") in enabled
        and compact("if (auditPolicy?.enabled === false) return false;") in enabled
        and compact("if (auditPolicy?.enabled === true) { return !isEnvOptOut(process.env.DISABLE_TELEMETRY) "
                    "&& !isEnvOptOut(process.env.DO_NOT_TRACK);") in enabled
        and compact("return normalized !== '0' && normalized !== 'false';") in function_start(audit, "isEnvOptOut")
    ):
        changes.append("assessment environment opt-outs")
    if compact(".filter((slug) => !isAuditExcluded(getAuditPolicy()?.exclude, source, slug))") not in audit:
        changes.append("assessment exclusions")
    if not (
        compact("repoPrivacyPromise = repoInfoPromise.then((info) => (info ? info.private : null));") in add
        and compact("canFetchAudit = !options.bypassAudit && isAuditEnabled() && !!auditRepo;") in add
        and compact("= canFetchAudit ? repoPrivacyPromise.then((isPrivate) => "
                    "isPrivate === false ? fetchAuditData(auditRepo, auditSlugs) : null)") in add
        and has_fields(audit, "new URLSearchParams(", "source", "skills: uniqueSlugs.join(',')")
    ):
        changes.append("confirmed-public assessment requests")
    return changes


def check_skills_cli(metadata_file: Path | None, timeout: int) -> dict[str, Any]:
    expected = f">={skills.SKILLS_NODE_MINIMUM}"
    try:
        if metadata_file is not None:
            payload = load_json_file(metadata_file)
        else:
            payload = fetch_json("https://registry.npmjs.org/skills/latest", timeout=timeout)
        engines = payload.get("engines") if isinstance(payload, dict) else None
        node = engines.get("node") if isinstance(engines, dict) else None
        if not isinstance(node, str) or not node.strip():
            raise runtime.DotAiError("Missing or invalid engines.node in npm metadata")
    except runtime.DotAiError as exc:
        return {"status": "FAIL", "message": f"Cannot verify skills@latest: {exc}"}

    # Review any change in range shape rather than guessing npm semver equivalence.
    node = " ".join(node.split())
    message = f"skills@latest engines.node: {node}"
    if node != expected:
        message += f" (DotAi expects {expected}; review Node compatibility)"
    report = {
        "status": "OK" if node == expected else "DRIFT",
        "expected": expected,
        "node": node,
        "message": message,
    }
    if metadata_file is not None:
        return report

    revision = payload.get("gitHead")
    try:
        if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40}", revision):
            raise runtime.DotAiError("Missing or invalid gitHead in npm metadata")
        report["gitHead"] = revision
        report["message"] += f"; source {revision}"
        changes = _skills_policy_changes(revision, timeout)
    except (runtime.DotAiError, UnicodeError) as exc:
        report["status"] = "FAIL"
        report["message"] += f"; cannot verify Skills CLI policy: {exc}"
    else:
        if changes:
            report["status"] = "DRIFT"
            report["message"] += "; review " + ", ".join(changes)
        else:
            report["message"] += "; telemetry and assessment checks match"
    return report


def _overall_status(statuses: list[str]) -> str:
    if "FAIL" in statuses:
        return "FAIL"
    if "DRIFT" in statuses:
        return "DRIFT"
    return "OK"


def render_human_report(report: dict[str, Any]) -> None:
    routing_report = report.get("routing")
    if routing_report is not None:
        terminal.say(terminal.heading("OMP Routing Catalog"))
        if "error" in routing_report:
            terminal.say(f"  {terminal.badge('FAIL')} {routing_report['error']}", file=sys.stderr)
        for provider, pinfo in routing_report.get("providers", {}).items():
            pstatus = pinfo["status"]
            if not pinfo["inStaticCatalog"]:
                terminal.say(
                    f"  {terminal.badge(pstatus)} {provider}: absent from static models.json (runtime discovery only)"
                )
            elif pstatus == "OK":
                counts = ", ".join(
                    f"{role}={count}" for role, count in pinfo["roleValidCounts"].items()
                )
                terminal.say(
                    f"  {terminal.badge('OK')} {provider}: all recommended models verified in static catalog ({counts})"
                )
            else:
                if pinfo["missingModels"]:
                    terminal.say(
                        f"  {terminal.badge('FAIL')} {provider}: missing catalog models: {', '.join(pinfo['missingModels'])}"
                    )
                if pinfo["emptyRoles"]:
                    terminal.say(
                        f"  {terminal.badge('FAIL')} {provider}: roles with zero valid models: {', '.join(pinfo['emptyRoles'])}"
                    )

    rtk_report = report.get("rtk")
    if rtk_report is not None:
        if routing_report is not None:
            terminal.say("")
        terminal.say(terminal.heading("Linux RTK Release"))
        if "error" in rtk_report:
            terminal.say(f"  {terminal.badge('FAIL')} {rtk_report['error']}", file=sys.stderr)
        elif rtk_report["errors"]:
            for err in rtk_report["errors"]:
                terminal.say(f"  {terminal.badge('FAIL')} {err}")
        elif rtk_report.get("mode") == "latest":
            tarball_note = " (tarballs verified)" if rtk_report["verifiedTarballs"] else ""
            terminal.say(
                f"  {terminal.badge('OK')} Unpinned releases/latest recipe verified against upstream {rtk_report['latestTag']} checksums.txt and Linux assets{tarball_note}"
            )
        else:
            tarball_note = " (tarballs verified)" if rtk_report["verifiedTarballs"] else ""
            terminal.say(
                f"  {terminal.badge('OK')} Pinned RTK {rtk_report['pinnedTag']} install/update tags and Linux SHA-256 digests match upstream{tarball_note}"
            )
            if rtk_report["outdated"]:
                terminal.say(
                    f"  {terminal.badge('DRIFT')} Newer upstream RTK release available: "
                    f"{rtk_report['latestTag']} (pinned: {rtk_report['pinnedTag']})"
                )
                for target in RTK_LINUX_TARGETS:
                    digest = rtk_report["latestDigests"].get(target, "<missing>")
                    terminal.say(f"    {target}: {digest}")

    if "bootstraps" in report:
        terminal.say(terminal.heading("Linux Bootstrap Sources"))
        errors = report["bootstraps"]["errors"]
        for err in errors:
            terminal.say(f"  {terminal.badge('FAIL')} {err}")
        if not errors:
            terminal.say(f"  {terminal.badge('OK')} OMP installer and signing assets available; uv installer digest present")

    for key, title in SUMMARY_CHECKS:
        if key not in report:
            continue
        engine = report[key]
        terminal.say(terminal.heading(title))
        terminal.say(f"  {terminal.badge(engine['status'])} {engine['message']}")


def write_github_step_summary(summary_path: Path, report: dict[str, Any]) -> None:
    lines = [f"## Upstream Drift Check: `{report['status']}`", ""]
    routing_report = report.get("routing")
    if routing_report is not None:
        lines.append(f"### OMP Routing Catalog (`{routing_report['status']}`)")
        if "error" in routing_report:
            lines.append(f"- **FAIL**: {routing_report['error']}")
        for provider, pinfo in routing_report.get("providers", {}).items():
            if not pinfo["inStaticCatalog"]:
                lines.append(f"- **{provider}**: `UNVERIFIED` (dynamic runtime discovery)")
            elif pinfo["status"] == "OK":
                counts = ", ".join(
                    f"`{role}={count}`" for role, count in pinfo["roleValidCounts"].items()
                )
                lines.append(f"- **{provider}**: `OK` ({counts})")
            else:
                lines.append(
                    f"- **{provider}**: `FAIL` (missing: `{', '.join(pinfo['missingModels']) or 'none'}`, "
                    f"empty roles: `{', '.join(pinfo['emptyRoles']) or 'none'}`)"
                )
        lines.append("")

    rtk_report = report.get("rtk")
    if rtk_report is not None:
        lines.append(f"### Linux RTK Release (`{rtk_report['status']}`)")
        if "error" in rtk_report:
            lines.append(f"- **FAIL**: {rtk_report['error']}")
        elif rtk_report.get("mode") == "latest":
            lines.append(f"- Mode: `releases/latest` | Latest upstream tag: `{rtk_report['latestTag']}`")
        else:
            lines.append(
                f"- Pinned tag: `{rtk_report['pinnedTag']}` | Latest upstream tag: `{rtk_report['latestTag']}`"
            )
        lines.extend(f"- **FAIL**: {err}" for err in rtk_report.get("errors", []))
        if not rtk_report.get("errors") and rtk_report.get("outdated"):
            lines.append("- **New release digests for the selected RTK manifest**:")
            for target in RTK_LINUX_TARGETS:
                digest = rtk_report["latestDigests"].get(target, "<missing>")
                lines.append(f"  - `{target}`: `{digest}`")
        lines.append("")

    if "bootstraps" in report:
        sources = report["bootstraps"]
        lines.append(f"### Linux Bootstrap Sources (`{sources['status']}`)")
        lines.extend(f"- **FAIL**: {err}" for err in sources["errors"])
        lines.append("")

    for key, title in SUMMARY_CHECKS:
        if key not in report:
            continue
        engine = report[key]
        lines.append(f"### {title} (`{engine['status']}`)")
        lines.append(f"- {engine['message']}")
        lines.append("")

    try:
        with summary_path.open("a", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
    except OSError:
        pass


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Verify OMP routing, reviewers and MCP discovery, Linux package sources and Skills CLI compatibility."
    )
    parser.add_argument("--check-mcp", action="store_true", help="Check upstream OMP user MCP discovery")
    parser.add_argument("--check-reviewers", action="store_true", help="Check upstream OMP reviewer definitions and delegation")
    parser.add_argument(
        "--check-routing",
        action="store_true",
        help="Check routing-recommendations.json against upstream OMP model catalog",
    )
    parser.add_argument(
        "--check-rtk",
        action="store_true",
        help="Check the Linux RTK release recipe and SHA-256 digests against GitHub releases",
    )
    parser.add_argument(
        "--check-bootstraps",
        action="store_true",
        help="Check upstream OMP and uv Linux bootstrap sources without running installers",
    )
    parser.add_argument(
        "--check-skills",
        action="store_true",
        help="Check skills@latest Node.js requirements, telemetry opt-out and assessment behavior",
    )
    parser.add_argument("--skills-file", type=Path, help="Check only engines.node from saved npm metadata offline")
    parser.add_argument(
        "--fail-on-outdated",
        action="store_true",
        help="Exit nonzero on upstream drift as well as check failures",
    )
    parser.add_argument(
        "--verify-tarballs",
        action="store_true",
        help="Download Linux RTK release tarballs and verify their SHA-256 bytes directly",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON report to stdout",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=ROOT / "stack.rtk.json",
        help="Stack manifest to inspect for Linux RTK release recipe (default: stack.rtk.json)",
    )
    parser.add_argument(
        "--routing",
        type=Path,
        default=model_routing.ROUTING_RECOMMENDATIONS,
        help="Routing recommendations file to inspect (default: routing-recommendations.json)",
    )
    parser.add_argument(
        "--omp-models-url",
        help=f"Upstream OMP models.json URL (default: {DEFAULT_OMP_MODELS_URL})",
    )
    parser.add_argument(
        "--omp-models-file",
        type=Path,
        help="Offline OMP models.json fixture path",
    )
    parser.add_argument(
        "--rtk-pinned-release-file",
        type=Path,
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--rtk-latest-release-file",
        type=Path,
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=20,
        help="Network timeout in seconds per HTTP request (default: 20)",
    )
    parser.add_argument(
        "--color",
        choices=["auto", "always", "never"],
        default="auto",
        help="Color output: auto, always, or never (default: auto)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    terminal.configure_color("never" if args.json else args.color)

    run_all = not (
        args.check_routing or args.check_rtk or args.check_bootstraps
        or args.check_skills or args.check_mcp or args.check_reviewers
    )

    report: dict[str, Any] = {}
    if run_all or args.check_routing:
        try:
            report["routing"] = check_routing_catalog(
                args.routing,
                models_file=args.omp_models_file,
                models_url=args.omp_models_url,
                timeout=args.timeout,
            )
        except runtime.DotAiError as exc:
            report["routing"] = {"status": "FAIL", "error": str(exc)}

    if run_all or args.check_rtk:
        try:
            report["rtk"] = check_rtk_release(
                args.manifest,
                pinned_release_file=args.rtk_pinned_release_file,
                latest_release_file=args.rtk_latest_release_file,
                verify_tarballs=args.verify_tarballs,
                timeout=args.timeout,
            )
        except (runtime.DotAiError, UnicodeError) as exc:
            report["rtk"] = {"status": "FAIL", "error": str(exc)}

    if run_all or args.check_bootstraps:
        report["bootstraps"] = check_bootstrap_sources(args.timeout)
    if run_all or args.check_skills:
        report["skills"] = check_skills_cli(args.skills_file, args.timeout)
    if run_all or args.check_mcp:
        report["mcp"] = check_mcp_discovery(args.timeout)
    if run_all or args.check_reviewers:
        report["reviewers"] = check_reviewers(args.timeout)

    overall = _overall_status([result["status"] for result in report.values()])
    if len(report) == 1 and "error" in (single := next(iter(report.values()))):
        report["error"] = single["error"]
    report = {"status": overall, **report}

    summary_env = os.environ.get("GITHUB_STEP_SUMMARY", "").strip()
    if summary_env:
        write_github_step_summary(Path(summary_env), report)

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        render_human_report(report)

    if overall == "FAIL":
        return 1
    if overall == "DRIFT" and args.fail_on_outdated:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
