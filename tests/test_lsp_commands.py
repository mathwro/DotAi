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

from dotai_app import cli, lsp_catalog, manifest, runtime


class LanguageCommands(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.stack = self.home / "stack.json"
        self.log = self.home / "operations"
        self.stack.write_bytes(manifest.EXAMPLE_MANIFEST.read_bytes())
        env = mock.patch.dict(os.environ, {
            "HOME": temp.name, "DOTAI_HOME": temp.name, "DOTAI_STATE_DIR": str(self.home / "state"),
            "PI_CODING_AGENT_DIR": str(self.home / "agent"), "DOTAI_NO_UPDATE_CHECK": "1",
        })
        env.start()
        self.addCleanup(env.stop)

    def invoke(self, *args, expected=0):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            status = cli.main(["--manifest", str(self.stack), "--color", "never", *args])
        self.assertEqual(status, expected, output.getvalue())
        return output.getvalue()

    def operations(self, fail=False):
        def recipes(selections, runner):
            args = [sys.executable, "-I", "-c"]
            script = "import sys; from pathlib import Path; log = Path(sys.argv[1]); "
            check = args + [script + "sys.exit(not log.exists())", str(self.log)]
            write = args + [script + "log.open('a').write(sys.argv[2]); sys.exit(int(sys.argv[3]))", str(self.log)]
            return [{"name": lsp_catalog.catalog()["servers"][server]["package"], "check": check,
                     "install": {"default": [write + ["install", str(int(fail))]]},
                     "update": {"default": [write + ["update", str(int(fail))]]}}
                    for server in set(selections.values())]
        return mock.patch.object(lsp_catalog, "packages", recipes)

    def test_select_repair_update_and_stop_managing(self):
        with self.operations():
            original = self.stack.read_bytes()
            self.invoke("lsp", "install", "python", "--dry-run")
            self.assertEqual(self.stack.read_bytes(), original)
            self.assertFalse(self.log.exists())
            self.invoke("lsp", "install", "python")
            self.assertEqual(manifest.load_manifest(self.stack)["lsp"], {"python": "ty"})
            self.invoke("lsp", "install", "python")
            self.assertEqual(len(list(self.home.glob("stack.json.bak.*"))), 1)
            self.invoke("apply", "--only", "lsp")
            self.invoke("update", "--only", "lsp")
            self.assertEqual(self.log.read_text(), "installupdate")
            self.invoke("lsp", "remove", "python")
            self.assertEqual(manifest.load_manifest(self.stack)["lsp"], {})
            self.assertEqual(self.log.read_text(), "installupdate")

    def test_failed_install_keeps_selection_without_switching_on_retry(self):
        with self.operations(fail=True):
            self.invoke("lsp", "install", "python", "--server", "pyright", expected=1)
        with self.operations():
            self.invoke("lsp", "install", "python")
        self.assertEqual(manifest.load_manifest(self.stack)["lsp"], {"python": "pyright"})
        self.assertIn("--server ty", self.invoke("recommendations"))

    def test_reject_entire_invalid_selection_before_any_writes(self):
        initial = self.stack.read_bytes()
        for args in [("python", "unknown"), ("python", "--server", "csharp-ls"),
                     ("python", "typescript", "--server", "ty")]:
            self.invoke("lsp", "install", *args, expected=2)
        self.invoke("lsp", "remove", "python", expected=2)
        self.assertEqual(initial, self.stack.read_bytes())
        self.assertFalse(list(self.home.glob("*.bak.*")))

    def test_project_typescript_major_selects_server_without_running_compiler(self):
        path = self.home / "node_modules/typescript/package.json"
        path.parent.mkdir(parents=True)
        with self.operations(), mock.patch.object(Path, "cwd", return_value=self.home):
            for version, server in [("6.0.3", "typescript-language-server"), ("7.1.2", "typescript-native")]:
                path.write_text(json.dumps({"version": version}))
                self.assertIn(server, self.invoke("lsp", "install", "typescript", "--dry-run"))

    def test_scoped_plan_blocks_missing_prerequisite(self):
        stack = json.loads(self.stack.read_text())
        self.stack.write_text(json.dumps({**stack, "lsp": {"go": "gopls"}}))
        with mock.patch.object(runtime.Runner, "tool_path", return_value=None):
            output = self.invoke("plan", "--only", "lsp", expected=1)
        self.assertIn("requires go", output)
        self.assertIn("0 planned steps", output)

    def test_failed_update_retry_targets_selected_language_in_custom_stack(self):
        with self.operations(fail=True):
            output = self.invoke("lsp", "install", "python", expected=1)
            self.assertIn("--manifest", output)
            output = self.invoke("update", "--only", "lsp", expected=1)
            self.assertIn("--only lsp --target python", output)
            self.assertIn("--manifest", output)

    def test_list_does_not_adopt_detected_binary(self):
        before = self.stack.read_bytes()
        with mock.patch.object(runtime.Runner, "tool_path", return_value=str(self.home / "ty")):
            self.assertIn("detected", self.invoke("lsp", "list"))
        self.assertEqual(before, self.stack.read_bytes())
