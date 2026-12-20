from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from dotai_app import cli, integrations, lsp, lsp_catalog, manifest, omp, runtime


class LspLifecycleTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        # Expand Windows short names (RUNNER~1) so the command hint is copyable.
        self.path = Path(temporary.name).resolve() / "stack.json"
        self.stack = {
            "version": 1, "packages": [], "skills": [], "plugins": [], "marketplaces": [],
            "mcp": {"target": "~/.omp/agent/mcp.json", "servers": {}},
            "lsp": {"python": "ty", "typescript": "typescript-native", "javascript": "typescript-native"},
        }

    def run_cli(self, *args: str) -> tuple[int, str]:
        self.path.write_text(json.dumps(self.stack), encoding="utf-8")
        output = io.StringIO()
        home = str(self.path.parent)
        with (
            mock.patch.dict(os.environ, HOME=home, DOTAI_HOME=home, DOTAI_STATE_DIR=home,
                            XDG_STATE_HOME=home, DOTAI_NO_UPDATE_CHECK="1", DOTAI_PLATFORM="ubuntu"),
            contextlib.redirect_stdout(output), contextlib.redirect_stderr(output),
        ):
            code = cli.main(["--manifest", str(self.path), *args])
        return code, output.getvalue()

    def test_java_feature_version_accepts_security_patch_components(self):
        runner = runtime.Runner('ubuntu')
        package = {'requires': ['java'], 'minimumJava': 25}
        for output, healthy in [('openjdk 27.0.1.1 2026-11-17', True), ('java 25 2025-09-16', True),
                                ('openjdk 24.0.2', False), ('unknown', False)]:
            with self.subTest(output=output), mock.patch.object(runner, 'tool_path', return_value='java'), \
                    mock.patch.object(runner, 'output', return_value=output):
                self.assertEqual(not lsp._prerequisites(package, runner), healthy)

    def test_legacy_manifest_opts_out_but_invalid_selections_fail_validation(self) -> None:
        del self.stack["lsp"]
        self.assertNotIn("lsp", manifest.validate_manifest(self.stack))
        for selections in (None, [], {"python": "csharp-ls"}, {"unknown": "ty"}):
            with self.subTest(selections=selections), self.assertRaises(runtime.DotAiError):
                manifest.validate_manifest({**self.stack, "lsp": selections})

    def test_package_cannot_have_two_owners_even_with_different_capitalization(self) -> None:
        catalog = lsp_catalog.catalog()
        recipe = catalog["packages"][catalog["servers"]["ty"]["package"]]
        self.stack["packages"] = [{"name": recipe["name"].swapcase(), "check": "probe", "install": []}]
        with self.assertRaisesRegex(runtime.DotAiError, "both 'packages' and 'lsp'"):
            manifest.validate_manifest(self.stack)

    def test_language_narrows_shared_server_but_server_target_includes_both_languages(self) -> None:
        scoped, sections = integrations.scope_manifest(self.stack, "apply", targets=["typescript"])
        self.assertEqual(sections, {"lsp"})
        self.assertEqual(scoped["lsp"], {"typescript": "typescript-native"})
        scoped, _ = integrations.scope_manifest(self.stack, "update", targets=["typescript-native"])
        self.assertEqual(scoped["lsp"], {"typescript": "typescript-native", "javascript": "typescript-native"})

    def test_ambiguous_language_requires_section_and_status_excludes_unselected_failures(self) -> None:
        self.stack["mcp"]["servers"]["python"] = {"command": "python"}
        with mock.patch.object(lsp, "health", side_effect=lambda selections, runner: int("python" in selections)):
            code, output = self.run_cli("status", "--target", "python")
            self.assertEqual(code, 2, output)
            self.assertIn("Ambiguous target", output)
            for target, expected in (("python", 1), ("typescript-native", 0), ("pyright", 2)):
                code, output = self.run_cli("status", "--only", "lsp", "--target", target)
                self.assertEqual(code, expected, output)

    def test_managed_sections_prevent_implicit_and_explicit_lsp_work(self) -> None:
        self.stack["managedSections"] = ["packages"]
        with mock.patch.object(lsp, "reconcile", side_effect=AssertionError("outside managedSections")):
            for args in (("plan",), ("apply", "--only", "lsp"), ("update", "--target", "ty")):
                code, output = self.run_cli(*args)
                self.assertEqual(code, 0 if args == ("plan",) else 2, output)

    def test_doctor_reports_unreadable_lsp_settings_only_when_managed(self) -> None:
        with (
            mock.patch.object(omp, "hide_secrets_status", return_value=None),
            mock.patch.object(runtime.Runner, "succeeds", return_value=True),
            mock.patch.object(lsp, "health", side_effect=OSError("cannot read language server settings")),
        ):
            for section, expected in (("lsp", 1), ("packages", 0)):
                self.stack["managedSections"] = [section]
                code, output = self.run_cli("doctor")
                self.assertEqual(code, expected, output)
                self.assertEqual("cannot read language server settings" in output, section == "lsp")
                self.assertIn("Package manager:", output)

    def test_failed_language_server_blocks_selected_plan_apply_and_update(self) -> None:
        self.stack["managedSections"] = ["lsp"]
        with mock.patch.object(lsp, "reconcile", side_effect=runtime.DotAiError("invalid LSP configuration")):
            for command in ("plan", "apply", "update"):
                code, output = self.run_cli(command, "--only", "lsp", "--target", "ty")
                self.assertEqual(code, 1, output)
                self.assertIn("invalid LSP configuration", output)
                if command == "plan":
                    self.assertIn("blocked by 1 issue", output)
                if command == "update":
                    self.assertIn("--only lsp --target python", output)
