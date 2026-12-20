from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from dotai_app import mcp, runtime


class McpCoverageTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        self.target = self.home / ".omp" / "agent" / "mcp.json"
        self.target.parent.mkdir(parents=True)
        self.environment = {
            "HOME": str(self.home),
            "DOTAI_HOME": str(self.home),
            "DOTAI_STATE_DIR": str(self.home / "state"),
            "XDG_STATE_HOME": str(self.home / "xdg-state"),
            "GH_HOST": "fixtures.invalid",
        }
        environment = mock.patch.dict(os.environ, self.environment)
        environment.start()
        self.addCleanup(environment.stop)
        repository = mock.patch.object(runtime, "ROOT", self.home / "repository")
        repository.start()
        self.addCleanup(repository.stop)

    def manifest(self, servers: dict) -> dict:
        return {
            "version": 1,
            "packages": [],
            "skills": [],
            "marketplaces": [],
            "plugins": [],
            "ompExtensions": [],
            "mcp": {"target": str(self.target), "servers": servers},
        }

    def sync(self, manifest: dict, dry_run: bool = False) -> tuple[bool, runtime.Runner]:
        runner = runtime.Runner("ubuntu", dry_run=dry_run)
        with contextlib.redirect_stdout(io.StringIO()):
            changed = mcp.sync_mcp(manifest, runner)
        return changed, runner

    def assert_preserved(self, original: bytes) -> None:
        self.assertEqual(self.target.read_bytes(), original)
        self.assertEqual(list(self.target.parent.glob("mcp.json.bak.*")), [])

    def assert_invalid_target(self, payload: bytes) -> None:
        self.target.write_bytes(payload)
        manifest = self.manifest({"managed": {"type": "http", "url": "https://managed.example.test/mcp"}})
        manifest_path = self.home / "explicit-stack.json"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        for dry_run in (True, False):
            with self.subTest(dry_run=dry_run):
                command = [
                    sys.executable, str(ROOT / "dotai.py"), "--color", "never",
                    "--platform", "ubuntu", "--manifest", str(manifest_path), "update",
                ]
                if dry_run:
                    command.append("--dry-run")
                result = subprocess.run(
                    command, cwd=self.home, env=os.environ.copy(), text=True,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False,
                )
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertNotIn("Traceback", result.stdout)
                self.assertIn(str(self.target), result.stdout)
                self.assert_preserved(payload)
                self.assertFalse((self.home / "state").exists())
        healthy, detail = mcp.mcp_status(manifest)
        self.assertFalse(healthy, detail)
        self.assertIn(str(self.target), detail)
        self.assert_preserved(payload)

    def test_nonobject_target_container_is_rejected_without_coercion(self) -> None:
        for container in (None, [], [["personal", {"command": "keep"}]], "", "servers", 3, False):
            with self.subTest(container=container):
                self.assert_invalid_target(json.dumps({"mcpServers": container}).encode("utf-8"))

    def test_malformed_target_root_json_and_utf8_fail_without_mutation(self) -> None:
        for payload in (b"null", b"[]", b'"config"', b"3", b"false", b'{"mcpServers":', b"\xff"):
            with self.subTest(payload=payload):
                self.assert_invalid_target(payload)

    def test_malformed_target_disabled_metadata_is_not_treated_as_enabled(self) -> None:
        for disabled in (None, "managed", {"managed": True}, 3, [None], [{}], [3]):
            with self.subTest(disabled=disabled):
                self.assert_invalid_target(json.dumps({
                    "disabledServers": disabled,
                    "mcpServers": {"managed": {"url": "https://managed.example.test/mcp"}},
                }).encode("utf-8"))

    def test_unreadable_target_fails_actionably_without_mutation(self) -> None:
        original = b'{"mcpServers":{"personal":{"url":"https://personal.example.test/mcp"}}}'
        self.target.write_bytes(original)
        manifest = self.manifest({"managed": {"type": "http", "url": "https://managed.example.test/mcp"}})
        original_read_text = Path.read_text

        def read_text(path: Path, *args, **kwargs):
            if path == self.target:
                raise PermissionError("fixture read denied")
            return original_read_text(path, *args, **kwargs)

        with mock.patch.object(Path, "read_text", new=read_text):
            with self.subTest(operation="status"):
                healthy, detail = mcp.mcp_status(manifest)
                self.assertFalse(healthy, detail)
                self.assertIn(str(self.target), detail)
            for dry_run in (True, False):
                with self.subTest(operation="sync", dry_run=dry_run):
                    with self.assertRaises(runtime.DotAiError) as failure:
                        self.sync(manifest, dry_run)
                    self.assertIn(str(self.target), str(failure.exception))
        self.assert_preserved(original)

    def test_project_and_foreign_credentials_never_satisfy_global_requirements(self) -> None:
        required = {"url": "https://managed.example.test/mcp"}
        manifest = self.manifest({"managed": required})
        alias = {"local": {**required, "headers": {"Authorization": "LOCAL_TOKEN_FROM_ENV"}}}
        for path, section in (
            (runtime.ROOT / ".omp/mcp.json", "mcpServers"),
            (runtime.ROOT / ".mcp.json", "mcpServers"),
            (self.home / ".cursor/mcp.json", "mcpServers"),
            (self.home / ".config/opencode/opencode.json", "mcp"),
        ):
            with self.subTest(path=path):
                path.parent.mkdir(parents=True, exist_ok=True)
                original = json.dumps({section: alias})
                path.write_text(original, encoding="utf-8")
                self.assertFalse(mcp.mcp_status(manifest)[0])
                self.assertTrue(self.sync(manifest, True)[0])
                self.assertFalse(self.target.exists())
                self.assertTrue(self.sync(manifest, False)[0])
                self.assertEqual(json.loads(self.target.read_bytes())["mcpServers"], {"managed": required})
                self.assertEqual(path.read_text(encoding="utf-8"), original)
                self.target.unlink()
                path.unlink()

    def test_primary_name_and_denylist_override_compatibility_alias(self) -> None:
        required = {"url": "https://managed.example.test/mcp"}
        manifest = self.manifest({"managed": required})
        self.target.with_name(".mcp.json").write_text(json.dumps({"mcpServers": {"alias": required}}))
        self.target.write_text(json.dumps({"mcpServers": {"alias": {"url": "https://other.example.test"}}}))
        self.assertFalse(mcp.mcp_status(manifest)[0])
        self.target.write_text('{"disabledServers":["alias"]}')
        self.assertFalse(mcp.mcp_status(manifest)[0])
        self.assertTrue(self.sync(manifest, False)[1].failures)

    def test_platform_and_primary_overrides_control_effective_provider(self) -> None:
        remote = {"url": "https://managed.example.test/mcp"}
        manifest = self.manifest({"docs": {**remote, "enabled": True}})
        sibling = self.target.with_name(".mcp.json")
        for platforms, platform, expected in (
            (["win32"], "windows", True), (["win32"], "ubuntu", False),
            (["darwin"], "macos", True), (["linux"], "arch", True),
            (["linux"], "wsl", True), ([], "ubuntu", False), (["windows"], "ubuntu", True),
        ):
            with self.subTest(platforms=platforms, platform=platform):
                sibling.write_text(json.dumps({
                    "disabledServers": ["alias"], "mcpServers": {"alias": {**remote, "platforms": platforms}},
                }))
                self.assertEqual(mcp.mcp_status(manifest, platform)[0], expected)
        sibling.write_text(json.dumps({"mcpServers": {"alias": {**remote, "enabled": False, "platforms": []}}}))
        for denied in (False, True):
            self.target.write_text(json.dumps({"enabledServers": ["alias"], "disabledServers": ["alias"] if denied else []}))
            self.assertEqual(mcp.mcp_status(manifest)[0], not denied)
            changed, runner = self.sync(manifest)
            self.assertFalse(changed)
            self.assertEqual(bool(runner.failures), denied)

    def test_timeout_repair_preserves_force_enabled_alias_until_override_removed(self) -> None:
        remote = {"url": "https://docs.example.test"}
        stored = {**remote, "enabled": False, "timeout": 10}
        manifest = self.manifest({"docs": {**remote, "enabled": True, "timeout": 30}})
        self.target.write_text(json.dumps({"enabledServers": ["alias"], "mcpServers": {"alias": stored}}))
        self.assertTrue(self.sync(manifest)[0])
        repaired = json.loads(self.target.read_bytes())
        self.assertEqual(repaired["mcpServers"], {"alias": {**stored, "timeout": 30}})
        self.assertTrue(mcp.mcp_status(manifest)[0])
        changed, runner = self.sync(manifest)
        self.assertFalse(changed)
        self.assertFalse(runner.failures)
        del repaired["enabledServers"]
        self.target.write_text(json.dumps(repaired))
        self.assertFalse(mcp.mcp_status(manifest)[0])

    def test_compatibility_target_uses_primary_overrides_independently(self) -> None:
        remote = {"url": "https://docs.example.test"}
        manifest = self.manifest({"docs": remote})
        sibling = self.target.with_name(".mcp.json")
        manifest["mcp"]["target"] = str(sibling)
        for disabled, enabled, healthy in (
            (["docs"], "invalid", False), (["docs", {}], ["docs"], False),
            ("invalid", ["docs"], True),
        ):
            with self.subTest(disabled=disabled, enabled=enabled):
                primary = json.dumps({"disabledServers": disabled, "enabledServers": enabled}).encode()
                self.target.write_bytes(primary)
                original = json.dumps({"mcpServers": {"docs": {**remote, "enabled": not healthy}}}).encode()
                sibling.write_bytes(original)
                self.assertEqual(mcp.mcp_status(manifest)[0], healthy)
                for preview in (True, False):
                    changed, runner = self.sync(manifest, preview)
                    self.assertFalse(changed)
                    self.assertEqual(bool(runner.failures), not healthy)
                self.assert_preserved(primary)
                self.assertEqual(sibling.read_bytes(), original)
                self.assertFalse(list(sibling.parent.glob(".mcp.json.bak.*")))

    def test_unreadable_primary_blocks_compatibility_writes(self) -> None:
        manifest = self.manifest({"docs": {"url": "https://docs.example.test"}})
        sibling = self.target.with_name(".mcp.json")
        manifest["mcp"]["target"] = str(sibling)
        self.target.write_bytes(b'{"disabledServers":')
        self.assertFalse(mcp.mcp_status(manifest)[0])
        for preview in (True, False):
            with self.assertRaises(runtime.DotAiError):
                self.sync(manifest, preview)
            self.assertFalse(sibling.exists())

    def test_primary_denylist_blocks_compatibility_addition(self) -> None:
        manifest = self.manifest({"docs": {"url": "https://docs.example.test"}})
        sibling = self.target.with_name(".mcp.json")
        manifest["mcp"]["target"] = str(sibling)
        for original in (b'{"disabledServers":["docs"]}', b'{"disabledServers":["docs"],"enabledServers":"invalid"}'):
            self.target.write_bytes(original)
            for preview in (True, False):
                changed, runner = self.sync(manifest, preview)
                self.assertFalse(changed)
                self.assertTrue(runner.failures)
                self.assertFalse(sibling.exists())
                self.assert_preserved(original)

    def test_repair_cannot_shadow_healthy_selected_or_unselected_connection(self) -> None:
        timed = {"command": "tool", "cwd": "/b", "timeout": 30}
        quiet = {"command": "tool", "cwd": "/b", "instructions": False}
        original = json.dumps({"mcpServers": {
            "quiet": {"command": "tool", "cwd": "/a"}, "timed": timed,
        }}).encode()
        self.target.write_bytes(original)
        for scoped in (True, False):
            # The full manifest allows any working directory for the timed provider.
            # Only its installed connection reveals the collision after repair.
            manifest = self.manifest({"quiet": quiet} if scoped else {
                "timed": {"command": "tool", "timeout": 30}, "quiet": quiet,
            })
            for preview in (True, False):
                runner = runtime.Runner("ubuntu", dry_run=preview)
                with contextlib.redirect_stdout(io.StringIO()):
                    changed = mcp.sync_mcp(manifest, runner, {"timed": timed} if scoped else None)
                self.assertFalse(changed)
                self.assertTrue(runner.failures)
                self.assert_preserved(original)

    def test_bad_provider_files_do_not_block_healthy_discovery_or_get_rewritten(self) -> None:
        data = {"mcpServers": {"invalid": None, "bad-args": {"command": "python3", "args": None}}}
        data["mcpServers"]["healthy-alias"] = {
            "type": "http", "url": "https://healthy.example.test/mcp",
            "headers": {"Authorization": "HEALTHY_AUTH_FROM_ENV"},
        }
        original = json.dumps(data).encode()
        self.target.write_bytes(original)
        broken = self.target.with_name(".mcp.json")
        bad_payloads = [b'{"mcpServers":', b"[]", b"null", b"\xff"]
        bad_payloads.extend(json.dumps({
            "disabledServers": disabled,
            "mcpServers": {"broken-alias": {"url": "https://broken.example.test/mcp"}},
        }).encode("utf-8") for disabled in (None, "broken-alias", {}, 3, [None], [{}], [3]))
        bad_payloads.extend(json.dumps({"mcpServers": container}).encode("utf-8")
                            for container in (None, [], "servers"))
        manifest = self.manifest({"managed": {"type": "http", "url": "https://healthy.example.test/mcp"}})
        for payload in bad_payloads:
            with self.subTest(payload=payload):
                broken.write_bytes(payload)
                healthy, detail = mcp.mcp_status(manifest)
                self.assertTrue(healthy, detail)
                for dry_run in (True, False):
                    changed, runner = self.sync(manifest, dry_run)
                    self.assertFalse(changed)
                    self.assertEqual(runner.failures, [])
                    self.assert_preserved(original)
                    self.assertEqual(broken.read_bytes(), payload)
                unhealthy = self.manifest({"broken": {"type": "http", "url": "https://broken.example.test/mcp"}})
                self.assertFalse(mcp.mcp_status(unhealthy)[0])

    def test_explicit_instructions_correct_wrong_types_and_preserve_alias_authentication(self) -> None:
        remote = {
            "url": "https://docs.example.test/mcp", "type": "remote",
            "auth": {"type": "oauth", "credentialId": "my-docs"},
            "headers": {"Authorization": "DOCS_AUTH_FROM_ENV", "X-Extra": "EXTRA_FROM_ENV"},
        }
        local = {"command": "tools", "env": {"TOKEN": "TOOLS_TOKEN_FROM_ENV"}}
        manifest = self.manifest({
            "docs": {"url": remote["url"], "type": "http", "instructions": False},
            "local": {"command": "tools", "instructions": True},
        })
        for wrong_false, wrong_true in ((0, 1), ("false", "true"), (True, False)):
            with self.subTest(wrong_false=wrong_false):
                before = json.dumps({"mcpServers": {
                    "my-docs": {**remote, "instructions": wrong_false},
                    "local": {**local, "instructions": wrong_true},
                }}).encode()
                self.target.write_bytes(before)
                self.assertFalse(mcp.mcp_status(manifest)[0])
                self.assertTrue(self.sync(manifest, True)[0])
                self.assertEqual(self.target.read_bytes(), before)
                self.assertTrue(self.sync(manifest)[0])
                servers = json.loads(self.target.read_bytes())["mcpServers"]
                self.assertEqual(servers, {
                    "my-docs": {**remote, "instructions": False},
                    "local": {**local, "instructions": True},
                })
                self.assertIs(servers["my-docs"]["instructions"], False)
                self.assertIs(servers["local"]["instructions"], True)
                self.assertTrue(mcp.mcp_status(manifest)[0])
                self.assertFalse(self.sync(manifest)[0])

    def test_omitting_instructions_preserves_provider_choice_during_other_repairs(self) -> None:
        server = {"command": "tools", "instructions": False}
        self.target.write_text(json.dumps({"mcpServers": {"local": server}}), encoding="utf-8")
        manifest = self.manifest({"local": {"command": "tools", "timeout": 30}})
        self.assertTrue(self.sync(manifest)[0])
        self.assertEqual(json.loads(self.target.read_bytes())["mcpServers"]["local"], {**server, "timeout": 30})
        self.assertTrue(mcp.mcp_status(manifest)[0])

    def test_instructions_never_enable_disabled_or_duplicate_external_servers(self) -> None:
        remote = {"url": "https://docs.example.test/mcp"}
        manifest = self.manifest({"docs": {**remote, "instructions": False}})
        for disabled in (True, False):
            with self.subTest(disabled=disabled):
                path = self.target if disabled else self.target.with_name(".mcp.json")
                self.target.write_bytes(b"{}")
                provider = json.dumps({"mcpServers": {"personal": {**remote, "enabled": not disabled}}}).encode()
                path.write_bytes(provider)
                before = self.target.read_bytes()
                self.assertFalse(mcp.mcp_status(manifest)[0])
                for dry_run in (True, False):
                    changed, runner = self.sync(manifest, dry_run)
                    self.assertFalse(changed)
                    self.assertTrue(runner.failures)
                    self.assert_preserved(before)
                    self.assertEqual(path.read_bytes(), provider)

    def test_policy_change_cannot_replace_another_requirements_named_provider(self) -> None:
        original = {"url": "https://personal.example.test/mcp", "headers": {"X-Auth": "PERSONAL_TOKEN_FROM_ENV"}}
        before = json.dumps({"mcpServers": {"docs": original}}).encode()
        self.target.write_bytes(before)
        manifest = self.manifest({
            "docs": {"url": "https://docs.example.test/mcp", "instructions": False},
            "other": {"url": original["url"]},
        })
        changed, runner = self.sync(manifest)
        self.assertFalse(changed)
        self.assertTrue(runner.failures)
        self.assert_preserved(before)

    def test_policy_change_does_not_take_another_accounts_healthy_alias(self) -> None:
        remote = {"url": "https://docs.example.test/mcp"}
        first = {**remote, "instructions": False, "headers": {"Authorization": "FIRST_TOKEN_FROM_ENV"}}
        second = {**remote, "instructions": True, "headers": {"Authorization": "SECOND_TOKEN_FROM_ENV"}}
        manifest = self.manifest({"first": first, "second": second})
        self.target.write_text(json.dumps({"mcpServers": {"personal": second}}), encoding="utf-8")
        self.assertTrue(self.sync(manifest)[0])
        self.assertEqual(json.loads(self.target.read_bytes())["mcpServers"], {"first": first, "personal": second})
        self.assertTrue(mcp.mcp_status(manifest)[0])

    def test_sync_preserves_priority_of_user_aliases_with_different_policies(self) -> None:
        remote = {"url": "https://docs.example.test/mcp"}
        quiet = {**remote, "instructions": False}
        manifest = self.manifest({"docs": quiet, "local": {"command": "tools"}})
        self.target.write_text(json.dumps({"mcpServers": {
            "z-first": quiet, "a-second": {**remote, "instructions": True},
        }}), encoding="utf-8")
        self.assertTrue(self.sync(manifest)[0])
        self.assertTrue(mcp.mcp_status(manifest)[0])

    def test_shared_provider_combines_compatible_constraints_in_either_order(self) -> None:
        remote = {"url": "https://docs.example.test/mcp"}
        quiet = {**remote, "instructions": False}
        combined = {**quiet, "timeout": 30}
        for timed in (combined, {**remote, "timeout": 30}):
            for first, second in ((quiet, timed), (timed, quiet)):
                for existing in ({}, {"personal": quiet}):
                    with self.subTest(first=first, second=second, existing=existing):
                        manifest = self.manifest({"first": first, "second": second})
                        before = json.dumps({"mcpServers": existing}).encode()
                        self.target.write_bytes(before)
                        self.assertTrue(self.sync(manifest, dry_run=True)[0])
                        self.assertEqual(self.target.read_bytes(), before)
                        self.assertTrue(self.sync(manifest)[0])
                        actual = json.loads(self.target.read_bytes())["mcpServers"]
                        self.assertEqual(list(actual.values()), [combined])
                        self.assertTrue(mcp.mcp_status(manifest)[0])
                        changed, runner = self.sync(manifest)
                        self.assertFalse(changed)
                        self.assertFalse(runner.failures)

    def test_timeout_health_uses_omp_connection_precedence_without_policy(self) -> None:
        remote = {"url": "https://docs.example.test/mcp"}
        local = {"command": "tools"}
        for first, second, distinct in (
            (remote, remote, False),
            (remote, {**remote, "requestIdFormat": "number"}, False),
            (remote, {**remote, "requestIdFormat": "string"}, True),
            (remote, {**remote, "headers": {}}, True),
            (remote, {**remote, "url": remote["url"] + "/"}, True),
            (remote, {**remote, "auth": {"type": "oauth"}}, True),
            (remote, {**remote, "oauth": {"clientId": "public"}}, True),
            (local, {**local, "args": []}, True),
            (local, {**local, "env": {}}, True),
            (local, {**local, "cwd": "/workspace"}, True),
        ):
            with self.subTest(second=second):
                required = {**second, "timeout": 30}
                manifest = self.manifest({"docs": required})
                before = json.dumps({"mcpServers": {
                    "personal": {**first, "timeout": 5}, "docs": required,
                }}).encode()
                self.target.write_bytes(before)
                self.assertEqual(mcp.mcp_status(manifest)[0], distinct)
                changed, runner = self.sync(manifest)
                self.assertFalse(changed)
                self.assertEqual(bool(runner.failures), not distinct)
                self.assert_preserved(before)

    def test_shadowed_policy_cannot_satisfy_an_explicit_requirement(self) -> None:
        remote = {"url": "https://docs.example.test/mcp"}
        manifest = self.manifest({"docs": {**remote, "instructions": False}})
        for shadowed in (remote, {**remote, "instructions": False}):
            with self.subTest(shadowed=shadowed):
                before = json.dumps({"mcpServers": {
                    "personal": {**remote, "instructions": True},
                    "docs": shadowed,
                }}).encode()
                self.target.write_bytes(before)
                self.assertFalse(mcp.mcp_status(manifest)[0])
                self.assertTrue(self.sync(manifest)[1].failures)
                self.assert_preserved(before)

    def test_ambiguous_writable_stdio_aliases_conflict_without_mutation(self) -> None:
        self.target.write_text(json.dumps({"mcpServers": {
            "first-alias": {"command": "python3", "args": ["-m", "fixture_server"], "timeout": 5},
            "second-alias": {"command": "python3", "args": ["-m", "fixture_server"], "timeout": 10},
        }, "customTopLevel": {"owner": "user"}}), encoding="utf-8")
        before = self.target.read_bytes()
        manifest = self.manifest({"managed": {
            "type": "stdio", "command": "python3", "args": ["-m", "fixture_server"], "timeout": 30,
        }})
        self.assertFalse(mcp.mcp_status(manifest)[0])
        for dry_run in (True, False):
            with self.subTest(dry_run=dry_run):
                changed, runner = self.sync(manifest, dry_run)
                self.assertFalse(changed)
                self.assertTrue(runner.failures)
                self.assert_preserved(before)

    def test_required_cwd_selects_only_matching_writable_alias(self) -> None:
        original = {"mcpServers": {
            "first-alias": {
                "command": "python3", "args": ["-m", "fixture_server"],
                "cwd": "/workspace/first", "timeout": 5,
                "env": {"TOKEN": "FIRST_TOKEN_FROM_ENV"},
            },
            "second-alias": {
                "command": "python3", "args": ["-m", "fixture_server"],
                "cwd": "/workspace/second", "timeout": 10,
                "env": {"TOKEN": "OLD_TOKEN_FROM_ENV", "EXTRA": "EXTRA_TOKEN_FROM_ENV"},
                "providerOptions": {"owner": "user"},
            },
            "invalid": None,
        }, "customTopLevel": {"owner": "user"}}
        self.target.write_text(json.dumps(original), encoding="utf-8")
        before = self.target.read_bytes()
        manifest = self.manifest({"managed": {
            "type": "stdio", "command": "python3", "args": ["-m", "fixture_server"],
            "cwd": "/workspace/second", "timeout": 30, "env": {"TOKEN": "REQUIRED_TOKEN_FROM_ENV"},
        }})
        self.assertFalse(mcp.mcp_status(manifest)[0])
        changed, runner = self.sync(manifest, True)
        self.assertTrue(changed)
        self.assertEqual(runner.failures, [])
        self.assert_preserved(before)
        changed, runner = self.sync(manifest)
        self.assertTrue(changed)
        self.assertEqual(runner.failures, [])
        updated = json.loads(self.target.read_text(encoding="utf-8"))
        self.assertEqual(set(updated["mcpServers"]), {"first-alias", "second-alias", "invalid"})
        self.assertEqual(updated["mcpServers"]["first-alias"], original["mcpServers"]["first-alias"])
        self.assertEqual(updated["mcpServers"]["second-alias"], {
            "type": "stdio", "command": "python3", "args": ["-m", "fixture_server"],
            "cwd": "/workspace/second", "timeout": 30,
            "env": {"TOKEN": "REQUIRED_TOKEN_FROM_ENV", "EXTRA": "EXTRA_TOKEN_FROM_ENV"},
            "providerOptions": {"owner": "user"},
        })
        self.assertIsNone(updated["mcpServers"]["invalid"])
        self.assertEqual(updated["customTopLevel"], {"owner": "user"})
        self.assertEqual(next(self.target.parent.glob("mcp.json.bak.*")).read_bytes(), before)
        self.assertTrue(mcp.mcp_status(manifest)[0])
        converged = self.target.read_bytes()
        self.assertFalse(self.sync(manifest)[0])
        self.assertEqual(self.target.read_bytes(), converged)
        self.assertEqual(len(list(self.target.parent.glob("mcp.json.bak.*"))), 1)

    def test_required_credentials_are_corrected_preserving_extra_references(self) -> None:
        for section, transport, identity in (
            ("headers", "http", {"url": "https://managed.example.test/mcp"}),
            ("env", "stdio", {"command": "python3", "args": ["-m", "fixture_server"]}),
        ):
            for current in ({"EXTRA": "EXTRA_TOKEN_FROM_ENV"},
                            {"TOKEN": "OLD_TOKEN_FROM_ENV", "EXTRA": "EXTRA_TOKEN_FROM_ENV"}):
                with self.subTest(section=section, current=current):
                    for backup in self.target.parent.glob("mcp.json.bak.*"):
                        backup.unlink()
                    self.target.write_text(json.dumps({"mcpServers": {"provider-alias": {
                        **identity, section: current, "providerOptions": {"owner": "user"},
                    }}}), encoding="utf-8")
                    before = self.target.read_bytes()
                    manifest = self.manifest({"managed": {
                        **identity, "type": transport, section: {"TOKEN": "REQUIRED_TOKEN_FROM_ENV"},
                    }})
                    self.assertFalse(mcp.mcp_status(manifest)[0])
                    changed, runner = self.sync(manifest, True)
                    self.assertTrue(changed)
                    self.assertEqual(runner.failures, [])
                    self.assert_preserved(before)
                    changed, runner = self.sync(manifest)
                    self.assertTrue(changed)
                    self.assertEqual(runner.failures, [])
                    updated = json.loads(self.target.read_text(encoding="utf-8"))
                    self.assertEqual(updated["mcpServers"], {"provider-alias": {
                        **identity, "type": transport,
                        section: {"TOKEN": "REQUIRED_TOKEN_FROM_ENV", "EXTRA": "EXTRA_TOKEN_FROM_ENV"},
                        "providerOptions": {"owner": "user"},
                    }})
                    self.assertEqual(next(self.target.parent.glob("mcp.json.bak.*")).read_bytes(), before)
                    self.assertTrue(mcp.mcp_status(manifest)[0])
                    converged = self.target.read_bytes()
                    self.assertFalse(self.sync(manifest)[0])
                    self.assertEqual(self.target.read_bytes(), converged)
                    self.assertEqual(len(list(self.target.parent.glob("mcp.json.bak.*"))), 1)

    def test_external_only_required_credential_drift_remains_a_conflict(self) -> None:
        provider = self.target.with_name(".mcp.json")
        for section, transport, identity in (
            ("headers", "http", {"url": "https://managed.example.test/mcp"}),
            ("env", "stdio", {"command": "python3", "args": ["-m", "fixture_server"]}),
        ):
            for current in ({"EXTRA": "EXTRA_TOKEN_FROM_ENV"},
                            {"TOKEN": "OLD_TOKEN_FROM_ENV", "EXTRA": "EXTRA_TOKEN_FROM_ENV"}):
                with self.subTest(section=section, current=current):
                    self.target.write_bytes(b'{"mcpServers":{"personal":{"url":"https://personal.example.test/mcp"}}}')
                    before = self.target.read_bytes()
                    provider.write_text(json.dumps({"mcpServers": {"external-alias": {
                        **identity, section: current,
                    }}}), encoding="utf-8")
                    provider_bytes = provider.read_bytes()
                    manifest = self.manifest({"managed": {
                        **identity, "type": transport, section: {"TOKEN": "REQUIRED_TOKEN_FROM_ENV"},
                    }})
                    self.assertFalse(mcp.mcp_status(manifest)[0])
                    for dry_run in (True, False):
                        changed, runner = self.sync(manifest, dry_run)
                        self.assertFalse(changed)
                        self.assertTrue(runner.failures)
                        self.assert_preserved(before)
                        self.assertEqual(provider.read_bytes(), provider_bytes)
                        self.assertFalse(mcp.mcp_status(manifest)[0])


if __name__ == "__main__":
    unittest.main()
