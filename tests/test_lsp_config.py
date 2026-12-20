import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dotai_app import lsp_catalog, lsp_config, runtime


class LspConfigTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.target = self.home / "custom" / "lsp.json"
        env = patch.dict(os.environ, DOTAI_HOME=str(self.home), PI_CODING_AGENT_DIR=str(self.target.parent),
                         PI_CONFIG_DIR=".omp", PI_PROFILE="", OMP_PROFILE="")
        env.start()
        self.addCleanup(env.stop)
        catalog = patch.object(lsp_catalog, "catalog", return_value={"servers": {
            "native": {}, "alternate": {"config": {"command": "alt", "args": ["--stdio"]}},
        }})
        catalog.start()
        self.addCleanup(catalog.stop)
        self.runner = runtime.Runner("linux")
        self.messages = []
        self.runner.say = self.messages.append
        self.selection = {"one": "alternate", "two": "alternate"}

    def test_only_explicit_requirements_write_and_preview_never_creates_directory(self):
        self.assertFalse(lsp_config.reconcile({"one": "native"}, self.runner))
        self.assertEqual(lsp_config.health(self.selection, self.runner), 1)
        self.runner.dry_run = True
        self.assertTrue(lsp_config.reconcile(self.selection, self.runner))
        self.assertEqual(self.runner.planned_steps, 1)
        self.assertFalse(self.target.parent.exists())
        self.runner.dry_run = False
        self.assertTrue(lsp_config.reconcile(self.selection, self.runner))
        self.assertEqual(json.loads(self.target.read_text()), {
            "servers": {"alternate": {"command": "alt", "args": ["--stdio"]}},
        })
        self.assertFalse(lsp_config.reconcile({}, self.runner))
        self.assertEqual(lsp_config.health(self.selection, self.runner), 0)

    def test_partial_flat_override_keeps_shape_and_private_backup(self):
        self.target.parent.mkdir()
        original = b'{"alternate":{"command":"alt","settings":{"x":1}},"other":{},"idleTimeoutMs":800}'
        self.target.write_bytes(original)
        self.assertTrue(lsp_config.reconcile(self.selection, self.runner))
        expected = json.loads(original)
        expected["alternate"]["args"] = ["--stdio"]
        self.assertEqual(json.loads(self.target.read_text()), expected)
        self.assertFalse(lsp_config.reconcile(self.selection, self.runner))
        backup, = self.target.parent.glob("lsp.json.bak.*")
        self.assertEqual(backup.read_bytes(), original)
        if os.name == "posix":
            self.assertEqual(backup.stat().st_mode & 0o777, 0o600)

    def test_invalid_or_conflicting_profile_never_clobbered_or_echoed(self):
        self.target.parent.mkdir()
        for original in (b'{"servers":[]}', b'{"servers":{},"servers":{}}', b'\xff',
                         b'{"servers":{"alternate":{"command":"private-value"}}}',
                         b'{"alternate":{"disabled":true}}'):
            with self.subTest(original=original):
                self.target.write_bytes(original)
                self.runner.failures.clear()
                self.assertEqual(lsp_config.health(self.selection, self.runner), 1)
                self.assertFalse(self.runner.failures)
                self.assertFalse(lsp_config.reconcile(self.selection, self.runner))
                self.assertTrue(self.runner.failures)
                self.assertEqual(self.target.read_bytes(), original)
                self.assertEqual(list(self.target.parent.iterdir()), [self.target])
                self.assertNotIn("private-value", " ".join(self.messages))

    def test_named_profile_respects_hidden_overrides(self):
        with patch.dict(os.environ, OMP_PROFILE="work", PI_CONFIG_DIR=".custom"):
            profile = self.home / ".custom" / "profiles" / "work" / "agent"
            profile.mkdir(parents=True)
            hidden = profile / ".lsp.json"
            hidden.write_text('{"alternate":{"disabled":true}}')
            self.assertFalse(lsp_config.reconcile(self.selection, self.runner))
            self.assertTrue(self.runner.failures)
            self.assertFalse(self.target.exists())
            self.assertEqual(list(profile.iterdir()), [hidden])

    def test_redirected_agent_directory_does_not_write_to_another_profile(self):
        other = self.home / "other"
        other.mkdir()
        try:
            self.target.parent.symlink_to(other, target_is_directory=True)
        except OSError as exc:
            self.skipTest(str(exc))
        self.assertFalse(lsp_config.reconcile(self.selection, self.runner))
        self.assertTrue(self.runner.failures)
        self.assertEqual(list(other.iterdir()), [])

    def test_failed_replace_leaves_original_and_backup(self):
        self.target.parent.mkdir()
        self.target.write_bytes(b'{}')
        with patch.object(os, "replace", side_effect=PermissionError("denied")):
            self.assertFalse(lsp_config.reconcile(self.selection, self.runner))
        self.assertTrue(self.runner.failures)
        self.assertEqual(self.target.read_bytes(), b'{}')
        backup, = self.target.parent.glob("lsp.json.bak.*")
        self.assertEqual(set(self.target.parent.iterdir()), {self.target, backup})
