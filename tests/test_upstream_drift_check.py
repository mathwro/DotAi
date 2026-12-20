from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from http.client import IncompleteRead
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_upstream


X86_TARGET = "x86_64-unknown-linux-musl"
ARM_TARGET = "aarch64-unknown-linux-gnu"
PINNED_X86_DIGEST = "1" * 64
PINNED_ARM_DIGEST = "2" * 64
NEWER_X86_DIGEST = "a" * 64
NEWER_ARM_DIGEST = "b" * 64
SKILLS_REVISION = "ab" * 20
SKILLS_SRC = f"https://raw.githubusercontent.com/vercel-labs/skills/{SKILLS_REVISION}/src/"
OMP_SRC = check_upstream.OMP_MAIN + "packages/coding-agent/src/"


def reviewer_sources() -> dict[str, bytes]:
    return {
        OMP_SRC + "task/agents.ts": b"""
            import ordinary from '../prompts/agents/reviewer.md';
            import security from '../prompts/agents/security-reviewer.md';
            const EMBEDDED_AGENT_DEFS = [
                {fileName: 'reviewer.md', template: ordinary},
                {template: security, fileName: 'security-reviewer.md'},
            ];
        """,
        OMP_SRC + "prompts/agents/reviewer.md": b"""---
name: reviewer
description: Code review specialist
model: '@slow'
spawns: scout
tools: [bash, read, glob, ast_grep, grep, find, lsp, web_search]
output:
  properties:
    overall_correctness:
      enum: [correct, incorrect]
    explanation:
      type: string
    confidence:
      type: number
  optionalProperties:
    findings:
      elements:
        properties:
          title:
            type: string
          body:
            type: string
          confidence:
            type: number
          priority:
            type: number
          file_path:
            type: string
          line_start:
            type: number
          line_end:
            type: number
---
Introduced in patch. Bash read-only. Never edit files.
""",
        OMP_SRC + "prompts/agents/security-reviewer.md": b"""---
name: security-reviewer
description: Read-only security specialist
tools: read, find, grep, glob, lsp, ast_grep
output:
  properties:
    coverage_summary:
      type: string
  optionalProperties:
    reviewed_paths:
      elements:
        type: string
    deferred:
      elements:
        properties:
          reason:
            type: string
    findings:
      elements:
        properties:
          rule_id:
            type: string
          title:
            type: string
          summary:
            type: string
          category:
            type: string
          cwe:
            elements:
              type: string
          confidence:
            enum: [high, medium, low]
          severity:
            enum: [critical, high, medium, low, informational]
          locations:
            elements:
              properties:
                path:
                  type: string
                start_line:
                  type: number
          evidence:
            elements:
              properties:
                label:
                  type: string
                explanation:
                  type: string
---
Review assigned repository scope only. Do not edit, execute payloads, or make network calls.
""",
        OMP_SRC + "task/discovery.ts": b"""
            const bundledAgents = loadBundledAgents().filter(agent => {
                if (seen.has(agent.name)) return false;
                return true;
            });
            return {agents: [...loadedAgents, ...bundledAgents]};
        """,
        OMP_SRC + "task/spawn-policy.ts": b"""
            function spawnDenial(session, agent, blockedAgent) {
                if (!canSpawnAtDepth(maxDepth, depth)) return 'too deep';
                if (blockedAgent && blockedAgent === agent) { return `recursive ${agent}`; }
                const policy = resolveSpawnPolicy(session.getSessionSpawns());
                if (!policy.enabled || (policy.allowedAgents !== null && !policy.allowedAgents.includes(agent))) return 'denied';
            }
        """,
        OMP_SRC + "task/executor.ts": b"""
            const childDepth = parentDepth + 1;
            const atMaxDepth = maxRecursionDepth >= 0 && childDepth >= maxRecursionDepth;
            if (agent.tools) {
                toolNames = structured ? agent.tools : agent.tools.filter(name => name !== 'yield');
                if (agent.spawns !== undefined && !toolNames.includes('task') && !atMaxDepth) {
                    toolNames = [...toolNames, 'task'];
                }
            }
            if (atMaxDepth && toolNames?.includes('task')) {
                toolNames = toolNames.filter(name => name !== 'task');
            }
            if (toolNames?.includes('exec')) {
                const backends = resolveEvalBackends(settings);
                const expanded = toolNames.filter(name => name !== 'exec');
                if (backends.python || backends.js) expanded.push('eval');
                expanded.push('bash');
                toolNames = Array.from(new Set(expanded));
            }
            if (toolNames && !options.restrictToolNames && !toolNames.includes('wait') &&
                (toolNames.includes('task') || toolNames.includes('bash'))) {
                toolNames = [...toolNames, 'wait'];
            }
            const spawnsEnv = atMaxDepth ? '' : agent.spawns === undefined ? ''
                : agent.spawns === '*' ? '*' : agent.spawns.join(',');
            const mcpOverrides = cfgTaskAgentMcp.get(settings);
            const declaredMcp = Object.hasOwn(mcpOverrides, agent.name)
                ? parseAgentMcp(mcpOverrides[agent.name]) : agent.mcp;
            const mcpServers = intersectMCPServers(options.mcpServers, declaredMcp);
            const enableMCP = !restrictToolNames && (options.enableMCP ?? true) && mcpServers?.length !== 0;
            const child = {toolNames, outputSchema, spawns: spawnsEnv, taskDepth: childDepth,
                enableMCP, mcpManager, mcpServers};
            scopeMCPManager(mcpManager, mcpServers);
        """,
        OMP_SRC + "mcp/server-scope.ts": b"""
            function intersectMCPServers(inherited, declared) {
                if (inherited === undefined) return declared;
                if (declared === undefined) return inherited;
                const allowed = new Set(inherited);
                return declared.filter(name => allowed.has(name));
            }
        """,
        OMP_SRC + "task/structured-subagent.ts": b"""
            if (!schemasAllowed) return {schema: undefined};
            if (Object.hasOwn(request, 'outputSchema')) return {schema: request.outputSchema};
            if (agent.output !== undefined) return {schema: agent.output};
            if (request.session.outputSchema !== undefined) return {schema: request.session.outputSchema};
            const denial = spawnDenial(request.session, agentName, request.blockedAgent);
            if (denial) throw new Error();
            const agent = getAgent(agents, agentName);
            if (!agent) throw new Error();
            const disabledAgents = cfgTaskDisabledAgents.get(request.session.settings);
            if (disabledAgents.includes(agentName)) throw new Error();
            const agentModelOverrides = cfgTaskAgentModelOverrides.get(request.session.settings);
            const parentActiveModelPattern = perCallModelGrants ? undefined : request.session.getActiveModelString?.();
            const modelResolution = {requestModel: request.model, settingsOverride: agentModelOverrides[agentName],
                agentModel: effectiveAgent.model, settings: request.session.settings,
                activeModelPattern: parentActiveModelPattern, fallbackModelPattern: request.session.getModelString?.()};
            resolveAgentModelSelection(modelResolution);
        """,
        OMP_SRC + "config/model-resolver.ts": b"""
            function resolveEffectiveAgentModelSelection(options) {
                const {requestModel, settingsOverride, agentModel, settings, activeModelPattern, fallbackModelPattern} = options;
                const requestPatterns = resolveConfiguredModelPatterns(requestModel, settings);
                if (requestPatterns.length > 0) return {source: requestModel, patterns: requestPatterns};
                const overridePatterns = resolveConfiguredModelPatterns(settingsOverride, settings);
                if (overridePatterns.length > 0) return {source: settingsOverride, patterns: overridePatterns};
                const configuredAgentPatterns = resolveConfiguredModelPatterns(agentModel, settings);
                if (configuredAgentPatterns.length > 0) {
                    if (!agentInheritsSessionModel) return {source: agentModel, patterns: configuredAgentPatterns};
                }
                const fallback = activeModelPattern?.trim() || fallbackModelPattern?.trim() || '';
                return {patterns: resolveConfiguredModelPatterns(fallback, settings)};
            }
            function resolveAgentModelSelection(options) {
                const {source, patterns} = resolveEffectiveAgentModelSelection(options);
                return {patterns, role: resolveExplicitModelRole(source, options.settings)};
            }
        """,
    }


def make_rtk_install_script(tag: str, x86_digest: str, arm_digest: str) -> str:
    return (
        f'set -eu; case "$(uname -m)" in '
        f"x86_64|amd64) target={X86_TARGET}; digest={x86_digest};; "
        f"arm64|aarch64) target={ARM_TARGET}; digest={arm_digest};; "
        f'*) printf "Unsupported RTK architecture\\n" >&2; exit 1;; esac; '
        f'tmp=$(mktemp -d); trap \'rm -rf "$tmp"\' EXIT; '
        f'curl -fsSL "https://github.com/rtk-ai/rtk/releases/download/{tag}/rtk-${{target}}.tar.gz" '
        f'-o "$tmp/rtk.tar.gz"; printf \'%s  %s\\n\' "$digest" "$tmp/rtk.tar.gz" | sha256sum -c -'
    )


def make_rtk_update_script(
    tag: str,
    x86_digest: str,
    arm_digest: str,
    *,
    guard_version: str | None = None,
) -> str:
    bare = guard_version if guard_version is not None else tag.removeprefix("v")
    body = make_rtk_install_script(tag, x86_digest, arm_digest)
    return (
        f'current=$(rtk --version 2>/dev/null || true); current=${{current#rtk }}; '
        f'if [ -n "$current" ] && [ "$(printf \'%s\\n\' \'{bare}\' "$current" | sort -V | sed -n \'1p\')" = \'{bare}\' ]; '
        f'then printf \'RTK %s is already at least {bare}\\n\' "$current"; '
        f"else {body}; fi"
    )


def make_manifest(
    *,
    install_tag: str = "v0.50.0",
    update_tag: str = "v0.50.0",
    install_x86: str = PINNED_X86_DIGEST,
    install_arm: str = PINNED_ARM_DIGEST,
    update_x86: str = PINNED_X86_DIGEST,
    update_arm: str = PINNED_ARM_DIGEST,
    update_guard_version: str | None = None,
) -> dict:
    return {
        "version": 1,
        "packages": [
            {
                "name": "RTK",
                "check": ["rtk", "--version"],
                "minimumVersion": "0.43",
                "install": {
                    "windows": [["scoop", "install", "rtk"]],
                    "macos": [["brew", "install", "rtk"]],
                    "linux": [make_rtk_install_script(install_tag, install_x86, install_arm)],
                },
                "update": {
                    "windows": [["scoop", "update", "rtk"]],
                    "macos": [["brew", "upgrade", "rtk"]],
                    "linux": [
                        make_rtk_update_script(
                            update_tag,
                            update_x86,
                            update_arm,
                            guard_version=update_guard_version,
                        )
                    ],
                },
            }
        ],
        "skills": [],
        "marketplaces": [],
        "plugins": [],
        "ompExtensions": ["~/.pi/agent/extensions/rtk.ts"],
        "ompRouting": None,
        "mcp": {"target": "~/.omp/agent/mcp.json", "servers": {}},
    }


def make_routing_recommendations() -> dict:
    return {
        "version": 1,
        "agentModelOverrides": {"sonic": "@smol", "task": "@task"},
        "providers": {
            "github-copilot": {
                "roles": {
                    "default": ["github-copilot/alpha-main", "github-copilot/alpha-fallback"],
                    "task": ["github-copilot/alpha-task"],
                    "smol": ["github-copilot/alpha-fast"],
                    "slow": ["github-copilot/alpha-deep:high"],
                }
            },
            "openai-codex": {
                "roles": {
                    "default": ["openai-codex/codex-main"],
                    "task": ["openai-codex/codex-task"],
                    "smol": ["openai-codex/codex-fast"],
                    "slow": ["openai-codex/codex-deep:high"],
                }
            },
            "anthropic": {
                "roles": {
                    "default": ["anthropic/claude-main"],
                    "task": ["anthropic/claude-task"],
                    "smol": ["anthropic/claude-fast"],
                    "slow": ["anthropic/claude-main:high"],
                }
            },
        },
    }


def make_compact_omp_catalog(provider_models: dict[str, list[str]]) -> dict:
    return {
        "version": 1,
        "keys": ["name"],
        "booleanShapes": [],
        "nodes": [],
        "compat": [],
        "providers": [
            [provider, None, [[model_id, [0]] for model_id in models]]
            for provider, models in provider_models.items()
        ],
    }


def make_release_payload(
    tag: str,
    x86_digest: str,
    arm_digest: str,
    *,
    include_digest_field: bool = True,
    checksums_url: str | None = None,
    x86_download_url: str = "https://download.invalid/rtk-x86.tar.gz",
    arm_download_url: str = "https://download.invalid/rtk-arm.tar.gz",
) -> dict:
    assets = [
        {
            "name": f"rtk-{X86_TARGET}.tar.gz",
            "digest": f"sha256:{x86_digest}" if include_digest_field else None,
            "browser_download_url": x86_download_url,
        },
        {
            "name": f"rtk-{ARM_TARGET}.tar.gz",
            "digest": f"sha256:{arm_digest}" if include_digest_field else None,
            "browser_download_url": arm_download_url,
        },
    ]
    if checksums_url:
        assets.append(
            {
                "name": "checksums.txt",
                "digest": None,
                "browser_download_url": checksums_url,
            }
        )
    return {"tag_name": tag, "assets": assets}


class UpstreamDriftCheckTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.manifest_path = self.root / "stack.example.json"
        self.routing_path = self.root / "routing-recommendations.json"
        self.omp_catalog_path = self.root / "omp-models.json"
        self.rtk_pinned_path = self.root / "rtk-pinned.json"
        self.rtk_latest_path = self.root / "rtk-latest.json"

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def write_json(self, path: Path, payload: object) -> Path:
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        return path

    def full_provider_models(self) -> dict[str, list[str]]:
        return {
            "github-copilot": ["alpha-main", "alpha-fallback", "alpha-task", "alpha-fast", "alpha-deep"],
            "openai-codex": ["codex-main", "codex-task", "codex-fast", "codex-deep"],
            "anthropic": ["claude-main", "claude-task", "claude-fast"],
        }

    def run_cli(self, *args: str) -> tuple[int, str, str]:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = check_upstream.main(["--color", "never", *args])
        return code, stdout.getvalue(), stderr.getvalue()

    def test_default_rtk_check_verifies_optional_stack_against_latest_checksums(self) -> None:
        latest = make_release_payload(
            "v1.2.0",
            NEWER_X86_DIGEST,
            NEWER_ARM_DIGEST,
            checksums_url="https://download.invalid/checksums.txt",
        )
        self.write_json(self.rtk_latest_path, latest)
        checksums_body = (
            f"{NEWER_X86_DIGEST}  rtk-{X86_TARGET}.tar.gz\n"
            f"{NEWER_ARM_DIGEST}  rtk-{ARM_TARGET}.tar.gz\n"
        ).encode("utf-8")

        with mock.patch.object(check_upstream, "fetch_bytes", return_value=checksums_body):
            code, out, err = self.run_cli(
                "--check-rtk",
                "--fail-on-outdated",
                "--rtk-latest-release-file",
                str(self.rtk_latest_path),
            )

        self.assertEqual(code, 0, msg=out + err)
        self.assertEqual(err, "")
        self.assertIn("[OK]", out)
        self.assertIn("v1.2.0", out)

    def test_rtk_check_fails_when_latest_release_checksums_disagree_with_asset_digests(self) -> None:
        real_example = ROOT / "stack.rtk.json"
        latest = make_release_payload(
            "v1.2.0",
            NEWER_X86_DIGEST,
            NEWER_ARM_DIGEST,
            checksums_url="https://download.invalid/checksums.txt",
        )
        self.write_json(self.rtk_latest_path, latest)
        bad_checksums = (
            f"{'9' * 64}  rtk-{X86_TARGET}.tar.gz\n"
            f"{NEWER_ARM_DIGEST}  rtk-{ARM_TARGET}.tar.gz\n"
        ).encode("utf-8")

        with mock.patch.object(check_upstream, "fetch_bytes", return_value=bad_checksums):
            code, out, _ = self.run_cli(
                "--check-rtk",
                "--manifest",
                str(real_example),
                "--rtk-latest-release-file",
                str(self.rtk_latest_path),
            )

        self.assertEqual(code, 1)
        self.assertIn("[FAIL]", out)
        self.assertIn("checksums.txt", out)

    def test_rtk_check_passes_when_manifest_and_upstream_digests_match(self) -> None:
        self.write_json(self.manifest_path, make_manifest())
        release = make_release_payload("v0.50.0", PINNED_X86_DIGEST, PINNED_ARM_DIGEST)
        self.write_json(self.rtk_pinned_path, release)
        self.write_json(self.rtk_latest_path, release)

        code, out, err = self.run_cli(
            "--check-rtk",
            "--manifest",
            str(self.manifest_path),
            "--rtk-pinned-release-file",
            str(self.rtk_pinned_path),
            "--rtk-latest-release-file",
            str(self.rtk_latest_path),
        )

        self.assertEqual(code, 0, msg=out + err)
        self.assertEqual(err, "")
        self.assertIn("[OK]", out)
        self.assertIn("v0.50.0", out)
    def test_rtk_check_fails_when_install_and_update_digests_disagree(self) -> None:
        self.write_json(
            self.manifest_path,
            make_manifest(update_x86="9" * 64),
        )
        release = make_release_payload("v0.50.0", PINNED_X86_DIGEST, PINNED_ARM_DIGEST)
        self.write_json(self.rtk_pinned_path, release)
        self.write_json(self.rtk_latest_path, release)

        code, out, err = self.run_cli(
            "--check-rtk",
            "--manifest",
            str(self.manifest_path),
            "--rtk-pinned-release-file",
            str(self.rtk_pinned_path),
            "--rtk-latest-release-file",
            str(self.rtk_latest_path),
        )

        self.assertEqual(code, 1)
        self.assertIn("[FAIL]", out)
        self.assertIn(X86_TARGET, out)

    def test_rtk_check_fails_when_update_version_guard_disagrees_with_url_tag(self) -> None:
        self.write_json(
            self.manifest_path,
            make_manifest(update_guard_version="0.49.0"),
        )
        release = make_release_payload("v0.50.0", PINNED_X86_DIGEST, PINNED_ARM_DIGEST)
        self.write_json(self.rtk_pinned_path, release)
        self.write_json(self.rtk_latest_path, release)

        code, out, _ = self.run_cli(
            "--check-rtk",
            "--manifest",
            str(self.manifest_path),
            "--rtk-pinned-release-file",
            str(self.rtk_pinned_path),
            "--rtk-latest-release-file",
            str(self.rtk_latest_path),
        )

        self.assertEqual(code, 1)
        self.assertIn("[FAIL]", out)
        self.assertIn("0.49.0", out)

    def test_rtk_check_fails_when_upstream_asset_digest_differs_from_pinned(self) -> None:
        self.write_json(self.manifest_path, make_manifest())
        tampered = make_release_payload("v0.50.0", PINNED_X86_DIGEST, "f" * 64)
        self.write_json(self.rtk_pinned_path, tampered)
        self.write_json(self.rtk_latest_path, tampered)

        code, out, _ = self.run_cli(
            "--check-rtk",
            "--manifest",
            str(self.manifest_path),
            "--rtk-pinned-release-file",
            str(self.rtk_pinned_path),
            "--rtk-latest-release-file",
            str(self.rtk_latest_path),
        )

        self.assertEqual(code, 1)
        self.assertIn("[FAIL]", out)
        self.assertIn(ARM_TARGET, out)

    def test_rtk_check_reports_drift_for_newer_upstream_release_and_honors_fail_on_outdated(self) -> None:
        self.write_json(self.manifest_path, make_manifest())
        pinned = make_release_payload("v0.50.0", PINNED_X86_DIGEST, PINNED_ARM_DIGEST)
        latest = make_release_payload("v1.2.0", NEWER_X86_DIGEST, NEWER_ARM_DIGEST)
        self.write_json(self.rtk_pinned_path, pinned)
        self.write_json(self.rtk_latest_path, latest)

        code, out, _ = self.run_cli(
            "--check-rtk",
            "--manifest",
            str(self.manifest_path),
            "--rtk-pinned-release-file",
            str(self.rtk_pinned_path),
            "--rtk-latest-release-file",
            str(self.rtk_latest_path),
        )
        self.assertEqual(code, 0, msg=out)
        self.assertIn("[DRIFT]", out)
        self.assertIn("v1.2.0", out)
        self.assertIn(NEWER_X86_DIGEST, out)
        self.assertIn(NEWER_ARM_DIGEST, out)

        strict_code, strict_out, _ = self.run_cli(
            "--check-rtk",
            "--fail-on-outdated",
            "--manifest",
            str(self.manifest_path),
            "--rtk-pinned-release-file",
            str(self.rtk_pinned_path),
            "--rtk-latest-release-file",
            str(self.rtk_latest_path),
        )
        self.assertEqual(strict_code, 1)
        self.assertIn("[DRIFT]", strict_out)

    def test_rtk_check_supports_checksums_txt_fallback_and_tarball_verification(self) -> None:
        x86_bytes = b"synthetic-x86-tarball"
        arm_bytes = b"synthetic-arm-tarball"
        x86_sha = hashlib.sha256(x86_bytes).hexdigest()
        arm_sha = hashlib.sha256(arm_bytes).hexdigest()

        self.write_json(
            self.manifest_path,
            make_manifest(
                install_x86=x86_sha,
                install_arm=arm_sha,
                update_x86=x86_sha,
                update_arm=arm_sha,
            ),
        )
        checksums_url = "https://download.invalid/checksums.txt"
        x86_url = "https://download.invalid/rtk-x86.tar.gz"
        arm_url = "https://download.invalid/rtk-arm.tar.gz"
        release = make_release_payload(
            "v0.50.0",
            x86_sha,
            arm_sha,
            include_digest_field=False,
            checksums_url=checksums_url,
            x86_download_url=x86_url,
            arm_download_url=arm_url,
        )
        self.write_json(self.rtk_pinned_path, release)
        self.write_json(self.rtk_latest_path, release)

        checksums_body = (
            f"{x86_sha}  rtk-{X86_TARGET}.tar.gz\n"
            f"{arm_sha}  rtk-{ARM_TARGET}.tar.gz\n"
        ).encode("utf-8")
        responses = {
            checksums_url: checksums_body,
            x86_url: x86_bytes,
            arm_url: arm_bytes,
        }

        with mock.patch.object(check_upstream, "fetch_bytes", side_effect=lambda url, **_: responses[url]):
            code, out, _ = self.run_cli(
                "--check-rtk",
                "--verify-tarballs",
                "--manifest",
                str(self.manifest_path),
                "--rtk-pinned-release-file",
                str(self.rtk_pinned_path),
                "--rtk-latest-release-file",
                str(self.rtk_latest_path),
            )

        self.assertEqual(code, 0, msg=out)
        self.assertIn("[OK]", out)

    def test_routing_check_passes_with_compact_and_provider_object_and_list_catalogs(self) -> None:
        self.write_json(self.routing_path, make_routing_recommendations())

        compact = make_compact_omp_catalog(self.full_provider_models())
        provider_dict = {
            provider: {model_id: {"name": model_id} for model_id in models}
            for provider, models in self.full_provider_models().items()
        }
        record_list = [
            {"provider": provider, "id": model_id}
            for provider, models in self.full_provider_models().items()
            for model_id in models
        ]

        for shape_name, payload in (
            ("compact", compact),
            ("provider_dict", provider_dict),
            ("record_list", record_list),
        ):
            with self.subTest(shape=shape_name):
                self.write_json(self.omp_catalog_path, payload)
                code, out, err = self.run_cli(
                    "--check-routing",
                    "--routing",
                    str(self.routing_path),
                    "--omp-models-file",
                    str(self.omp_catalog_path),
                )
                self.assertEqual(code, 0, msg=out + err)
                self.assertIn("[OK]", out)

    def test_routing_check_fails_when_static_provider_references_missing_model_id(self) -> None:
        self.write_json(self.routing_path, make_routing_recommendations())
        models = self.full_provider_models()
        models["github-copilot"].remove("alpha-fallback")
        self.write_json(self.omp_catalog_path, make_compact_omp_catalog(models))

        code, out, _ = self.run_cli(
            "--check-routing",
            "--routing",
            str(self.routing_path),
            "--omp-models-file",
            str(self.omp_catalog_path),
        )

        self.assertEqual(code, 1)
        self.assertIn("[FAIL]", out)
        self.assertIn("github-copilot/alpha-fallback", out)

    def test_routing_check_fails_when_role_has_zero_valid_models_in_catalog(self) -> None:
        self.write_json(self.routing_path, make_routing_recommendations())
        models = self.full_provider_models()
        models["anthropic"] = ["claude-main", "claude-task"]  # smol model missing -> 0 valid models for smol
        self.write_json(self.omp_catalog_path, make_compact_omp_catalog(models))

        code, out, _ = self.run_cli(
            "--check-routing",
            "--routing",
            str(self.routing_path),
            "--omp-models-file",
            str(self.omp_catalog_path),
            "--json",
        )

        self.assertEqual(code, 1)
        report = json.loads(out)
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["routing"]["status"], "FAIL")
        anthropic_report = report["routing"]["providers"]["anthropic"]
        self.assertIn("anthropic/claude-fast", anthropic_report["missingModels"])
        self.assertIn("smol", anthropic_report["emptyRoles"])

    def test_routing_check_reports_dynamic_provider_unverified_without_crashing(self) -> None:
        self.write_json(self.routing_path, make_routing_recommendations())
        models = self.full_provider_models()
        del models["openai-codex"]
        self.write_json(self.omp_catalog_path, make_compact_omp_catalog(models))

        code, out, _ = self.run_cli(
            "--check-routing",
            "--routing",
            str(self.routing_path),
            "--omp-models-file",
            str(self.omp_catalog_path),
            "--json",
        )

        self.assertEqual(code, 0, msg=out)
        report = json.loads(out)
        self.assertEqual(report["routing"]["providers"]["openai-codex"]["inStaticCatalog"], False)
        self.assertEqual(report["routing"]["providers"]["openai-codex"]["status"], "UNVERIFIED")

    def bootstrap_sources(self):
        installer = b"#!/bin/sh\nset -e\n"
        return {
            **reviewer_sources(),
            "https://registry.npmjs.org/skills/latest": json.dumps({
                "version": "99.0.0", "gitHead": SKILLS_REVISION,
                "engines": {"node": f">={check_upstream.skills.SKILLS_NODE_MINIMUM}"}
            }).encode(),
            SKILLS_SRC + "cli.ts": b"""
                const { config } = await loadCliConfig(restArgs, {
                  noConfig: addOpts.noConfig, noTelemetry: addOpts.noTelemetry, auditOverride: addOpts.audit,
                });
                await runAdd(addSource, { ...addOpts, config });
            """,
            SKILLS_SRC + "commands/add/add.ts": b"""
                const ADD_OPTIONS = { 'no-telemetry': { type: 'boolean' } };
                const options: AddOptions = { noTelemetry: values['no-telemetry'] };
                const repoPrivacyPromise = repoInfoPromise.then((info) => (info ? info.private : null));
                const canFetchAudit = !options.bypassAudit && isAuditEnabled() && !!auditRepo;
                const auditPromise = canFetchAudit
                  ? repoPrivacyPromise.then((isPrivate) =>
                      isPrivate === false ? fetchAuditData(auditRepo, auditSlugs) : null
                    )
                  : Promise.resolve(null);
            """,
            SKILLS_SRC + "config/cli.ts": b"""
                applyRuntimeConfig(loaded.config, {
                  noTelemetry: options.noTelemetry || args.includes('--no-telemetry'),
                  auditOverride: options.auditOverride,
                });
                if (overrides.noTelemetry) {
                  setTelemetryEnabled(false);
                } else if (config.telemetry !== undefined) {
                  setTelemetryEnabled(config.telemetry);
                }
                if (overrides.auditOverride === true) {
                  setAuditPolicy({ forceEnabled: true, enabled: true, exclude: auditFields.exclude });
                } else if (overrides.auditOverride === false) {
                  setAuditPolicy({ enabled: false, exclude: auditFields.exclude });
                } else if (auditFields.enabled !== undefined || auditFields.exclude !== undefined) {
                  setAuditPolicy({ enabled: auditFields.enabled ?? true, exclude: auditFields.exclude });
                } else if (config.telemetry === false || overrides.noTelemetry) {
                  // Keep assessments independent of usage reporting.
                  setAuditPolicy({ enabled: true });
                }
            """,
            SKILLS_SRC + "utils/telemetry.ts": b"""
                export function setTelemetryEnabled(enabled: boolean | undefined): void {
                  configuredTelemetryEnabled = enabled;
                }
                export function isEnabled(): boolean {
                  if (isTelemetryEnvOptedOut()) return false;
                  return configuredTelemetryEnabled ?? true;
                }
                export function track(data: TelemetryData): void {
                  if (!isEnabled()) return;
                }
            """,
            SKILLS_SRC + "security/audit.ts": b"""
                function isEnvOptOut(value: string | undefined): boolean {
                  if (!value) return false;
                  const normalized = value.trim().toLowerCase();
                  return normalized !== '0' && normalized !== 'false';
                }
                export function isAuditEnabled(): boolean {
                  const auditPolicy = getAuditPolicy();
                  if (auditPolicy?.forceEnabled) return true;
                  if (auditPolicy?.enabled === false) return false;
                  if (auditPolicy?.enabled === true) {
                    return !isEnvOptOut(process.env.DISABLE_TELEMETRY) && !isEnvOptOut(process.env.DO_NOT_TRACK);
                  }
                  return isTelemetryEnabled();
                }
                const uniqueSlugs = [...new Set(skillSlugs)].filter(
                  (slug) => !isAuditExcluded(getAuditPolicy()?.exclude, source, slug)
                );
                const params = new URLSearchParams({ source, skills: uniqueSlugs.join(',') });
            """,
            check_upstream.OMP_DISCOVERY_URL: (
                b'const userAgentDir = getAgentDir(); expandEnvVarsDeep(data.mcpServers);'
                b'const platforms = parseMcpPlatforms(serverConfig.platforms);'
                b'result.push({name: serverName, enabled, platforms, command: serverConfig.command});'
                b'{path: path.join(userAgentDir, "mcp.json"), level: "user"},'
                b'{path: path.join(userAgentDir, ".mcp.json"), level: "user"}'
            ),
            OMP_SRC + "discovery/helpers.ts": b"""
                const MCP_PLATFORMS: Record<NodeJS.Platform, true> = {
                    aix: true, android: true, cygwin: true, darwin: true, freebsd: true, haiku: true,
                    linux: true, netbsd: true, openbsd: true, sunos: true, win32: true,
                };
                export function parseMcpPlatforms(value: unknown): NodeJS.Platform[] | undefined {
                    if (!Array.isArray(value) ||
                        !value.every(entry => typeof entry === "string" && Object.hasOwn(MCP_PLATFORMS, entry))) {
                        return undefined;
                    }
                    return value as NodeJS.Platform[];
                }
            """,
            OMP_SRC + "mcp/config.ts": b"""
                function mcpServerOverrideLists(userConfig) {
                    return {
                        disabledServers: new Set(Array.isArray(userConfig.disabledServers) ? userConfig.disabledServers : []),
                        enabledServers: new Set(Array.isArray(userConfig.enabledServers) ? userConfig.enabledServers : []),
                    };
                }
                function isMcpServerEnabled(name, config, lists) {
                    return !lists.disabledServers.has(name) && (config.enabled !== false || lists.enabledServers.has(name));
                }
                const userPath = getMCPConfigPath("user", cwd);
                const config: unknown = await readMCPConfigFile(userPath);
                userConfig = config as MCPConfigFile;
                const overrideLists = mcpServerOverrideLists(userConfig);
                const suppressServer = (server) => {
                    if (server.name === options?.activate) return false;
                    if (!isMcpServerEnabled(server.name, server, overrideLists)) return true;
                    const forced = overrideLists.enabledServers.has(server.name);
                    if (!forced && server.platforms && !server.platforms.includes(process.platform)) {
                        if (owner) { dropped[server.name] = {kind: "platform"}; }
                        return true; }
                    if (!transformContext || forced || server.enabled === true) return false;
                };
                const result = await loadCapability<MCPServer>(mcpCapability.id, {cwd, suppress: suppressServer,});
            """,
            check_upstream.OMP_MCP_DOC_URL: b"# MCP\\nother tools' home-directory configs are never read",
            check_upstream.OMP_CONNECTION_URL: (
                b'export function isSameMCPConnection(left, right) {\n'
                b'if (!Bun.deepEquals(left.auth, right.auth) || !Bun.deepEquals(left.oauth, right.oauth)) return false;\n'
                b'if ((left.requestIdFormat ?? "number") !== (right.requestIdFormat ?? "number")) return false;\n'
                b'const leftTransport = left.transport ?? (left.command ? "stdio" : left.url ? "http" : "stdio");\n'
                b'if (leftTransport !== rightTransport) return false;\n'
                b'if (leftTransport === "stdio") return left.command === right.command && '
                b'Bun.deepEquals(left.args, right.args) && Bun.deepEquals(left.env, right.env) && left.cwd === right.cwd;\n'
                b'return left.url === right.url && Bun.deepEquals(left.headers, right.headers);\n'
                b'}\nequivalent: isSameMCPConnection,'
            ),
            "https://omp.sh/install": installer,
            "https://raw.githubusercontent.com/can1357/oh-my-pi/main/scripts/install.sh": installer,
            "https://build.stencil.so/api/products/omp/latest/linux-x86_64?channel=stable": b'{"version":"9.1.0"}',
            "https://build.stencil.so/web/omp/9.1.0/omp-build-manifest.txt": (
                b"product omp\nversion 9.1.0\nchannel stable\nfile " + b"a" * 64 + b" 123 linux-x86_64 omp-linux-x64\n"
            ),
            "https://build.stencil.so/web/omp/9.1.0/omp-build-manifest.txt.sig": b"signature",
            "https://api.github.com/repos/astral-sh/uv/releases/latest": json.dumps({
                "assets": [{"name": "uv-installer.sh", "digest": "sha256:" + "f" * 64}]
            }).encode(),
        }

    def test_bootstrap_failures_are_reported_without_reading_local_recipes(self) -> None:
        for url, body, expected in (
            ("https://omp.sh/install", b"<html>not a script", "OMP"),
            ("https://omp.sh/install", b"#!/bin/sh\nexit 1", "OMP"),
            ("https://build.stencil.so/web/omp/9.1.0/omp-build-manifest.txt.sig", b"", "signature"),
            ("https://build.stencil.so/web/omp/9.1.0/omp-build-manifest.txt", b"product other\n", "manifest"),
            ("https://build.stencil.so/web/omp/9.1.0/omp-build-manifest.txt",
             b"product omp\nversion 9.1.0\nchannel stable\n", "checksum"),
            ("https://api.github.com/repos/astral-sh/uv/releases/latest", b'{"assets":[]}', "uv-installer.sh"),
            ("https://api.github.com/repos/astral-sh/uv/releases/latest",
             b'{"assets":[{"name":"uv-installer.sh","digest":"sha256:bad"}]}', "SHA-256"),
        ):
            sources = self.bootstrap_sources()
            sources[url] = body
            with self.subTest(url=url), mock.patch.object(check_upstream, "fetch_bytes", side_effect=lambda url, **_: sources[url]):
                code, out, _ = self.run_cli("--check-bootstraps", "--json", "--manifest", str(self.manifest_path))
                self.assertEqual(code, 1)
                self.assertIn(expected, " ".join(json.loads(out)["bootstraps"]["errors"]))

    def test_bootstrap_outage_does_not_hide_other_source_failure(self) -> None:
        with mock.patch.object(check_upstream, "fetch_bytes", side_effect=check_upstream.runtime.DotAiError("offline")):
            code, out, _ = self.run_cli("--check-bootstraps")
        self.assertEqual(code, 1)
        self.assertIn("OMP: offline", out)
        self.assertIn("uv: offline", out)

    def test_mcp_scope_changes_and_unavailable_sources_are_distinct(self) -> None:
        for url, before, after, status in (
            (check_upstream.OMP_DISCOVERY_URL, b'"user"', b'"project"', "DRIFT"),
            (check_upstream.OMP_DISCOVERY_URL, b'data.mcpServers', b'data.servers', "DRIFT"),
            (check_upstream.OMP_DISCOVERY_URL, b'parseMcpPlatforms(serverConfig.platforms)', b'undefined', "DRIFT"),
            (check_upstream.OMP_DISCOVERY_URL, b'enabled, platforms,', b'enabled,', "DRIFT"),
            (OMP_SRC + "discovery/helpers.ts", b'win32: true', b'windows: true', "DRIFT"),
            (OMP_SRC + "discovery/helpers.ts", b'value.every', b'value.some', "DRIFT"),
            (OMP_SRC + "discovery/helpers.ts", b'return undefined', b'return []', "DRIFT"),
            (OMP_SRC + "mcp/config.ts", b'"user"', b'"project"', "DRIFT"),
            (OMP_SRC + "mcp/config.ts", b'readMCPConfigFile(userPath)', b'readMCPConfigFile(other)', "DRIFT"),
            (OMP_SRC + "mcp/config.ts", b'? userConfig.disabledServers', b'? []', "DRIFT"),
            (OMP_SRC + "mcp/config.ts", b'? userConfig.enabledServers', b'? []', "DRIFT"),
            (OMP_SRC + "mcp/config.ts", b'&& (config.enabled !== false || lists.enabledServers.has(name))',
             b'&& config.enabled !== false || lists.enabledServers.has(name)', "DRIFT"),
            (OMP_SRC + "mcp/config.ts", b'if (server.name === options?.activate)',
             b'return false; if (server.name === options?.activate)', "DRIFT"),
            (OMP_SRC + "mcp/config.ts", b'if (!isMcpServerEnabled',
             b'if (server.enabled) return false; if (!isMcpServerEnabled', "DRIFT"),
            (OMP_SRC + "mcp/config.ts", b'if (owner)', b'return false; if (owner)', "DRIFT"),
            (OMP_SRC + "mcp/config.ts", b'overrideLists)) return true', b'overrideLists)) return false', "DRIFT"),
            (OMP_SRC + "mcp/config.ts", b'!forced &&', b'', "DRIFT"),
            (OMP_SRC + "mcp/config.ts", b'!server.platforms.includes', b'server.platforms.includes', "DRIFT"),
            (OMP_SRC + "mcp/config.ts", b'return true; }', b'return false; }', "DRIFT"),
            (OMP_SRC + "mcp/config.ts", b'suppress: suppressServer', b'filter: suppressServer', "DRIFT"),
            (OMP_SRC + "mcp/config.ts", b'', b'', "FAIL"),
            (OMP_SRC + "discovery/helpers.ts", b'', b'', "FAIL"),
            (check_upstream.OMP_MCP_DOC_URL, b'never', b'also', "DRIFT"),
            (check_upstream.OMP_CONNECTION_URL, b'left.url === right.url', b'left.url.trim() === right.url', "DRIFT"),
            (check_upstream.OMP_CONNECTION_URL, b'left.headers', b'left.timeout', "DRIFT"),
            (check_upstream.OMP_CONNECTION_URL, b'"number"', b'"string"', "DRIFT"),
            (check_upstream.OMP_CONNECTION_URL, b'', b'', "FAIL"),
            (check_upstream.OMP_DISCOVERY_URL, b'', b'', "FAIL"),
        ):
            sources = self.bootstrap_sources()
            sources[url] = sources[url].replace(before, after) if before else b""
            with self.subTest(url=url, before=before), mock.patch.object(
                check_upstream, "fetch_bytes", side_effect=lambda url, **_: sources[url],
            ):
                code, out, _ = self.run_cli("--check-mcp", "--json")
                self.assertEqual(json.loads(out)["mcp"]["status"], status)
                self.assertEqual(code, int(status == "FAIL"))
                self.assertEqual(self.run_cli("--check-mcp", "--fail-on-outdated")[0], 1)

    def test_reviewer_drift_identifies_changed_contract_and_respects_exit_policy(self) -> None:
        ordinary = "prompts/agents/reviewer.md"
        security = "prompts/agents/security-reviewer.md"
        dispatch = "task/structured-subagent.ts"
        spawn = "task/spawn-policy.ts"
        executor = "task/executor.ts"
        resolver = "config/model-resolver.ts"
        for path, before, after, signal in (
            ("task/agents.ts", b"template: security", b"template: ordinary", "security-reviewer registration"),
            ("task/agents.ts", b"template: ordinary", b"template: ordinaryOther", "reviewer registration"),
            (ordinary, b"name: reviewer", b"name: critic", "reviewer name"),
            (ordinary, b"description: Code review specialist", b"", "reviewer description"),
            (security, b"Read-only security specialist", b"''", "security-reviewer description"),
            (security, b"Read-only security specialist", b"  # empty", "security-reviewer description"),
            (security, b"Read-only security specialist", b"[bad]", "security-reviewer description"),
            (security, b"Read-only security specialist", b"false", "security-reviewer description"),
            (security, b"Read-only security specialist", b'"unclosed', "security-reviewer description"),
            (security, b"output:", b"'mcp': none\noutput:", "security-reviewer MCP"),
            (security, b"output:", b'"model": fast\noutput:', "security-reviewer model"),
            (security, b"output:", b"'name': other\noutput:", "duplicate"),
            (security, b"output:", b"unexpected syntax\noutput:", "frontmatter"),
            (ordinary, b"Introduced in patch", b"All existing issues", "reviewer scope"),
            (ordinary, b"Bash read-only", b"Bash unrestricted", "reviewer scope"),
            (ordinary, b"@slow", b"@fast", "reviewer model"),
            (ordinary, b"spawns: scout", b"spawns: *", "reviewer delegation"),
            (ordinary, b"line_start:", b"line:", "reviewer output"),
            (security, b"tools: read", b"tools: bash, read", "security-reviewer tools"),
            (security, b"output:", b"mcp: none\noutput:", "security-reviewer MCP"),
            (security, b"output:", b"spawns: scout\noutput:", "security-reviewer delegation"),
            (security, b"output:", b"model: '@slow'\noutput:", "security-reviewer model"),
            (security, b"Do not edit", b"May edit", "security-reviewer scope"),
            (security, b"coverage_summary:", b"verdict:", "security-reviewer output"),
            (security, b"evidence:", b"notes:", "security-reviewer output"),
            (security, b"rule_id:", b"id:", "security-reviewer output"),
            (security, b"category:", b"kind:", "security-reviewer output"),
            (security, b"label:", b"caption:", "security-reviewer output"),
            (security, b"cwe:\n            elements:", b"cwe:\n            values:", "security-reviewer output"),
            (security, b"reason:", b"status:", "security-reviewer output"),
            (security, b"start_line:\n                  type: number", b"start_line:\n                  type: string", "security-reviewer output"),
            ("task/discovery.ts", b"return false", b"return true", "shadowing"),
            (spawn, b"!policy.allowedAgents.includes", b"policy.allowedAgents.includes", "spawn"),
            (spawn, b"return 'too deep'", b"return undefined", "spawn"),
            (spawn, b"return 'denied'", b"return ''", "spawn"),
            (spawn, b"return `recursive ${agent}`", b"return undefined", "spawn"),
            (executor, b"childDepth >= maxRecursionDepth", b"childDepth > maxRecursionDepth", "child tools"),
            (executor, b"agent.spawns !== undefined", b"true", "child tools"),
            (executor, b"!== 'task'", b"!== 'wait'", "child tools"),
            (executor, b"?.includes('exec')", b"?.includes('read')", "child tools"),
            (executor, b"toolNames, 'wait'", b"toolNames, 'wait', 'bash'", "child tools"),
            (executor, b"const spawnsEnv", b"toolNames.push('write'); const spawnsEnv", "child tools"),
            (executor, b"const spawnsEnv", b"toolNames = [...toolNames, 'bash']; const spawnsEnv", "child tools"),
            (executor, b"spawns === undefined ? ''", b"spawns === undefined ? '*'", "child tools"),
            (executor, b"spawns: spawnsEnv", b"spawns: '*'", "child tools"),
            (executor, b": agent.mcp", b": undefined", "MCP scope"),
            (executor, b"options.mcpServers, declaredMcp", b"undefined, declaredMcp", "MCP scope"),
            ("mcp/server-scope.ts", b"return inherited", b"return undefined", "MCP scope"),
            ("mcp/server-scope.ts", b"allowed.has(name)", b"true", "MCP scope"),
            (dispatch, b"if (denial)", b"if (false)", "spawn"),
            (dispatch, b"if (!agent)", b"if (false)", "missing"),
            (dispatch, b"if (!agent) throw new Error()", b"if (!agent) return fallback", "missing"),
            (dispatch, b"if (disabledAgents.includes", b"if (!disabledAgents.includes", "disabled"),
            (dispatch, b"schema: agent.output", b"schema: undefined", "schema precedence"),
            (dispatch, b"agentModelOverrides[agentName]", b"undefined", "model precedence"),
            (dispatch, b"getActiveModelString?.()", b"getModelString?.()", "model precedence"),
            (resolver, b"source: settingsOverride", b"source: agentModel", "model precedence"),
            (resolver, b"resolveConfiguredModelPatterns(settingsOverride,", b"resolveConfiguredModelPatterns(agentModel,", "model precedence"),
            (resolver, b"patterns: overridePatterns", b"patterns: requestPatterns", "model precedence"),
            (resolver, b"patterns: configuredAgentPatterns", b"patterns: overridePatterns", "model precedence"),
            (resolver, b"overridePatterns.length > 0", b"overridePatterns.length < 0", "model precedence"),
            (resolver, b"activeModelPattern?.trim() ||", b"", "model precedence"),
            (resolver, b"resolveConfiguredModelPatterns(fallback,", b"resolveConfiguredModelPatterns(requestModel,", "model precedence"),
        ):
            sources = reviewer_sources()
            url = OMP_SRC + path
            sources[url] = sources[url].replace(before, after)
            with self.subTest(path=path, before=before), mock.patch.object(
                check_upstream, "fetch_bytes", side_effect=lambda url, **_: sources[url],
            ):
                code, out, _ = self.run_cli("--check-reviewers", "--json")
                self.assertEqual(code, 0, out)
                report = json.loads(out)
                self.assertEqual(report["status"], "DRIFT")
                self.assertIn(signal, report["reviewers"]["message"])
                code, out, _ = self.run_cli("--check-reviewers", "--fail-on-outdated")
                self.assertEqual(code, 1)
                self.assertIn(signal, out)

    def test_agent_defaults_must_not_outrank_operator_override(self) -> None:
        sources = reviewer_sources()
        url = OMP_SRC + "config/model-resolver.ts"
        source = sources[url]
        override = source.index(b"const overridePatterns")
        agent = source.index(b"const configuredAgentPatterns")
        fallback = source.index(b"const fallback")
        sources[url] = source[:override] + source[agent:fallback] + source[override:agent] + source[fallback:]
        with mock.patch.object(check_upstream, "fetch_bytes", side_effect=lambda url, **_: sources[url]):
            code, out, _ = self.run_cli("--check-reviewers", "--fail-on-outdated")
        self.assertEqual(code, 1)
        self.assertIn("model precedence", out)

    def test_reviewers_accept_quoted_keys_metadata_comments_and_reformatted_guards(self) -> None:
        sources = reviewer_sources()
        url = OMP_SRC + "prompts/agents/security-reviewer.md"
        sources[url] = (
            sources[url].replace(b"name:", b"'name' :").replace(b"description:", b'"description":')
            .replace(b"coverage_summary:", b"coverage_summary:  # required\n      metadata:\n        description: Coverage")
            .replace(b"label:", b'"label":')
        )
        url = OMP_SRC + "task/spawn-policy.ts"
        sources[url] = sources[url].replace(b"return 'denied';", b'{ /* policy */ return "not permitted"; }')
        url = OMP_SRC + "task/structured-subagent.ts"
        sources[url] = sources[url].replace(
            b"agentModel: effectiveAgent.model, settings: request.session.settings,",
            b"settings: request.session.settings, agentModel: effectiveAgent.model,",
        )
        with mock.patch.object(check_upstream, "fetch_bytes", side_effect=lambda url, **_: sources[url]):
            code, out, _ = self.run_cli("--check-reviewers", "--json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["reviewers"]["status"], "OK", out)

    def test_unavailable_reviewer_sources_fail_without_claiming_contract_drift(self) -> None:
        for response in (b"", b"\xff", b"<html>not found</html>", check_upstream.runtime.DotAiError("offline")):
            with self.subTest(response=response), mock.patch.object(check_upstream, "fetch_bytes", side_effect=[response]):
                code, out, _ = self.run_cli("--check-reviewers", "--json")
                self.assertEqual(code, 1)
                self.assertEqual(json.loads(out)["reviewers"]["status"], "FAIL")

    def test_skills_formatting_and_unrelated_options_do_not_trigger_drift(self) -> None:
        sources = self.bootstrap_sources()
        for path, before, after in (
            ("cli.ts", b"noTelemetry: addOpts.noTelemetry, auditOverride: addOpts.audit,",
             b'auditOverride:addOpts.audit, extra: true, "noTelemetry" : addOpts.noTelemetry'),
            ("commands/add/add.ts", b"type: 'boolean'", b"short: 't', type : 'boolean',"),
            ("commands/add/add.ts", b"const options: AddOptions =", b"const parsed ="),
            ("commands/add/add.ts", b"isPrivate === false ?", b"isPrivate===false\n?"),
            ("config/cli.ts", b"enabled: auditFields.enabled ?? true, exclude: auditFields.exclude",
             b"exclude:auditFields.exclude, other: 1, enabled:auditFields.enabled??true,"),
            ("config/cli.ts", b"setAuditPolicy({ enabled: true });", b"setAuditPolicy ( { extra:1, enabled:true, } );"),
            ("utils/telemetry.ts", b"if (!isEnabled()) return;", b"if(!isEnabled( )) /* disabled */ return ;"),
            ("security/audit.ts", b"source, skills: uniqueSlugs.join(',')",
             b"skills : uniqueSlugs.join( ',' ), source,"),
        ):
            url = SKILLS_SRC + path
            self.assertIn(before, sources[url])
            sources[url] = sources[url].replace(before, after)
        for url in sources:
            if url.startswith(SKILLS_SRC):
                sources[url] = sources[url].replace(b"'", b'"')
        with mock.patch.object(check_upstream, "fetch_bytes", side_effect=lambda url, **_: sources[url]):
            code, out, _ = self.run_cli("--check-skills", "--json", "--fail-on-outdated")
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["skills"]["status"], "OK")

    def test_skills_source_drift_identifies_policy_and_respects_exit_policy(self) -> None:
        for path, before, after, issue in (
            ("commands/add/add.ts", b"'no-telemetry':", b"'private':", "telemetry"),
            ("cli.ts", b"noTelemetry: addOpts.noTelemetry", b"noTelemetry: false", "telemetry"),
            ("cli.ts", b"auditOverride: addOpts.audit", b"auditOverride: addOpts.audit ?? true", "assessment"),
            ("cli.ts", b"auditOverride: addOpts.audit,", b"}, {auditOverride: addOpts.audit,", "assessment"),
            ("config/cli.ts", b"auditOverride: options.auditOverride", b"auditOverride: true", "assessment"),
            ("config/cli.ts", b"auditOverride: options.auditOverride,",
             b"}, {auditOverride: options.auditOverride,", "assessment"),
            ("config/cli.ts", b"overrides.auditOverride === true", b"overrides.auditOverride !== false", "assessment"),
            ("config/cli.ts", b"setTelemetryEnabled(false)", b"setTelemetryEnabled(true)", "telemetry"),
            ("utils/telemetry.ts", b"if (!isEnabled()) return;", b"", "telemetry"),
            ("utils/telemetry.ts", b"if (!isEnabled()) return;", b"send(); if (!isEnabled()) return;", "telemetry"),
            ("config/cli.ts", b"{ enabled: true }", b"{ enabled: false }", "assessment"),
            ("config/cli.ts", b"{ enabled: true }", b"{ forceEnabled: true, enabled: true }", "assessment"),
            ("config/cli.ts", b"auditFields.exclude !== undefined", b"false", "assessment"),
            ("config/cli.ts", b"enabled: auditFields.enabled ?? true", b"enabled: true", "assessment"),
            ("security/audit.ts", b"DO_NOT_TRACK", b"OTHER", "assessment"),
            ("security/audit.ts", b"DISABLE_TELEMETRY", b"OTHER", "assessment"),
            ("security/audit.ts", b"!isAuditExcluded", b"isAuditExcluded", "assessment"),
            ("security/audit.ts", b"&& !isEnvOptOut", b"|| !isEnvOptOut", "assessment"),
            ("security/audit.ts", b"uniqueSlugs.join", b"skillSlugs.join", "assessment"),
            ("commands/add/add.ts", b"info.private : null", b"info.private : false", "assessment"),
            ("commands/add/add.ts", b"isPrivate === false", b"!isPrivate", "assessment"),
            ("commands/add/add.ts", b"= canFetchAudit", b"= !canFetchAudit", "assessment"),
            ("commands/add/add.ts", b"isAuditEnabled()", b"isTelemetryEnabled()", "assessment"),
        ):
            sources = self.bootstrap_sources()
            url = SKILLS_SRC + path
            sources[url] = sources[url].replace(before, after)
            with self.subTest(path=path, before=before), mock.patch.object(
                check_upstream, "fetch_bytes", side_effect=lambda url, **_: sources[url],
            ):
                code, out, _ = self.run_cli("--check-skills", "--json")
                self.assertEqual(code, 0)
                report = json.loads(out)["skills"]
                self.assertEqual(report["status"], "DRIFT")
                self.assertIn(issue, report["message"])
                self.assertIn(SKILLS_REVISION, report["message"])
                self.assertEqual(self.run_cli("--check-skills", "--fail-on-outdated")[0], 1)

    def test_skills_source_outage_preserves_node_diagnostic_without_claiming_policy_drift(self) -> None:
        for source in (b"", b"<html>not found</html>", b"\xff", check_upstream.runtime.DotAiError("offline")):
            metadata = json.dumps({"gitHead": SKILLS_REVISION, "engines": {"node": ">=24.0.0"}}).encode()
            with self.subTest(source=source), mock.patch.object(
                check_upstream, "fetch_bytes", side_effect=[metadata, source],
            ):
                code, out, _ = self.run_cli("--check-skills", "--json")
                self.assertEqual(code, 1)
                report = json.loads(out)["skills"]
                self.assertEqual(report["status"], "FAIL")
                self.assertEqual(report["node"], ">=24.0.0")
                self.assertIn("review Node", report["message"])

    def test_skills_saved_metadata_never_downloads_source_even_with_git_head(self) -> None:
        fixture = self.root / "skills.json"
        fixture.write_bytes(self.bootstrap_sources()["https://registry.npmjs.org/skills/latest"])
        with mock.patch.object(check_upstream, "fetch_bytes", side_effect=AssertionError("unexpected network")):
            code, out, _ = self.run_cli("--check-skills", "--skills-file", str(fixture), "--json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["skills"]["status"], "OK")

    def test_skills_engine_change_respects_drift_exit_policy(self) -> None:
        fixture = self.write_json(self.root / "skills.json", {"engines": {"node": ">=24.0.0"}})
        args = ("--check-skills", "--skills-file", str(fixture))
        code, out, _ = self.run_cli(*args)
        self.assertEqual(code, 0)
        self.assertIn("[DRIFT]", out)
        self.assertIn(">=24.0.0", out)
        code, out, _ = self.run_cli(*args, "--fail-on-outdated", "--json")
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["status"], "DRIFT")

    def test_skills_unavailable_or_invalid_is_not_confirmed_drift(self) -> None:
        for response in (
            check_upstream.runtime.DotAiError("offline"), b'{"engines":{}}', b"not JSON",
            b'{"engines":{"node":">=22"}}', b'{"engines":{"node":">=22"},"gitHead":"../main"}',
        ):
            with self.subTest(response=response), mock.patch.object(check_upstream, "fetch_bytes", side_effect=[response]):
                code, out, _ = self.run_cli("--check-skills", "--json")
                self.assertEqual(code, 1)
                self.assertEqual(json.loads(out)["skills"]["status"], "FAIL")

    def test_interrupted_catalog_download_does_not_skip_offline_skills_check(self) -> None:
        self.write_json(self.routing_path, make_routing_recommendations())
        metadata = self.write_json(self.root / "skills.json", {"engines": {"node": ">=1.0.0"}})
        with mock.patch.object(check_upstream.urlrequest, "urlopen") as request:
            request.return_value.__enter__.return_value.read.side_effect = IncompleteRead(b"partial")
            code, out, _ = self.run_cli(
                "--check-routing", "--routing", str(self.routing_path), "--check-skills", "--skills-file", str(metadata), "--json",
            )
        report = json.loads(out)
        self.assertEqual(code, 1)
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["routing"]["status"], "FAIL")
        self.assertEqual(report["skills"]["status"], "DRIFT")

    def test_catalog_and_release_outages_preserve_other_checks_and_summary(self) -> None:
        self.write_json(self.routing_path, make_routing_recommendations())
        self.write_json(self.manifest_path, make_manifest())
        sources = self.bootstrap_sources()
        summary = self.root / "summary.md"

        def fetch(url, **_):
            if url not in sources:
                raise check_upstream.runtime.DotAiError(f"offline: {url}")
            return sources[url]

        args = ("--routing", str(self.routing_path), "--manifest", str(self.manifest_path))
        with mock.patch.object(check_upstream, "fetch_bytes", side_effect=fetch):
            with mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(summary)}):
                code, out, err = self.run_cli(*args, "--json")
            self.assertEqual((code, err), (1, ""))
            report = json.loads(out)
            self.assertEqual(report["status"], "FAIL")
            for key in ("routing", "rtk"):
                self.assertEqual(report[key]["status"], "FAIL")
                self.assertIn("offline", report[key]["error"])
            for key in ("bootstraps", "skills", "mcp", "reviewers"):
                self.assertEqual(report[key]["status"], "OK")
            text = summary.read_text(encoding="utf-8")
            self.assertIn("OMP Routing Catalog (`FAIL`)", text)
            self.assertIn("Linux RTK Release (`FAIL`)", text)
            self.assertIn("offline", text)
            self.assertIn("OMP Reviewers (`OK`)", text)

            sources[OMP_SRC + "task/agents.ts"] = b"const EMBEDDED_AGENT_DEFS = [];"
            code, out, err = self.run_cli(*args, "--check-rtk", "--check-reviewers")
            self.assertEqual(code, 1)
            self.assertIn("offline", err)
            self.assertIn("[DRIFT]", out)
            self.assertIn("reviewer registration", out)
            self.assertNotIn("OMP Routing Catalog", out + err)

    def test_combined_json_output_and_github_headers_honor_tokens(self) -> None:
        sources = self.bootstrap_sources()
        patch = mock.patch.object(check_upstream, "fetch_bytes", side_effect=lambda url, **_: sources[url])
        patch.start()
        self.addCleanup(patch.stop)
        self.write_json(self.manifest_path, make_manifest())
        self.write_json(self.routing_path, make_routing_recommendations())
        self.write_json(self.omp_catalog_path, make_compact_omp_catalog(self.full_provider_models()))
        pinned = make_release_payload("v0.50.0", PINNED_X86_DIGEST, PINNED_ARM_DIGEST)
        latest = make_release_payload("v1.2.0", NEWER_X86_DIGEST, NEWER_ARM_DIGEST)
        self.write_json(self.rtk_pinned_path, pinned)
        self.write_json(self.rtk_latest_path, latest)

        code, out, err = self.run_cli(
            "--json",
            "--manifest",
            str(self.manifest_path),
            "--routing",
            str(self.routing_path),
            "--omp-models-file",
            str(self.omp_catalog_path),
            "--rtk-pinned-release-file",
            str(self.rtk_pinned_path),
            "--rtk-latest-release-file",
            str(self.rtk_latest_path),
        )

        self.assertEqual(code, 0, msg=out + err)
        self.assertEqual(err, "")
        payload = json.loads(out)
        self.assertEqual(payload["status"], "DRIFT")
        self.assertEqual(payload["routing"]["status"], "OK")
        self.assertEqual(payload["bootstraps"]["status"], "OK")
        self.assertEqual(payload["skills"]["status"], "OK")
        self.assertEqual(payload["mcp"]["status"], "OK")
        self.assertEqual(payload["reviewers"]["status"], "OK")
        self.assertEqual(payload["rtk"]["status"], "DRIFT")
        self.assertEqual(payload["rtk"]["pinnedTag"], "v0.50.0")
        self.assertEqual(payload["rtk"]["latestTag"], "v1.2.0")
        self.assertEqual(
            payload["rtk"]["latestDigests"],
            {X86_TARGET: NEWER_X86_DIGEST, ARM_TARGET: NEWER_ARM_DIGEST},
        )

        synthetic_token = "tok_" + "x" * 24
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": synthetic_token}, clear=True):
            headers = check_upstream.github_request_headers("https://api.github.com/repos/rtk-ai/rtk/releases/latest")
            self.assertEqual(headers.get("Authorization"), f"Bearer {synthetic_token}")
            other_headers = check_upstream.github_request_headers("https://example.invalid/models.json")
            self.assertNotIn("Authorization", other_headers)

    def test_step_summary_written_and_invalid_inputs_report_clean_failure(self) -> None:
        summary_file = self.root / "step-summary.md"
        self.write_json(self.manifest_path, make_manifest())
        self.write_json(self.routing_path, make_routing_recommendations())
        self.write_json(self.omp_catalog_path, make_compact_omp_catalog(self.full_provider_models()))
        pinned = make_release_payload("v0.50.0", PINNED_X86_DIGEST, PINNED_ARM_DIGEST)
        latest = make_release_payload("v1.2.0", NEWER_X86_DIGEST, NEWER_ARM_DIGEST)
        self.write_json(self.rtk_pinned_path, pinned)
        self.write_json(self.rtk_latest_path, latest)

        sources = self.bootstrap_sources()
        with (
            mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(summary_file)}),
            mock.patch.object(check_upstream, "fetch_bytes", side_effect=lambda url, **_: sources[url]),
        ):
            code, _, _ = self.run_cli(
                "--manifest",
                str(self.manifest_path),
                "--routing",
                str(self.routing_path),
                "--omp-models-file",
                str(self.omp_catalog_path),
                "--rtk-pinned-release-file",
                str(self.rtk_pinned_path),
                "--rtk-latest-release-file",
                str(self.rtk_latest_path),
            )
        self.assertEqual(code, 0)
        summary_text = summary_file.read_text(encoding="utf-8")
        self.assertIn("Upstream Drift Check: `DRIFT`", summary_text)
        self.assertIn(NEWER_X86_DIGEST, summary_text)
        self.assertIn("Linux Bootstrap Sources (`OK`)", summary_text)
        self.assertIn("OMP Reviewers (`OK`)", summary_text)
        self.assertIn("skills@latest", summary_text)
        self.assertIn(SKILLS_REVISION, summary_text)
        self.assertIn("telemetry", summary_text)
        self.assertIn("assessment", summary_text)
        self.assertIn(f">={check_upstream.skills.SKILLS_NODE_MINIMUM}", summary_text)

        bad_code, bad_out, bad_err = self.run_cli(
            "--check-routing",
            "--routing",
            str(self.root / "missing-routing.json"),
            "--json",
        )
        self.assertEqual(bad_code, 1)
        self.assertEqual(bad_err, "")
        self.assertEqual(json.loads(bad_out)["status"], "FAIL")


if __name__ == "__main__":
    unittest.main()
