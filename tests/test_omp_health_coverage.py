from __future__ import annotations

import contextlib
import io
import json
import os
import secrets
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from dotai_app import health, manifest as manifests, omp, runtime, terminal


# Only the external OMP boundary is synthetic. Its registrations persist across
# processes, so an incorrect operation or scope changes observable user state.
OMP_COMMAND = r'''
import json
import os
import sys
from pathlib import Path

home = Path(os.environ["DOTAI_HOME"])
project = Path(os.environ["OMP_TEST_PROJECT"])
args = sys.argv[1:]

def load(path):
    return json.loads(path.read_text()) if path.exists() else {}

def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))

if args == ["config", "list", "--json"] and "OMP_TEST_CATALOG" in os.environ:
    print(os.environ["OMP_TEST_CATALOG"])
    sys.exit(0)
if args == ["config", "get", "secrets.enabled", "--json"]:
    if "OMP_TEST_CONFIG_OUTPUT" in os.environ:
        print(os.environ["OMP_TEST_CONFIG_OUTPUT"])
        sys.exit(0)
    config = load(home / ".omp" / "test-global.json")
    if "secrets.enabled" not in config:
        sys.exit(2)
    print(json.dumps({"value": config["secrets.enabled"]}))
    sys.exit(0)
if args == ["config", "get", "extensions", "--json"]:
    if "OMP_TEST_CONFIG_OUTPUT" in os.environ:
        print(os.environ["OMP_TEST_CONFIG_OUTPUT"])
    else:
        config = load(home / ".omp" / "test-global.json")
        print(json.dumps({"key": "extensions", "value": config.get("extensions", [])}))
    sys.exit(0)
if args[:3] == ["config", "set", "extensions"] and len(args) == 4:
    if os.environ.get("OMP_TEST_FAIL") == "config-set":
        sys.exit(7)
    path = home / ".omp" / "test-global.json"
    config = load(path)
    config["extensions"] = json.loads(args[3])
    config["sets"] = config.get("sets", 0) + 1
    save(path, config)
    sys.exit(0)
if args[:2] == ["plugin", "marketplace"] and len(args) == 4:
    action, value = args[2:]
    if os.environ.get("OMP_TEST_FAIL") == "marketplace-" + action:
        sys.exit(7)
    path = home / ".omp" / "marketplaces.json"
    registry = load(path)
    records = registry.setdefault("marketplaces", {})
    if action == "add":
        records.setdefault(value.rsplit("/", 1)[-1], {"source": value, "revision": 1})
    elif action == "update" and value in records:
        records[value]["revision"] += 1
    else:
        sys.exit(64)
    save(path, registry)
    sys.exit(0)
if args[:1] == ["plugin"] and len(args) >= 5:
    action = args[1]
    if os.environ.get("OMP_TEST_FAIL") == "plugin-" + action:
        sys.exit(7)
    scope = args[args.index("--scope") + 1]
    if scope not in ("user", "project"):
        sys.exit(64)
    path = (home if scope == "user" else project) / ".omp" / "plugins" / "installed_plugins.json"
    registry = load(path)
    records = registry.setdefault("plugins", {})
    plugin_id = args[-1]
    if action == "install" and "--force" in args:
        records.setdefault(plugin_id, {"revision": 1})
    elif action == "upgrade" and plugin_id in records:
        records[plugin_id]["revision"] += 1
    else:
        sys.exit(64)
    save(path, registry)
    sys.exit(0)
sys.exit(64)
'''


NPX_COMMAND = "import sys\nsys.exit(0 if sys.argv[1:] == ['--version'] else 64)\n"


def route_external_commands(real_run, fixture_bin: Path):
    """Run synthetic external commands as Python processes on every OS."""
    def run(command, *args, **kwargs):
        if isinstance(command, list) and command[0] in ("omp", "scoop", "brew", "apt-get", "pacman", "node", "npx"):
            fixture = fixture_bin / (command[0] + ".py")
            if not fixture.is_file():
                raise FileNotFoundError(command[0])
            command = [sys.executable, str(fixture), *command[1:]]
        return real_run(command, *args, **kwargs)
    return run


class OmpHealthCoverageTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name).resolve()
        self.home = self.directory / "home"
        self.project = self.directory / "project"
        self.bin = self.home / ".local" / "bin"
        self.bin.mkdir(parents=True)
        self.project.mkdir()
        environment = {
            "HOME": str(self.home),
            "USERPROFILE": str(self.home),
            "DOTAI_HOME": str(self.home),
            "DOTAI_STATE_DIR": str(self.directory / "state"),
            "XDG_STATE_HOME": str(self.directory / "xdg-state"),
            "GH_HOST": "example.invalid",
            "DOTAI_PLATFORM": "linux",
            "SCOOP": str(self.home / "scoop"),
            "APPDATA": str(self.home / "appdata"),
            "PATH": str(self.bin),
            "PYTHONPATH": str(ROOT),
            "OMP_TEST_PROJECT": str(self.project),
        }
        if "SYSTEMROOT" in os.environ:
            environment["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
        patcher = mock.patch.dict(os.environ, environment, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        root_patcher = mock.patch.object(runtime, "ROOT", self.project)
        root_patcher.start()
        self.addCleanup(root_patcher.stop)
        color_patcher = mock.patch.object(terminal, "_COLOR_ENABLED", False)
        color_patcher.start()
        self.addCleanup(color_patcher.stop)
        command_patcher = mock.patch.object(
            subprocess, "run", new=route_external_commands(subprocess.run, self.bin)
        )
        command_patcher.start()
        self.addCleanup(command_patcher.stop)
        self.write_command("omp", OMP_COMMAND)
        self.manifest_path = self.project / "fixture-stack.json"
        self.manifest = {
            "version": 1,
            "packages": [],
            "skills": [],
            "marketplaces": [],
            "plugins": [],
            "ompExtensions": [],
            "mcp": {"target": "~/.omp/agent/mcp.json", "servers": {}},
        }
        self.config_path = self.home / ".omp" / "test-global.json"
        self.marketplace_path = self.home / ".omp" / "marketplaces.json"
        self.user_plugins = self.home / ".omp" / "plugins" / "installed_plugins.json"
        self.project_plugins = self.project / ".omp" / "plugins" / "installed_plugins.json"

    def write_command(self, name: str, body: str) -> None:
        path = self.bin / (name + ".py")
        path.write_text(body, encoding="utf-8")
        path.chmod(0o755)

    def write_json(self, path: Path, value: object) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")

    def read_json(self, path: Path) -> dict:
        return json.loads(path.read_text(encoding="utf-8"))

    def run_cli(self, *arguments: str, platform: str = "linux") -> subprocess.CompletedProcess[str]:
        self.write_json(self.manifest_path, self.manifest)
        # Execute the real entry point after isolating project discovery and the
        # unrelated release-network boundary. Parser and dispatch remain real.
        bootstrap = (
            "import runpy, subprocess, sys; from pathlib import Path; "
            f"sys.path.insert(0, {str(ROOT / 'tests')!r}); "
            "from test_omp_health_coverage import route_external_commands; "
            "from dotai_app import runtime, releases; "
            f"runtime.ROOT = Path({str(self.project)!r}); "
            f"subprocess.run = route_external_commands(subprocess.run, Path({str(self.bin)!r})); "
            "releases.latest_release_version = lambda: None; "
            f"runpy.run_path({str(ROOT / 'dotai.py')!r}, run_name='__main__')"
        )
        return subprocess.run(
            [sys.executable, "-c", bootstrap, "--manifest", str(self.manifest_path),
             "--platform", platform, "--color", "never", *arguments],
            cwd=self.project, env=os.environ.copy(), text=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
        )

    def declare_plugins(self) -> None:
        self.manifest["marketplaces"] = [{"name": "team", "source": "owner/team"}]
        self.manifest["plugins"] = [
            {"id": "review@team", "scope": "user"},
            {"id": "local@team", "scope": "project"},
            {"id": "default@team"},
        ]
        self.write_json(self.marketplace_path, {"marketplaces": {"private": {"source": "other/private", "revision": 9}}})
        self.write_json(self.user_plugins, {"plugins": {"private@private": {"revision": 9}}})
        self.write_json(self.project_plugins, {"plugins": {"local@private": {"revision": 8}}})

    def test_full_and_scoped_apply_preserve_registrations_and_plugin_scope(self) -> None:
        for scope in ((), ("--only", "plugins")):
            with self.subTest(scope=scope):
                self.declare_plugins()
                result = self.run_cli("apply", *scope)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(self.read_json(self.marketplace_path), {"marketplaces": {
                    "private": {"source": "other/private", "revision": 9},
                    "team": {"source": "owner/team", "revision": 1},
                }})
                self.assertEqual(self.read_json(self.user_plugins), {"plugins": {
                    "private@private": {"revision": 9},
                    "review@team": {"revision": 1}, "default@team": {"revision": 1},
                }})
                self.assertEqual(self.read_json(self.project_plugins), {"plugins": {
                    "local@private": {"revision": 8}, "local@team": {"revision": 1},
                }})

    def test_update_refreshes_existing_records_without_reinstalling(self) -> None:
        self.declare_plugins()
        installed = self.run_cli("apply")
        self.assertEqual(installed.returncode, 0, installed.stdout + installed.stderr)
        updated = self.run_cli("update")
        self.assertEqual(updated.returncode, 0, updated.stdout + updated.stderr)
        self.assertEqual(self.read_json(self.marketplace_path), {"marketplaces": {
            "private": {"source": "other/private", "revision": 9},
            "team": {"source": "owner/team", "revision": 2},
        }})
        self.assertEqual(self.read_json(self.user_plugins), {"plugins": {
            "private@private": {"revision": 9},
            "review@team": {"revision": 2}, "default@team": {"revision": 2},
        }})
        self.assertEqual(self.read_json(self.project_plugins), {"plugins": {
            "local@private": {"revision": 8}, "local@team": {"revision": 2},
        }})

    def test_dry_run_leaves_registries_extensions_and_success_state_unchanged(self) -> None:
        self.declare_plugins()
        installed = self.run_cli("apply")
        self.assertEqual(installed.returncode, 0, installed.stdout + installed.stderr)
        self.manifest["ompExtensions"] = ["~/preview.ts"]
        self.write_json(self.config_path, {"extensions": ["~/private.ts"], "sets": 0})
        paths = (self.marketplace_path, self.user_plugins, self.project_plugins,
                 self.config_path, Path(os.environ["DOTAI_STATE_DIR"]) / "state.json")
        before = {path: path.read_bytes() for path in paths}
        for args in (("apply",), ("apply", "--only", "plugins", "--only", "extensions"), ("update",)):
            with self.subTest(args=args):
                result = self.run_cli(*args, "--dry-run")
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("[RUN]", result.stdout)
                self.assertEqual({path: path.read_bytes() for path in paths}, before)

    def test_nonzero_marketplace_or_plugin_operation_fails_reconciliation(self) -> None:
        for operation, mode in (("marketplace-add", "apply"), ("plugin-install", "apply"),
                                ("marketplace-update", "update"), ("plugin-upgrade", "update")):
            with self.subTest(operation=operation):
                self.declare_plugins()
                installed = self.run_cli("apply")
                self.assertEqual(installed.returncode, 0, installed.stdout + installed.stderr)
                prior_registry = (self.marketplace_path if operation.startswith("marketplace") else self.user_plugins).read_bytes()
                state_path = Path(os.environ["DOTAI_STATE_DIR"]) / "state.json"
                prior_state = state_path.read_bytes()
                with mock.patch.dict(os.environ, {"OMP_TEST_FAIL": operation}):
                    result = self.run_cli(mode, "--only", "plugins")
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn("[FAIL]", result.stdout)
                self.assertEqual(state_path.read_bytes(), prior_state)
                registry = self.marketplace_path if operation.startswith("marketplace") else self.user_plugins
                self.assertEqual(registry.read_bytes(), prior_registry)

    def test_registry_matches_nested_exact_ids_not_substrings(self) -> None:
        path = self.directory / "registry.json"
        self.write_json(path, {"plugins": [{"records": {"review@team": {"metadata": ["local@team"]}}}]})
        for needle, expected in (("review@team", True), ("local@team", True),
                                 ("review", False), ("team", False), ("view@team", False)):
            with self.subTest(needle=needle):
                self.assertEqual(omp.registry_contains(path, needle), expected)

    def test_registry_missing_malformed_wrong_shape_and_unreadable_are_unhealthy(self) -> None:
        path = self.directory / "registry.json"
        self.assertFalse(omp.registry_contains(path, "review@team"))
        for payload in (b"{", b"[]", b"null", b'"review@team"', b"\xff"):
            with self.subTest(payload=payload):
                path.write_bytes(payload)
                self.assertFalse(omp.registry_contains(path, "review@team"))
        self.write_json(path, {"review@team": {}})
        with mock.patch.object(Path, "read_text", side_effect=PermissionError("fixture denied")):
            self.assertFalse(omp.registry_contains(path, "review@team"))
        path.unlink()
        path.mkdir()
        self.assertFalse(omp.registry_contains(path, "review@team"))

    def test_extensions_keep_unrelated_entries_and_semantic_paths_without_repeat_mutation(self) -> None:
        existing = self.home / "extensions" / "present.ts"
        existing.parent.mkdir()
        existing.write_text("// fixture\n", encoding="utf-8")
        self.manifest["ompExtensions"] = ["~/extensions/present.ts", "~/extensions/new.ts"]
        self.write_json(self.config_path, {
            "extensions": ["~/private.ts", str(existing)], "unrelated": {"theme": "private"}, "sets": 0,
        })
        runner = runtime.Runner("linux")
        with contextlib.redirect_stdout(io.StringIO()):
            omp.reconcile_omp_extensions(self.manifest, runner)
        self.assertFalse(runner.failures)
        self.assertEqual(self.read_json(self.config_path), {
            "extensions": ["~/private.ts", str(existing), "~/extensions/new.ts"],
            "unrelated": {"theme": "private"}, "sets": 1,
        })
        snapshot = self.config_path.read_bytes()
        with contextlib.redirect_stdout(io.StringIO()):
            omp.reconcile_omp_extensions(self.manifest, runner)
        self.assertFalse(runner.failures)
        self.assertEqual(self.config_path.read_bytes(), snapshot)

    def test_invalid_real_config_output_fails_without_destructive_set(self) -> None:
        self.manifest["ompExtensions"] = ["~/extensions/managed.ts"]
        self.write_json(self.config_path, {"extensions": ["~/private.ts"], "sets": 0})
        snapshot = self.config_path.read_bytes()
        for raw in ("", "{broken", "[]", "null", "3", "{}", '{"value":null}',
                    '{"value":"~/private.ts"}', '{"value":[42]}'):
            with self.subTest(raw=raw), mock.patch.dict(os.environ, {"OMP_TEST_CONFIG_OUTPUT": raw}):
                runner = runtime.Runner("linux")
                with contextlib.redirect_stdout(io.StringIO()):
                    omp.reconcile_omp_extensions(self.manifest, runner)
                self.assertTrue(runner.failures)
                self.assertEqual(self.config_path.read_bytes(), snapshot)
                self.assertFalse(omp.omp_extension_status(self.manifest, runner)[0])

    def test_extension_registration_and_source_are_independently_required(self) -> None:
        source = self.home / "extensions" / "managed.ts"
        self.manifest["ompExtensions"] = ["~/extensions/managed.ts"]
        for registered, available, expected in ((False, False, False), (False, True, False),
                                                (True, False, False), (True, True, True)):
            with self.subTest(registered=registered, available=available):
                self.write_json(self.config_path, {"extensions": [str(source)] if registered else []})
                source.parent.mkdir(exist_ok=True)
                if available:
                    source.write_text("// fixture\n", encoding="utf-8")
                else:
                    source.unlink(missing_ok=True)
                healthy, detail = omp.omp_extension_status(self.manifest, runtime.Runner("linux"))
                self.assertEqual(healthy, expected, detail)
                if not expected:
                    self.assertIn("not configured" if not registered else "source missing", detail)

    def test_status_reports_package_marketplace_scopes_and_extension_health(self) -> None:
        self.declare_plugins()
        installed = self.run_cli("apply")
        self.assertEqual(installed.returncode, 0, installed.stdout + installed.stderr)
        self.manifest["packages"] = [{"name": "Fixture tool", "check": [sys.executable, "-c", "print('ready')"], "install": {}}]
        healthy = self.run_cli("status")
        self.assertEqual(healthy.returncode, 0, healthy.stdout + healthy.stderr)
        for label in ("[OK] Fixture tool:", "[OK] team", "[OK] review@team", "[OK] local@team", "[INACTIVE]"):
            self.assertIn(label, healthy.stdout)
        # A project registration cannot satisfy a user plugin, or vice versa.
        self.write_json(self.user_plugins, {"plugins": {"local@team": {}, "default@team": {}}})
        self.write_json(self.project_plugins, {"plugins": {"review@team": {}}})
        wrong_scopes = self.run_cli("status")
        self.assertEqual(wrong_scopes.returncode, 1, wrong_scopes.stdout + wrong_scopes.stderr)
        self.assertIn("[MISSING] review@team", wrong_scopes.stdout)
        self.assertIn("[MISSING] local@team", wrong_scopes.stdout)
        self.manifest["packages"][0]["check"] = [sys.executable, "-c", "raise SystemExit(4)"]
        self.manifest["ompExtensions"] = ["~/missing.ts"]
        self.write_json(self.config_path, {"extensions": []})
        self.write_json(self.marketplace_path, {"marketplaces": {"team-extra": {}}})
        unhealthy = self.run_cli("status")
        self.assertEqual(unhealthy.returncode, 1, unhealthy.stdout + unhealthy.stderr)
        for label in ("[MISSING] Fixture tool:", "[MISSING] team", "OMP extensions:", "not configured", "[INACTIVE]"):
            self.assertIn(label, unhealthy.stdout)

    def test_doctor_uses_platform_manager_and_missing_manager_is_nonzero(self) -> None:
        for platform, manager in (("windows", "scoop"), ("macos", "brew"),
                                  ("ubuntu", "apt-get"), ("wsl", "apt-get"), ("arch", "pacman")):
            with self.subTest(platform=platform):
                self.write_command(manager, "import sys\nsys.exit(0 if sys.argv[1:] == ['--version'] else 64)\n")
                available = self.run_cli("doctor", platform=platform)
                self.assertEqual(available.returncode, 0, available.stdout + available.stderr)
                self.assertIn(f"[OK] {manager}", available.stdout)
                (self.bin / (manager + ".py")).unlink()
                missing = self.run_cli("doctor", platform=platform)
                self.assertEqual(missing.returncode, 1, missing.stdout + missing.stderr)
                self.assertIn(f"[FAIL] {manager}", missing.stdout)

    def test_doctor_checks_effective_hide_secrets_only_for_selected_recipe(self) -> None:
        step = ["omp", "config", "set", "secrets.enabled", "on"]
        configure = {"default": [step], "linux": []}
        self.manifest["packages"] = [{
            "name": "Fixture tool", "check": [sys.executable, "--version"],
            "install": {}, "configure": configure,
        }]
        unmanaged = self.run_cli("doctor")
        self.assertEqual(unmanaged.returncode, 0, unmanaged.stdout)
        self.assertNotIn("Hide Secrets", unmanaged.stdout)
        del configure["linux"]
        for requested, effective, badge in (
            ("on", "on", "OK"), ("on", "auto", "DRIFT"), ("on", "off", "DRIFT"),
            ("auto", "auto", "OK"), ("off", "off", "OK"), ("on", True, "FAIL"), ("on", None, "FAIL"),
            ("true", "on", "DRIFT"),
        ):
            with self.subTest(requested=requested, effective=effective):
                step[-1] = requested
                config = {} if effective is None else {"secrets.enabled": effective}
                self.write_json(self.config_path, config)
                result = self.run_cli("doctor")
                self.assertEqual(result.returncode, int(badge != "OK"), result.stdout + result.stderr)
                self.assertIn(f"[{badge}] Hide Secrets", result.stdout)
                self.assertNotIn("<redacted>", result.stdout)
                self.assertEqual(self.read_json(self.config_path), config)

    def test_doctor_checks_custom_hide_secrets_steps_against_effective_catalog(self) -> None:
        steps = []
        self.manifest["packages"] = [{
            "name": "Fixture tool", "check": [sys.executable, "--version"],
            "install": {}, "configure": steps,
        }]
        self.write_json(self.config_path, {"secrets.enabled": "on"})
        for args, effective, badge in (
            (["set", "secrets.enabled", "on"], "off", "DRIFT"),
            (["set", "secrets.enabled", "on", "--json"], "on", "OK"),
            (["--json", "set", "secrets.enabled", "on"], "auto", "DRIFT"),
            (["set", "secrets.enabled", '"off"'], "off", "OK"),
            (["set", "secrets.enabled", '"off'], "off", "DRIFT"),
            (["set", "secrets.enabled", "on"], True, "FAIL"),
        ):
            steps[:] = [["omp", "config", *args]]
            catalog = {"secrets.enabled": {"value": effective}}
            with self.subTest(args=args, effective=effective), mock.patch.dict(os.environ, {"OMP_TEST_CATALOG": json.dumps(catalog)}):
                result = self.run_cli("doctor")
                self.assertEqual(result.returncode, int(badge != "OK"), result.stdout + result.stderr)
                self.assertIn(f"[{badge}] Hide Secrets", result.stdout)
        with mock.patch.dict(os.environ, {"OMP_TEST_CATALOG": "invalid", "OMP_TEST_CONFIG_OUTPUT": "invalid"}):
            result = self.run_cli("doctor")
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertIn("[FAIL] Hide Secrets", result.stdout)
        steps[:] = [
            ["omp", "config", "set", "secrets.enabled", "off"],
            [r"C:\tools\omp.exe", "config", "set", "secrets.enabled", "on", "--json"],
        ]
        self.assertIn("[OK] Hide Secrets", self.run_cli("doctor").stdout)
        steps[:] = ["omp config set secrets.enabled on"]
        self.assertNotIn("Hide Secrets", self.run_cli("doctor").stdout)

    def test_generic_linux_doctor_needs_no_manager_and_retains_stack_failures(self) -> None:
        result = self.run_cli("doctor")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("Package manager:", result.stdout)
        self.assertIn("[INACTIVE]", result.stdout)
        self.manifest["plugins"] = [{"id": "missing@team"}]
        unhealthy = self.run_cli("doctor")
        self.assertEqual(unhealthy.returncode, 1, unhealthy.stdout + unhealthy.stderr)
        self.assertIn("[MISSING] missing@team", unhealthy.stdout)
        self.assertIn("Config target:", unhealthy.stdout)

    def test_doctor_checks_permissions_of_nearest_existing_config_ancestor(self) -> None:
        self.manifest["mcp"]["target"] = str(self.home / "absent" / "nested" / "mcp.json")
        report = io.StringIO()
        # ACL behavior is an OS boundary; deny the existing ancestor only. A
        # check of either nonexistent directory would incorrectly report OK.
        with mock.patch.object(health.os, "access", side_effect=lambda path, mode: path != self.home), contextlib.redirect_stdout(report):
            healthy = health.doctor(self.manifest, runtime.Runner("linux"))
        self.assertFalse(healthy)
        self.assertIn("Config target:", report.getvalue())
        self.assertIn("[FAIL]", report.getvalue())
        self.assertFalse((self.home / "absent").exists())

    @unittest.skipUnless(sys.platform.startswith("linux") and Path("/sys").is_dir(), "Uses Linux read-only sysfs for a real unwritable ancestor")
    def test_doctor_rejects_unwritable_existing_ancestor_for_absent_config_path(self) -> None:
        if os.access("/sys", os.W_OK):
            self.skipTest("sysfs is writable on this host")
        target = Path("/sys") / f"dotai-fixture-{self.directory.name}" / "nested" / "mcp.json"
        self.manifest["mcp"]["target"] = str(target)
        result = self.run_cli("doctor")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("Config target:", result.stdout)
        self.assertIn("[FAIL]", result.stdout)
        self.assertFalse(target.parent.exists())

    def test_platform_dispatch_does_not_require_or_initialize_manifest(self) -> None:
        for platform in ("windows", "wsl", "ubuntu", "arch", "macos", "linux"):
            with self.subTest(platform=platform):
                missing = self.project / "never-create.json"
                result = self.run_cli("--manifest", str(missing), "platform", platform=platform)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), platform)
                self.assertFalse(missing.exists())

    def test_apply_and_update_reject_recommendation_flags_before_mutation(self) -> None:
        self.write_json(self.manifest_path, self.manifest)
        manifest_before = self.manifest_path.read_bytes()
        for mode in ("apply", "update"):
            for flag in ("--recommended", "--recommended-skills", "--enforce"):
                with self.subTest(mode=mode, flag=flag):
                    result = self.run_cli(mode, flag)
                    self.assertEqual(result.returncode, 2)
                    self.assertIn(f"unrecognized arguments: {flag}", result.stderr)
                    self.assertEqual(self.manifest_path.read_bytes(), manifest_before)
                    self.assertFalse(Path(os.environ["DOTAI_STATE_DIR"]).exists())
                    self.assertFalse(self.marketplace_path.exists())
                    self.assertFalse(self.user_plugins.exists())
                    self.assertFalse(self.config_path.exists())

    def test_doctor_warns_when_populated_local_bin_is_missing_from_shell_path_on_unix(self) -> None:
        other_bin = self.directory / "other-bin"
        other_bin.mkdir()
        with mock.patch.dict(os.environ, {"PATH": str(other_bin)}):
            report = io.StringIO()
            with contextlib.redirect_stdout(report):
                self.assertFalse(health.doctor(self.manifest, runtime.Runner("linux")))
            self.assertIn("Shell PATH:", report.getvalue())
            self.assertIn("[DRIFT]", report.getvalue())
            self.assertIn(str(self.bin), report.getvalue())

            # Non-executable files alone in ~/.local/bin do not trigger a false PATH warning on Unix.
            if os.name != "nt":
                (self.bin / "omp.py").chmod(0o644)
                (self.bin / ".keep").write_text("", encoding="utf-8")
                quiet_report = io.StringIO()
                with contextlib.redirect_stdout(quiet_report):
                    self.assertTrue(health.doctor(self.manifest, runtime.Runner("linux")))
                self.assertNotIn("Shell PATH:", quiet_report.getvalue())
                (self.bin / "omp.py").chmod(0o755)
            win_report = io.StringIO()
            with contextlib.redirect_stdout(win_report):
                self.write_command("scoop", "import sys\nsys.exit(0)\n")
                self.assertTrue(health.doctor(self.manifest, runtime.Runner("windows")))
            self.assertNotIn("Shell PATH:", win_report.getvalue())

    def test_doctor_requires_working_npx_for_installed_skills_without_web_guidance(self) -> None:
        skill_dir = self.home / ".agents" / "skills" / "review"
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text("# Review\n", encoding="utf-8")
        self.manifest["skills"] = [{
            "source": "owner/skills", "agent": "universal", "skills": ["review"], "checkSkills": ["review"],
        }]
        self.write_command("node", "print('v24.1.0')\n")
        self.write_command("npx", "import sys\nsys.exit(1)\n")
        broken = self.run_cli("doctor")
        self.assertEqual(broken.returncode, 1, broken.stdout + broken.stderr)
        self.assertRegex(broken.stdout, r"\[FAIL\].*\bnpx\b")

        self.write_command("npx", NPX_COMMAND)
        healthy = self.run_cli("doctor")
        self.assertEqual(healthy.returncode, 0, healthy.stdout + healthy.stderr)

    def test_doctor_checks_distinct_installer_paths_and_names_affected_sources(self) -> None:
        custom = "private-installer-path"
        self.manifest["skills"] = [
            {"source": "owner/custom", "ompEnvironment": {"PATH": custom}},
            {"source": "owner/default"},
            {"source": "owner/shared", "ompEnvironment": {"PATH": custom}},
        ]
        self.write_command("node", (
            "import os, pathlib\n"
            "path = os.environ['PATH']\n"
            "log = pathlib.Path(os.environ['DOTAI_HOME']) / 'probes'\n"
            "with log.open('a', encoding='utf-8') as out: print(path, file=out)\n"
            f"print('v18.0.0' if path == {custom!r} else 'v24.1.0')\n"
        ))
        self.write_command("npx", NPX_COMMAND)
        runner = runtime.Runner("linux")
        original = runner.env.copy()
        with mock.patch.object(health, "print_status", return_value=True), contextlib.redirect_stdout(io.StringIO()) as report:
            self.assertFalse(health.doctor(self.manifest, runner))
        self.assertCountEqual((self.home / "probes").read_text(encoding="utf-8").splitlines(), [custom, original["PATH"]])
        failures = "\n".join(line for line in report.getvalue().splitlines() if "[FAIL]" in line)
        self.assertIn("owner/custom", failures)
        self.assertIn("owner/shared", failures)
        self.assertNotIn("owner/default", failures)
        self.assertIn("Node.js", failures)
        self.assertNotIn(custom, report.getvalue())
        self.assertEqual(runner.env, original)
        self.assertEqual(runner.failures, [])

    def test_doctor_checks_modern_web_guidance_node_version_requirement(self) -> None:
        skill_dir = self.home / ".agents" / "skills" / "modern-web-guidance"
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text("# Modern Web Guidance\n", encoding="utf-8")
        self.manifest["skills"] = [{
            "source": "GoogleChrome/modern-web-guidance",
            "agent": "universal",
            "skills": ["modern-web-guidance"],
            "checkSkills": ["modern-web-guidance"],
        }]
        self.write_command("npx", NPX_COMMAND)
        for node_script, expected_healthy, web_badge in (
            (None, False, "[FAIL]"),
            ("print('v20.11.1')\n", False, "[FAIL]"),
            ("print('v22.0.0')\n", False, "[OK]"),
            ("print('v24.1.0')\n", True, "[OK]"),
        ):
            with self.subTest(node_script=node_script):
                node_path = self.bin / "node.py"
                if node_script is None:
                    node_path.unlink(missing_ok=True)
                else:
                    self.write_command("node", node_script)
                report = io.StringIO()
                with contextlib.redirect_stdout(report):
                    self.assertEqual(health.doctor(self.manifest, runtime.Runner("linux")), expected_healthy)
                self.assertIn("Skill runtime:", report.getvalue())
                self.assertIn(f"{web_badge} Modern Web Guidance", report.getvalue())

    def test_doctor_detects_conflicting_inherited_skill_env_without_leaking_values(self) -> None:
        skill_dir = self.home / ".agents" / "skills" / "modern-web-guidance"
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text("# Modern Web Guidance\n", encoding="utf-8")
        self.write_command("node", "print('v24.1.0')\n")
        self.write_command("npx", NPX_COMMAND)
        with contextlib.redirect_stdout(io.StringIO()):
            omp.reconcile_skill_environment({"DISABLE_TELEMETRY": "1"}, runtime.Runner("linux"))
        self.manifest["skills"] = [{
            "source": "GoogleChrome/modern-web-guidance",
            "agent": "universal",
            "skills": ["modern-web-guidance"],
            "checkSkills": ["modern-web-guidance"],
            "ompEnvironment": {"DISABLE_TELEMETRY": "1"},
        }]
        secret_override = "override-" + secrets.token_urlsafe(18)
        with mock.patch.dict(os.environ, {"DISABLE_TELEMETRY": secret_override}):
            report = io.StringIO()
            with contextlib.redirect_stdout(report):
                self.assertFalse(health.doctor(self.manifest, runtime.Runner("linux")))
        output = report.getvalue()
        self.assertIn("Skill environment:", output)
        self.assertIn("[DRIFT]", output)
        self.assertIn("DISABLE_TELEMETRY", output)
        self.assertNotIn(secret_override, output)

        # Empty or matching inherited env values do not override OMP's dotenv defaults.
        for benign in ("", "1"):
            with self.subTest(benign=benign), mock.patch.dict(os.environ, {"DISABLE_TELEMETRY": benign}):
                report = io.StringIO()
                with contextlib.redirect_stdout(report):
                    self.assertTrue(health.doctor(self.manifest, runtime.Runner("linux")))
                self.assertNotIn("[DRIFT]", report.getvalue())

    def test_doctor_reports_unset_mcp_env_references_without_flagging_literals_or_printing_secrets(self) -> None:
        self.manifest["mcp"]["servers"] = {
            "context7": {
                "type": "http",
                "url": "https://mcp.context7.com/mcp",
                "headers": {"CONTEXT7_API_KEY": "CONTEXT7_API_KEY", "X-Client-Mode": "readonly"},
            },
            "local-tools": {
                "type": "stdio",
                "command": "npx",
                "args": ["-y", "@scope/server"],
                "env": {"API_TOKEN": "LOCAL_API_TOKEN", "LOG_LEVEL": "warning", "APP_ENV": "PROD"},
            },
        }
        mcp_target = self.home / ".omp" / "agent" / "mcp.json"
        self.write_json(mcp_target, {"mcpServers": self.manifest["mcp"]["servers"]})

        report = io.StringIO()
        with contextlib.redirect_stdout(report):
            self.assertTrue(health.doctor(self.manifest, runtime.Runner("linux")))
        unset_output = report.getvalue()
        self.assertIn("MCP environment:", unset_output)
        self.assertIn("[INACTIVE]", unset_output)
        self.assertIn("context7 (CONTEXT7_API_KEY)", unset_output)
        self.assertIn("local-tools (LOCAL_API_TOKEN)", unset_output)
        self.assertNotIn("LOG_LEVEL", unset_output)
        self.assertNotIn("warning", unset_output)
        self.assertNotIn("APP_ENV", unset_output)
        self.assertNotIn("readonly", unset_output)

        secret_a = "secA-" + secrets.token_urlsafe(24)
        secret_b = "secB-" + secrets.token_urlsafe(24)
        with mock.patch.dict(os.environ, {"CONTEXT7_API_KEY": secret_a, "LOCAL_API_TOKEN": secret_b}):
            set_report = io.StringIO()
            with contextlib.redirect_stdout(set_report):
                self.assertTrue(health.doctor(self.manifest, runtime.Runner("linux")))
        ready_output = set_report.getvalue()
        self.assertIn("MCP environment:", ready_output)
        self.assertNotIn("context7 (CONTEXT7_API_KEY)", ready_output)
        self.assertNotIn(secret_a, ready_output)
        self.assertNotIn(secret_b, ready_output)

    def test_doctor_reports_accumulated_backup_files_without_failing_health(self) -> None:
        mcp_dir = self.home / ".omp" / "agent"
        mcp_dir.mkdir(parents=True, exist_ok=True)
        (mcp_dir / "mcp.json.bak.20261116T000001Z").write_text("{}", encoding="utf-8")
        (mcp_dir / ".env.bak.20261116T000002Z").write_text("", encoding="utf-8")
        default_manifest = self.project / "stack.json"
        (self.project / "stack.json.bak.20261116T000003Z").write_text("{}", encoding="utf-8")
        report = io.StringIO()
        with mock.patch.object(manifests, "DEFAULT_MANIFEST", default_manifest), contextlib.redirect_stdout(report):
            self.assertTrue(health.doctor(self.manifest, runtime.Runner("linux")))
        output = report.getvalue()
        self.assertIn("Backups:", output)
        self.assertIn("[INACTIVE]", output)
        self.assertIn("3 backup file(s)", output)


    def test_verbose_status_emits_sanitized_package_probe_diagnostics(self) -> None:
        secret_val = "probe-secret-" + secrets.token_urlsafe(16)
        self.manifest["packages"] = [{
            "name": "failing-tool",
            "check": [sys.executable, "-c", f"import sys; sys.stderr.write('auth token={secret_val}\\n'); sys.exit(3)"],
            "install": {"linux": [["true"]]},
        }]
        mcp_target = self.home / ".omp" / "agent" / "mcp.json"
        self.write_json(mcp_target, {"mcpServers": {}})
        report = io.StringIO()
        with contextlib.redirect_stdout(report):
            self.assertFalse(health.print_status(self.manifest, runtime.Runner("linux", verbose=True)))
        output = report.getvalue()
        self.assertIn("probe:", output)
        self.assertIn("(exit 3)", output)
        self.assertIn("stderr:", output)
        self.assertNotIn(secret_val, output)

if __name__ == "__main__":
    unittest.main()
