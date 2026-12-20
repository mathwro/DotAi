from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import secrets
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from dotai_app import cli, manifest as manifests, recommendations, releases, runtime, state, terminal


def minimal_manifest(mcp_target: str = "mcp.json") -> dict:
    return {
        "version": 1,
        "packages": [],
        "skills": [],
        "marketplaces": [],
        "plugins": [],
        "ompExtensions": [],
        "ompRouting": None,
        "mcp": {"target": mcp_target, "servers": {}},
    }


def make_package(name: str, *, check: str = "true", install_cmd: str = "echo install", **extra) -> dict:
    return {
        "name": name,
        "check": [check, "--version"],
        "install": {"default": [install_cmd]},
        **extra,
    }


class BaselineRecommendationTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.path = self.root / "stack.json"
        self.example_path = self.root / "stack.example.json"
        self.state_dir = self.root / "state"
        self.mcp_target = self.root / ".omp" / "agent" / "mcp.json"
        environment = mock.patch.dict(os.environ, {
            "HOME": str(self.root),
            "USERPROFILE": str(self.root),
            "DOTAI_HOME": str(self.root),
            "DOTAI_STATE_DIR": str(self.state_dir),
            "XDG_STATE_HOME": str(self.root / "xdg"),
            "GH_HOST": "github.com",
            "NO_COLOR": "1",
            "DOTAI_PLATFORM": "linux",
        })
        environment.start()
        self.addCleanup(environment.stop)
        color = mock.patch.object(terminal, "_COLOR_ENABLED", False)
        color.start()
        self.addCleanup(color.stop)
        example_patch = mock.patch.object(manifests, "EXAMPLE_MANIFEST", self.example_path)
        example_patch.start()
        self.addCleanup(example_patch.stop)
        release_patch = mock.patch.object(releases, "latest_release_version", return_value=None)
        release_patch.start()
        self.addCleanup(release_patch.stop)

    def write_manifests(self, local: dict, example: dict) -> None:
        self.path.write_text(json.dumps(local, indent=2) + "\n", encoding="utf-8")
        self.example_path.write_text(json.dumps(example, indent=2) + "\n", encoding="utf-8")

    def test_state_persists_and_validates_managed_stack_baseline_per_manifest(self) -> None:
        other = self.root / "other.json"
        pkg = make_package("GitHub CLI", check="gh")
        baseline = {
            "packages": [pkg],
            "mcpServers": {"context7": {"type": "http", "url": "https://mcp.context7.com/mcp"}},
            "ompExtensions": ["~/.pi/agent/extensions/rtk.ts"],
        }
        other_baseline = {
            "packages": [],
            "mcpServers": {},
            "ompExtensions": ["~/other.ts"],
        }
        self.assertIsNone(state.managed_stack_baseline(self.path))
        state.save_managed_stack_baseline(self.path, baseline)
        state.save_managed_stack_baseline(other, other_baseline)

        self.assertEqual(state.managed_stack_baseline(self.path), baseline)
        self.assertEqual(state.managed_stack_baseline(other), other_baseline)

        raw = json.loads((self.state_dir / "recommended-baseline.json").read_text(encoding="utf-8"))
        key = os.path.normcase(str(self.path.resolve()))
        self.assertEqual(raw[key]["version"], 1)

        # Corrupt / malformed payloads return None without mutating disk
        target = self.state_dir / "recommended-baseline.json"
        for payload in (
            b"{",
            b"[]",
            b"\xff",
            json.dumps({key: {"version": 1, "packages": ["bad"], "mcpServers": {}, "ompExtensions": []}}).encode(),
            json.dumps({key: {"version": 1, "packages": [], "mcpServers": [], "ompExtensions": []}}).encode(),
            json.dumps({key: {"version": 1, "packages": [], "mcpServers": {}, "ompExtensions": [123]}}).encode(),
            json.dumps({key: {"version": 2, "packages": [], "mcpServers": {}, "ompExtensions": []}}).encode(),
        ):
            with self.subTest(payload=payload):
                target.write_bytes(payload)
                self.assertIsNone(state.managed_stack_baseline(self.path))
                self.assertEqual(target.read_bytes(), payload)

    def test_first_run_conservative_ownership_detects_add_converged_and_drift_vs_enforce(self) -> None:
        curl_pkg = make_package("curl", check="curl")
        gh_pkg = make_package("GitHub CLI", check="gh")
        old_rtk = make_package("RTK", check="rtk", install_cmd="curl https://old.invalid | sh")
        new_rtk = make_package(
            "RTK", check="rtk", minimumVersion="0.43",
            install_cmd="sha256-pinned-v0.50.0",
            update={"linux": ["pinned-update"]},
        )
        old_graphify = make_package(
            "Graphify", check="graphify",
            configure={"default": [["graphify", "install", "--platform", "pi"]]},
        )
        new_graphify = make_package("Graphify", check="graphify")
        custom_pkg = make_package("PersonalTool", check="personal")

        local = minimal_manifest(str(self.mcp_target))
        local["packages"] = [curl_pkg, old_rtk, old_graphify, custom_pkg]
        local["mcp"]["servers"] = {
            "context7": {"type": "http", "url": "https://mcp.context7.com/mcp"},
            "personal-mcp": {"type": "http", "url": "https://personal.example.com/mcp"},
        }
        local["ompExtensions"] = ["~/custom-ext.ts"]

        example = minimal_manifest(str(self.mcp_target))
        example["packages"] = [curl_pkg, gh_pkg, new_rtk, new_graphify]
        example["mcp"]["servers"] = {
            "context7": {"type": "http", "url": "https://mcp.context7.com/mcp"},
            "microsoft-learn": {"type": "http", "url": "https://learn.microsoft.com/api/mcp"},
        }
        example["ompExtensions"] = ["~/.pi/agent/extensions/rtk.ts"]
        self.write_manifests(local, example)

        baseline, changes, conflicts, _ = recommendations.recommended_stack_plan(local, self.path, enforce=False)
        self.assertEqual(baseline["packages"], [curl_pkg])
        self.assertEqual(baseline["mcpServers"], {"context7": {"type": "http", "url": "https://mcp.context7.com/mcp"}})
        self.assertEqual(baseline["ompExtensions"], [])
        self.assertEqual(
            [(c["section"], c["kind"], c["id"]) for c in changes],
            [
                ("packages", "add", "GitHub CLI"),
                ("mcpServers", "add", "microsoft-learn"),
                ("ompExtensions", "add", "~/.pi/agent/extensions/rtk.ts"),
            ],
        )
        self.assertEqual(
            conflicts,
            ["Recommended package RTK", "Recommended package Graphify"],
        )

        # With enforce=True, RTK and Graphify become update proposals, while custom items remain untouched
        _, enforced_changes, enforced_conflicts, _ = recommendations.recommended_stack_plan(local, self.path, enforce=True)
        self.assertEqual(enforced_conflicts, [])
        self.assertEqual(
            [(c["section"], c["kind"], c["id"]) for c in enforced_changes],
            [
                ("packages", "add", "GitHub CLI"),
                ("packages", "update", "RTK"),
                ("packages", "update", "Graphify"),
                ("mcpServers", "add", "microsoft-learn"),
                ("ompExtensions", "add", "~/.pi/agent/extensions/rtk.ts"),
            ],
        )

    def test_preview_describes_changes_safely_and_redacts_secrets_without_json_dump(self) -> None:
        secret = secrets.token_urlsafe(24)
        old_pkg = make_package(
            "RTK", check="rtk",
            install_cmd=f"curl --header 'Authorization: Bearer {secret}' https://example.com",
        )
        new_pkg = make_package(
            "RTK", check="rtk", minimumVersion="0.43", updateGroup="core",
            install_cmd="pinned-install", update={"default": ["pinned-update"]},
        )
        old_mcp = {
            "type": "http",
            "url": "https://mcp.example.com/old",
            "headers": {"Authorization": f"Bearer {secret}", "X-Api-Key": secret},
        }
        new_mcp = {
            "type": "http",
            "url": "https://mcp.example.com/new",
            "headers": {"Authorization": "API_TOKEN_ENV", "X-Api-Key": "API_KEY_ENV"},
            "instructions": False,
        }
        stdio_mcp = {
            "command": "npx",
            "args": ["-y", "@scope/mcp"],
            "env": {"SECRET_TOKEN": secret},
        }

        local = minimal_manifest(str(self.mcp_target))
        local["packages"] = [old_pkg]
        local["mcp"]["servers"] = {"example": old_mcp, "custom": {"type": "http", "url": f"https://user:{secret}@custom.invalid/mcp"}}
        local["ompExtensions"] = ["~/old-ext.ts"]

        example = minimal_manifest(str(self.mcp_target))
        example["packages"] = [new_pkg, make_package("GitHub CLI", check="gh")]
        example["mcp"]["servers"] = {"example": new_mcp, "local-stdio": stdio_mcp}
        example["ompExtensions"] = ["~/.pi/agent/extensions/rtk.ts"]
        self.write_manifests(local, example)
        state.save_managed_stack_baseline(self.path, {
            "packages": [old_pkg],
            "mcpServers": {"example": old_mcp},
            "ompExtensions": ["~/old-ext.ts"],
        })

        baseline = self.state_dir / "recommended-baseline.json"
        baseline_before = baseline.read_bytes()
        output = io.StringIO()
        with (
            mock.patch.dict(os.environ, {"LEAKED_TEST_SECRET": secret}),
            mock.patch("builtins.input", side_effect=AssertionError("preview must not prompt")),
            mock.patch.object(subprocess, "run", side_effect=AssertionError("preview must not run commands")),
            contextlib.redirect_stdout(output),
        ):
            self.assertEqual(cli.main(["--manifest", str(self.path), "recommendations"]), 0)

        text = output.getvalue()
        self.assertNotIn(secret, text)
        self.assertNotIn("API_TOKEN_ENV", text)
        self.assertNotIn("API_KEY_ENV", text)
        self.assertNotIn('"packages":', text)
        self.assertNotIn('"servers":', text)
        self.assertIn("Update package RTK", text)
        self.assertIn("install", text)
        self.assertIn("minimumVersion", text)
        self.assertIn("update", text)
        self.assertIn("Add package GitHub CLI", text)
        self.assertIn("Update MCP server example (http)", text)
        self.assertIn("instructions=false", text)
        self.assertIn("headers", text)
        self.assertIn("url", text)
        self.assertIn("Add MCP server local-stdio (stdio)", text)
        self.assertIn("Remove OMP extension ~/old-ext.ts", text)
        self.assertIn("does not unregister", text)
        self.assertIn("Add OMP extension ~/.pi/agent/extensions/rtk.ts", text)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), local)
        self.assertEqual(list(self.root.glob("stack.json.bak.*")), [])
        self.assertEqual(baseline.read_bytes(), baseline_before)
        self.assertFalse(self.mcp_target.exists())

    def test_adoption_backs_up_manifest_and_preserves_custom_entries_without_installing_until_apply(self) -> None:
        installed = self.root / "installed"
        gh_pkg = {
            "name": "GitHub CLI",
            "check": [sys.executable, "-c", "import os, sys; sys.exit(not os.path.isfile(sys.argv[1]))", str(installed)],
            "install": {"default": [[sys.executable, "-c", "import sys; open(sys.argv[1], 'w').close()", str(installed)]]},
        }
        custom_pkg = make_package("MyTool", check=sys.executable)
        skill_added = {
            "source": "owner/added",
            "agent": "universal",
            "skills": ["new-skill"],
            "checkSkills": ["new-skill"],
        }
        custom_skill = {
            "source": "user/custom",
            "agent": "universal",
            "skills": ["custom-skill"],
            "checkSkills": ["custom-skill"],
        }
        local = minimal_manifest(str(self.mcp_target))
        local["packages"] = [custom_pkg]
        local["skills"] = [custom_skill]
        local["mcp"]["servers"] = {"custom-mcp": {"type": "http", "url": "https://custom.example.com/mcp"}}
        local["ompExtensions"] = ["~/custom.ts"]

        example = minimal_manifest(str(self.mcp_target))
        example["packages"] = [gh_pkg]
        example["skills"] = [skill_added]
        example["mcp"]["servers"] = {"context7": {"type": "http", "url": "https://mcp.context7.com/mcp"}}
        example["ompExtensions"] = ["~/.pi/agent/extensions/rtk.ts"]
        self.write_manifests(local, example)

        command = ["--manifest", str(self.path)]
        with (
            mock.patch.object(subprocess, "run", side_effect=AssertionError("adoption must not run installers")),
            mock.patch("builtins.input", return_value="a"),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(cli.main([*command, "recommendations", "apply"]), 0)

        self.assertFalse(installed.exists())
        self.assertFalse(self.mcp_target.exists())
        self.assertFalse((self.state_dir / "state.json").exists())
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(saved["packages"], [custom_pkg, gh_pkg])
        self.assertEqual(saved["skills"], [custom_skill, skill_added])
        self.assertEqual(
            saved["mcp"]["servers"],
            {
                "custom-mcp": {"type": "http", "url": "https://custom.example.com/mcp"},
                "context7": {"type": "http", "url": "https://mcp.context7.com/mcp"},
            },
        )
        self.assertEqual(saved["ompExtensions"], ["~/custom.ts", "~/.pi/agent/extensions/rtk.ts"])

        backups = list(self.root.glob("stack.json.bak.*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(json.loads(backups[0].read_text(encoding="utf-8")), local)
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(backups[0].stat().st_mode), 0o600)
        self.assertEqual(state.managed_recommendations(self.path), [skill_added])
        self.assertEqual(
            state.managed_stack_baseline(self.path),
            {
                "packages": [gh_pkg],
                "mcpServers": {"context7": {"type": "http", "url": "https://mcp.context7.com/mcp"}},
                "ompExtensions": ["~/.pi/agent/extensions/rtk.ts"],
            },
        )

        with mock.patch.object(runtime, "ROOT", self.root), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main([*command, "apply", "--only", "packages", "--only", "mcp"]), 0)
        self.assertTrue(installed.is_file())
        self.assertEqual(json.loads(self.mcp_target.read_text(encoding="utf-8"))["mcpServers"], saved["mcp"]["servers"])
        self.assertEqual(json.loads((self.state_dir / "state.json").read_text(encoding="utf-8"))["lastOperation"], "apply")

    def test_enforced_adoption_updates_modified_packages_without_deleting_custom_items(self) -> None:
        old_rtk = make_package("RTK", check="rtk", install_cmd="unpinned")
        new_rtk = make_package("RTK", check="rtk", minimumVersion="0.43", install_cmd="pinned-v0.50.0")
        old_graphify = make_package(
            "Graphify", check="graphify",
            configure={"default": [["graphify", "install", "--platform", "pi"]]},
        )
        new_graphify = make_package("Graphify", check="graphify")
        custom_pkg = make_package("CustomCli", check="custom")
        custom_mcp = {"type": "http", "url": "https://my.mcp.invalid/mcp"}

        local = minimal_manifest(str(self.mcp_target))
        local["packages"] = [old_rtk, old_graphify, custom_pkg]
        local["mcp"]["servers"] = {"my-mcp": custom_mcp}

        example = minimal_manifest(str(self.mcp_target))
        example["packages"] = [new_rtk, new_graphify]
        self.write_manifests(local, example)

        with (
            mock.patch.object(subprocess, "run", side_effect=AssertionError("adoption must not update packages")),
            mock.patch("builtins.input", return_value="a"),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(cli.main(["--manifest", str(self.path), "recommendations", "apply", "--enforce"]), 0)

        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(saved["packages"], [new_rtk, new_graphify, custom_pkg])
        self.assertEqual(saved["mcp"]["servers"], {"my-mcp": custom_mcp})
        self.assertEqual(state.managed_stack_baseline(self.path)["packages"], [new_rtk, new_graphify])

    def test_review_none_leaves_manifest_untouched_and_each_adopts_only_selected_entries(self) -> None:
        gh_pkg = make_package("GitHub CLI", check="gh")
        mcp_srv = {"type": "http", "url": "https://mcp.context7.com/mcp"}
        local = minimal_manifest(str(self.mcp_target))
        example = minimal_manifest(str(self.mcp_target))
        example["packages"] = [gh_pkg]
        example["mcp"]["servers"] = {"context7": mcp_srv}
        example["ompExtensions"] = ["~/.pi/agent/extensions/rtk.ts"]
        self.write_manifests(local, example)

        command = ["--manifest", str(self.path), "recommendations", "apply"]
        with mock.patch("builtins.input", return_value="n"), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(command), 0)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), local)
        self.assertEqual(list(self.root.glob("stack.json.bak.*")), [])

        with (
            mock.patch.object(subprocess, "run", side_effect=AssertionError("adoption must not run installers")),
            mock.patch("builtins.input", side_effect=["e", "y", "n", "y"]),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(cli.main(command), 0)

        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(saved["packages"], [gh_pkg])
        self.assertEqual(saved["mcp"]["servers"], {})
        self.assertEqual(saved["ompExtensions"], ["~/.pi/agent/extensions/rtk.ts"])
        self.assertEqual(
            state.managed_stack_baseline(self.path),
            {
                "packages": [gh_pkg],
                "mcpServers": {},
                "ompExtensions": ["~/.pi/agent/extensions/rtk.ts"],
            },
        )

    def test_legacy_omp_adoption_upgrades_recipe_without_taking_over_custom_settings(self) -> None:
        baseline = json.loads((ROOT / "stack.example.json").read_text(encoding="utf-8"))
        current = next(pkg for pkg in baseline["packages"] if pkg["name"] == "Oh My Pi")
        legacy = {key: value for key, value in current.items() if key != "minimumVersion"}
        legacy["configure"] = {"default": [["omp", "config", "set", "secrets.enabled", "true"]]}
        local = {**minimal_manifest(), "packages": [legacy]}
        example = {**minimal_manifest(), "packages": [current]}
        example["mcp"]["servers"]["docs"] = {"url": "https://docs.example.com/mcp", "instructions": False}
        self.write_manifests(local, example)
        state.record_initialized_baseline(self.path)
        command = ["--manifest", str(self.path), "recommendations", "apply"]
        with mock.patch("builtins.input", side_effect=["e", "y", "n"]), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(command), 0)
        saved = manifests.load_manifest(self.path)
        self.assertEqual(saved["packages"], [current])
        self.assertEqual(saved["mcp"]["servers"], {})
        self.assertEqual(state.managed_stack_baseline(self.path)["packages"], [current])
        self.assertEqual(json.loads(next(self.root.glob("stack.json.bak.*")).read_bytes()), local)

        self.write_manifests(local, example)
        state.record_initialized_baseline(self.path)
        legacy["configure"]["default"][0][-1] = "off"
        self.write_manifests(local, example)
        with mock.patch("builtins.input", return_value="a"), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.main(command), 0)
        self.assertIn("[DRIFT]", out.getvalue())
        self.assertEqual(manifests.load_manifest(self.path)["packages"], [legacy])

    def test_retired_rtk_can_be_postponed_then_kept_without_rewriting_manifest(self) -> None:
        recipe = json.loads((ROOT / "stack.rtk.json").read_text(encoding="utf-8"))
        example = minimal_manifest()
        local = {**example, "packages": recipe["packages"], "ompExtensions": recipe["ompExtensions"]}
        self.write_manifests(local, example)
        state.record_initialized_baseline(self.path)
        local["ompExtensions"] = [str(self.root / ".pi/agent/extensions/rtk.ts"), "~/personal.ts"]
        self.write_manifests(local, example)
        original = self.path.read_bytes()
        command = ["--manifest", str(self.path), "recommendations", "apply"]
        with contextlib.redirect_stdout(io.StringIO()), mock.patch("builtins.input", side_effect=["e", "n", "n"]):
            self.assertEqual(cli.main(command), 0)
        _, pending, _, _ = recommendations.recommended_stack_plan(local, self.path)
        self.assertEqual([(c["section"], c["kind"]) for c in pending],
                         [("packages", "remove"), ("ompExtensions", "remove")])
        with contextlib.redirect_stdout(io.StringIO()), mock.patch("builtins.input", side_effect=["e", "k", "keep"]):
            self.assertEqual(cli.main(command), 0)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(list(self.root.glob("stack.json.bak.*")), [])
        self.assertEqual(recommendations.recommended_stack_plan(local, self.path, enforce=True)[1:], ([], [], []))

    def test_keep_package_and_accept_extension_removal_preserves_other_selections(self) -> None:
        personal = make_package("Personal")
        retired = make_package("Former default")
        local = {**minimal_manifest(), "packages": [retired, personal],
                 "ompExtensions": ["~/old.ts", "~/personal.ts"]}
        self.write_manifests(local, minimal_manifest())
        state.save_managed_stack_baseline(self.path, {
            "packages": [retired], "ompExtensions": ["~/old.ts"], "mcpServers": {},
        })
        with contextlib.redirect_stdout(io.StringIO()), mock.patch("builtins.input", side_effect=["e", "k", "y"]):
            self.assertEqual(cli.main(["--manifest", str(self.path), "recommendations", "apply"]), 0)
        saved = manifests.load_manifest(self.path)
        self.assertEqual(saved["packages"], [retired, personal])
        self.assertEqual(saved["ompExtensions"], ["~/personal.ts"])
        self.assertEqual(recommendations.recommended_stack_plan(saved, self.path)[1:], ([], [], []))
        self.assertEqual(json.loads(next(self.root.glob("stack.json.bak.*")).read_bytes()), local)

    def test_accept_both_rtk_retirements_and_restore_from_backup(self) -> None:
        recipe = json.loads((ROOT / "stack.rtk.json").read_text(encoding="utf-8"))
        local = minimal_manifest()
        local["packages"] = recipe["packages"] + [make_package("Personal")]
        local["ompExtensions"] = recipe["ompExtensions"] + ["~/personal.ts"]
        self.write_manifests(local, minimal_manifest())
        state.save_managed_stack_baseline(self.path, {
            "packages": recipe["packages"], "ompExtensions": recipe["ompExtensions"], "mcpServers": {},
        })
        with contextlib.redirect_stdout(io.StringIO()), mock.patch("builtins.input", return_value="a"):
            self.assertEqual(cli.main(["--manifest", str(self.path), "recommendations", "apply"]), 0)
        saved = manifests.load_manifest(self.path)
        self.assertEqual(saved["packages"], [make_package("Personal")])
        self.assertEqual(saved["ompExtensions"], ["~/personal.ts"])
        self.path.write_bytes(next(self.root.glob("stack.json.bak.*")).read_bytes())
        restored = manifests.load_manifest(self.path)
        self.assertEqual(restored["packages"], local["packages"])
        self.assertEqual(restored["ompExtensions"], local["ompExtensions"])
        self.assertEqual(recommendations.recommended_stack_plan(restored, self.path)[1:], ([], [], []))

    def test_cli_flag_validation_rejects_invalid_combinations_before_mutation(self) -> None:
        local = minimal_manifest(str(self.mcp_target))
        self.write_manifests(local, local)
        original = self.path.read_bytes()
        for bad_args in (
            ["apply", "--recommended"],
            ["apply", "--recommended-skills"],
            ["apply", "--enforce"],
            ["update", "--recommended"],
            ["update", "--recommended-skills"],
            ["update", "--enforce"],
            ["recommendations", "--dry-run"],
            ["recommendations", "apply", "--dry-run"],
            ["recommendations", "apply", "--update-skills"],
        ):
            errors = io.StringIO()
            with self.subTest(bad_args=bad_args), contextlib.redirect_stderr(errors):
                with self.assertRaises(SystemExit) as ctx:
                    cli.main(["--manifest", str(self.path), *bad_args])
                self.assertEqual(ctx.exception.code, 2)
                self.assertIn("unrecognized arguments", errors.getvalue())
                self.assertEqual(self.path.read_bytes(), original)

    def test_only_unscoped_plans_announce_available_baseline_changes(self) -> None:
        gh_pkg = make_package("GitHub CLI", check="gh")
        local = minimal_manifest(str(self.mcp_target))
        example = minimal_manifest(str(self.mcp_target))
        example["packages"] = [gh_pkg]
        example["skills"] = [{"source": "owner/new", "skills": ["new"]}]
        self.write_manifests(local, example)
        original = self.path.read_bytes()

        for args, notice in (
            (["plan"], True),
            (["plan", "apply"], True),
            (["plan", "update"], True),
            (["plan", "--only", "skills"], False),
            (["apply", "--dry-run"], False),
            (["update", "--dry-run"], False),
            (["apply"], False),
            (["update"], False),
        ):
            output = io.StringIO()
            with (
                self.subTest(args=args),
                mock.patch.object(runtime, "ROOT", self.root),
                mock.patch("builtins.input", side_effect=AssertionError("must not prompt")),
                contextlib.redirect_stdout(output),
            ):
                self.assertEqual(cli.main(["--manifest", str(self.path), *args]), 0)
                for entry in ("GitHub CLI", "owner/new"):
                    self.assertEqual(entry in output.getvalue(), notice, output.getvalue())
                self.assertEqual(self.path.read_bytes(), original)

    def test_mcp_policy_adoption_preserves_private_headers_without_claiming_them(self) -> None:
        old = {"type": "http", "url": "https://docs.example.com/mcp"}
        custom = {**old, "headers": {"X-Api-Key": "${DOCS_API_KEY}"}}
        desired = {**old, "instructions": False}
        local = minimal_manifest(str(self.mcp_target))
        example = minimal_manifest(str(self.mcp_target))
        local["mcp"]["servers"]["docs"] = custom
        example["mcp"]["servers"]["docs"] = desired
        self.write_manifests(local, example)
        state.save_managed_stack_baseline(self.path, {"packages": [], "mcpServers": {"docs": old}, "ompExtensions": []})
        command = ["--manifest", str(self.path), "recommendations"]
        original = self.path.read_bytes()
        for args, answers in (([], []), (["apply"], ["n"])):
            with mock.patch("builtins.input", side_effect=answers), contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(cli.main([*command, *args]), 0)
            self.assertIn("instructions=false", out.getvalue())
            self.assertIn("Preserving personal fields on MCP server docs: headers", out.getvalue())
            self.assertNotIn("DOCS_API_KEY", out.getvalue())
            self.assertNotIn("[DRIFT]", out.getvalue())
            self.assertEqual(self.path.read_bytes(), original)
            self.assertEqual(state.managed_stack_baseline(self.path)["mcpServers"], {"docs": old})
            self.assertFalse(list(self.root.glob("stack.json.bak.*")))

        with mock.patch("builtins.input", side_effect=["e", "y"]), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main([*command, "apply"]), 0)
        self.assertEqual(manifests.load_manifest(self.path)["mcp"]["servers"]["docs"], {**custom, "instructions": False})
        self.assertEqual(state.managed_stack_baseline(self.path)["mcpServers"], {"docs": desired})
        self.assertEqual(next(self.root.glob("stack.json.bak.*")).read_bytes(), original)
        with mock.patch("builtins.input", side_effect=[]), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.main([*command, "apply"]), 0)
        self.assertNotIn("[DRIFT]", out.getvalue())
        self.assertIn("no pending changes", out.getvalue())
        self.assertEqual(len(list(self.root.glob("stack.json.bak.*"))), 1)

        with mock.patch("builtins.input", return_value="a"), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.main([*command, "apply", "--enforce"]), 0)
        self.assertIn("entire MCP entries", out.getvalue())
        self.assertEqual(manifests.load_manifest(self.path)["mcp"]["servers"]["docs"], desired)

    def test_policy_review_blocks_personal_alias_but_not_a_separate_account(self) -> None:
        remote = {"url": "https://docs.example.com/mcp"}
        local = minimal_manifest(str(self.mcp_target))
        example = minimal_manifest(str(self.mcp_target))
        local["mcp"]["servers"] = {
            "docs": {**remote, "timeout": 10},
            "personal": {**remote, "type": "http", "instructions": True},
            "work": {**remote, "headers": {"X-Key": "${WORK_KEY}"}},
        }
        example["mcp"]["servers"] = {name: {**remote, "instructions": False} for name in ("docs", "work")}
        self.write_manifests(local, example)
        old = {"docs": remote, "work": remote}
        state.save_managed_stack_baseline(self.path, {"packages": [], "mcpServers": old, "ompExtensions": []})
        command = ["--manifest", str(self.path), "recommendations"]
        for args in ([], ["apply"]):
            with mock.patch("builtins.input", return_value="a"), contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(cli.main([*command, *args]), 0)
            self.assertIn("docs: conflicting instructions with personal", out.getvalue())
            self.assertNotIn("Update MCP server docs", out.getvalue())
            self.assertIn("Update MCP server work", out.getvalue())
        expected = dict(local["mcp"]["servers"])
        expected["work"] = {**expected["work"], "instructions": False}
        self.assertEqual(manifests.load_manifest(self.path)["mcp"]["servers"], expected)
        self.assertEqual(state.managed_stack_baseline(self.path)["mcpServers"]["docs"], remote)

    def test_partial_alias_selection_fails_before_any_write_in_either_order(self) -> None:
        old = {"command": "docs", "instructions": True}
        local = minimal_manifest(str(self.mcp_target))
        example = minimal_manifest(str(self.mcp_target))
        local["mcp"]["servers"] = dict.fromkeys(("first", "second"), old)
        example["mcp"]["servers"] = dict.fromkeys(("first", "second"), {**old, "instructions": False})
        self.write_manifests(local, example)
        state.record_initialized_baseline(self.path)
        original = self.path.read_bytes()
        history = self.state_dir / "recommended-baseline.json"
        previous = history.read_bytes()
        command = ["--manifest", str(self.path), "recommendations", "apply"]
        for answers in (["e", "y", "n"], ["e", "n", "y"]):
            with (
                mock.patch("builtins.input", side_effect=answers),
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as error,
            ):
                self.assertEqual(cli.main(command), 2)
            self.assertIn("conflicting instructions", error.getvalue())
            self.assertEqual(self.path.read_bytes(), original)
            self.assertEqual(history.read_bytes(), previous)
            self.assertFalse(list(self.root.glob("stack.json.bak.*")))
        with mock.patch("builtins.input", return_value="a"), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(command), 0)
        self.assertEqual(manifests.load_manifest(self.path)["mcp"], example["mcp"])

    def test_matching_moved_destinations_accept_policy_without_replacing_local_transport_or_auth(self) -> None:
        old = {"remote": {"url": "https://old.example.com"}, "process": {"type": "stdio", "command": "old"}}
        remote = {"url": "https://new.example.com"}
        process = {"command": "launcher", "args": ["docs"], "cwd": "project"}
        local = minimal_manifest(str(self.mcp_target))
        local["mcp"]["servers"] = {
            "remote": {**remote, "headers": {"X-Key": "${DOCS_KEY}"}},
            "process": {**process, "type": "stdio", "env": {"TOKEN": "${DOCS_TOKEN}"}},
        }
        example = minimal_manifest(str(self.mcp_target))
        example["mcp"]["servers"] = {
            "remote": {**remote, "type": "http", "instructions": False},
            "process": {**process, "instructions": False},
        }
        self.write_manifests(local, example)
        state.save_managed_stack_baseline(self.path, {"packages": [], "mcpServers": old, "ompExtensions": []})
        with mock.patch("builtins.input", return_value="a"), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.main(["--manifest", str(self.path), "recommendations", "apply"]), 0)
        self.assertNotIn("[DRIFT]", out.getvalue())
        expected = {name: {**server, "instructions": False} for name, server in local["mcp"]["servers"].items()}
        self.assertEqual(manifests.load_manifest(self.path)["mcp"]["servers"], expected)
        self.assertEqual(state.managed_stack_baseline(self.path)["mcpServers"], example["mcp"]["servers"])

    def test_manual_convergence_advances_only_tracked_fields_on_explicit_review(self) -> None:
        remote = {"url": "https://docs.example.com"}
        local = minimal_manifest(str(self.mcp_target))
        example = minimal_manifest(str(self.mcp_target))
        matched = {**remote, "timeout": 20}
        local["mcp"]["servers"] = {"docs": {**matched, "headers": {"X-Key": "${DOCS_KEY}"}}}
        example["mcp"]["servers"] = {"docs": matched}
        self.write_manifests(local, example)
        original = self.path.read_bytes()
        state.save_managed_stack_baseline(self.path, {
            "packages": [], "mcpServers": {"docs": {**remote, "timeout": 10}}, "ompExtensions": [],
        })
        history = self.state_dir / "recommended-baseline.json"
        previous = history.read_bytes()
        command = ["--manifest", str(self.path), "recommendations"]
        with mock.patch("builtins.input", side_effect=[]), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(command), 0)
            self.assertEqual(history.read_bytes(), previous)
            self.assertEqual(cli.main([*command, "apply"]), 0)
            self.assertEqual(state.managed_stack_baseline(self.path)["mcpServers"], {"docs": matched})
            self.assertEqual(self.path.read_bytes(), original)
            self.assertFalse(list(self.root.glob("stack.json.bak.*")))
        example["mcp"]["servers"]["docs"] = {**remote, "timeout": 30}
        self.example_path.write_text(json.dumps(example), encoding="utf-8")
        with mock.patch("builtins.input", return_value="a"), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main([*command, "apply"]), 0)
        self.assertEqual(manifests.load_manifest(self.path)["mcp"]["servers"]["docs"],
                         {**local["mcp"]["servers"]["docs"], "timeout": 30})

    def test_plan_and_review_annotate_only_policy_deltas(self) -> None:
        old = {"docs": {"command": "docs", "timeout": 10}, "other": {"command": "other", "instructions": False}}
        local = minimal_manifest(str(self.mcp_target))
        local["mcp"]["servers"] = {**old, "docs": {**old["docs"], "instructions": True}}
        example = minimal_manifest(str(self.mcp_target))
        example["mcp"]["servers"] = {
            "docs": {"command": "docs", "timeout": 30, "instructions": False},
            "other": {"command": "other"},
        }
        self.write_manifests(local, example)
        state.save_managed_stack_baseline(self.path, {"packages": [], "mcpServers": old, "ompExtensions": []})
        self.mcp_target.parent.mkdir(parents=True)
        installed = {**local["mcp"]["servers"], "docs": {"command": "docs", "instructions": True, "timeout": 5}}
        self.mcp_target.write_text(json.dumps({"mcpServers": installed}), encoding="utf-8")
        for action in ("recommendations", "plan"):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(cli.main(["--manifest", str(self.path), action]), 0)
            self.assertIn("Update MCP server docs (stdio)", out.getvalue())
            self.assertIn("docs (instructions): unresolved conflict", out.getvalue())
            self.assertIn("other (stdio) (instructions removed from manifest", out.getvalue())
            self.assertNotIn("instructions=true", out.getvalue())
            self.assertNotIn("instructions=false", out.getvalue())

    def test_mcp_conflicts_survive_adopting_independent_fields(self) -> None:
        old = {"command": "docs", "timeout": 10, "enabled": True}
        custom = {**old, "env": {"TOKEN": "${DOCS_TOKEN}"}, "instructions": True}
        desired = {"command": "docs", "timeout": 30, "instructions": False}
        local = minimal_manifest(str(self.mcp_target))
        example = minimal_manifest(str(self.mcp_target))
        local["mcp"]["servers"]["docs"] = custom
        example["mcp"]["servers"]["docs"] = desired
        self.write_manifests(local, example)
        state.save_managed_stack_baseline(self.path, {"packages": [], "mcpServers": {"docs": old}, "ompExtensions": []})
        command = ["--manifest", str(self.path), "recommendations"]
        with mock.patch("builtins.input", return_value="a"), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.main([*command, "apply"]), 0)
        self.assertIn("docs (instructions): unresolved conflict", out.getvalue())
        self.assertNotIn("DOCS_TOKEN", out.getvalue())
        expected = {"command": "docs", "timeout": 30}
        self.assertEqual(state.managed_stack_baseline(self.path)["mcpServers"]["docs"], expected)
        self.assertEqual(manifests.load_manifest(self.path)["mcp"]["servers"]["docs"],
                         {**expected, "env": custom["env"], "instructions": True})
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.main(command), 0)
        self.assertIn("unresolved conflict", out.getvalue())
        self.assertNotIn("[OK] Recommended baseline", out.getvalue())
        self.assertNotIn("Update MCP server", out.getvalue())

    def test_mcp_field_merge_requires_known_unchanged_destination(self) -> None:
        remote = {"url": "https://docs.example.com"}
        other = {"url": "https://other.example.com"}
        process = {"command": "runner", "args": ["docs"], "cwd": "one"}
        for old, local_server, desired in (
            (None, {**remote, "timeout": 10}, remote),
            (remote, other, remote),
            (remote, {**remote, "headers": {"X-Key": "${API_KEY}"}}, other),
            (remote, {**remote, "timeout": 10}, {**remote, "type": "sse"}),
            (process, {**process, "command": "custom"}, process),
            (process, {**process, "args": ["other"]}, process),
            (process, {**process, "cwd": "two"}, process),
        ):
            with self.subTest(old=old, local=local_server):
                local = minimal_manifest(str(self.mcp_target))
                example = minimal_manifest(str(self.mcp_target))
                local["mcp"]["servers"]["docs"] = local_server
                example["mcp"]["servers"]["docs"] = {**desired, "instructions": False}
                self.write_manifests(local, example)
                original = self.path.read_bytes()
                state.save_managed_stack_baseline(self.path, {
                    "packages": [], "mcpServers": {"docs": old} if old else {}, "ompExtensions": [],
                })
                with mock.patch("builtins.input", side_effect=[]), contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(cli.main(["--manifest", str(self.path), "recommendations", "apply"]), 0)
                self.assertIn("unresolved conflict", out.getvalue())
                self.assertEqual(self.path.read_bytes(), original)

    def test_partial_guidance_migration_preserves_alias_and_recovers_after_install_failure(self) -> None:
        previous = {"source": "owner/guides", "skills": ["legacy"], "checkSkills": ["legacy"]}
        replacement = {"source": "owner/guides", "skills": ["alpha"], "checkSkills": ["alpha"]}
        providers = {name: {"url": f"https://{name}.example.com/mcp"} for name in ("catalog", "manual", "team")}
        custom = {**providers["team"], "timeout": 45, "instructions": True}
        local = minimal_manifest(str(self.mcp_target))
        local["skills"] = [previous]
        local["mcp"]["servers"] = {**providers, "team": custom}
        example = minimal_manifest(str(self.mcp_target))
        example["skills"] = [replacement]
        policies = {name: {**server, "instructions": False} for name, server in providers.items()}
        example["mcp"]["servers"] = policies
        self.write_manifests(local, example)
        state.save_managed_recommendations(self.path, [previous])
        state.save_managed_stack_baseline(self.path, {"packages": [], "mcpServers": providers, "ompExtensions": []})

        legacy = self.root / ".agents" / "skills" / "legacy"
        legacy.mkdir(parents=True)
        (legacy / "SKILL.md").write_text("# Legacy\n", encoding="utf-8")
        alias = {**providers["catalog"], "headers": {"X-Api-Key": "CATALOG_API_KEY"}}
        installed = {"mcpServers": {"account": alias, "manual": providers["manual"], "team": custom}}
        self.mcp_target.parent.mkdir(parents=True)
        self.mcp_target.write_text(json.dumps(installed), encoding="utf-8")
        command = ["--manifest", str(self.path)]
        review = [*command, "recommendations", "apply"]

        # Accept just the first policy. Declining the skill must not retire its installed copy.
        with (
            mock.patch("builtins.input", side_effect=["e", "n", "y", "n"]),
            mock.patch.object(subprocess, "run", side_effect=AssertionError("unexpected installer")),
            contextlib.redirect_stdout(io.StringIO()) as proposal,
        ):
            self.assertEqual(cli.main(review), 0)
        self.assertIn("after: alpha", proposal.getvalue())
        partial = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(partial["skills"], [previous])
        self.assertEqual(partial["mcp"]["servers"], {**local["mcp"]["servers"], "catalog": policies["catalog"]})
        self.assertTrue((legacy / "SKILL.md").is_file())

        record = {"name": "legacy", "source": "owner/guides", "scope": "global", "path": str(legacy), "agents": []}
        with (
            mock.patch("builtins.input", return_value="a"),
            mock.patch("dotai_app.skills.skill_runtime_error", return_value=None),
            mock.patch.object(runtime.Runner, "output", side_effect=[json.dumps([record]), "[]"]),
            mock.patch.object(subprocess, "run", side_effect=AssertionError("adoption must not install")),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(cli.main(review), 0)
        self.assertFalse(legacy.exists())
        self.assertEqual(json.loads(self.mcp_target.read_text(encoding="utf-8")), installed)
        adopted = self.path.read_bytes()
        self.assertEqual(json.loads(adopted)["skills"], [replacement])
        self.assertEqual(json.loads(adopted)["mcp"]["servers"], {**policies, "team": custom})

        with (
            mock.patch("dotai_app.skills.skill_runtime_error", return_value=None),
            mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "", "fetch failed")),
            contextlib.redirect_stdout(io.StringIO()) as failed,
        ):
            self.assertEqual(cli.main([*command, "apply"]), 1)
        self.assertIn("MCP server instructions", failed.getvalue())
        self.assertIn("replacement guidance", failed.getvalue())
        self.assertIn("apply --only skills", failed.getvalue())
        self.assertNotIn("CATALOG_API_KEY", failed.getvalue())
        self.assertFalse((self.state_dir / "state.json").exists())
        self.assertEqual(state.managed_recommendations(self.path), [replacement])
        self.assertEqual(json.loads(self.mcp_target.read_bytes())["mcpServers"], {
            "account": {**alias, "instructions": False}, "manual": policies["manual"], "team": custom,
        })

        def install(argv, **kwargs):
            name = argv[argv.index("--skill") + 1]
            folder = legacy.parent / name
            folder.mkdir()
            (folder / "SKILL.md").write_bytes(b"# Alpha\n")
            lock = self.root / "xdg" / "skills" / ".skill-lock.json"
            lock.parent.mkdir(parents=True)
            lock.write_text(json.dumps({"version": 3, "skills": {name: {
                "source": "owner/guides", "sourceType": "github", "sourceUrl": "https://github.com/owner/guides.git",
                "skillPath": f"skills/{name}/SKILL.md", "skillFolderHash": "0ae35bdd602b22221c7503baa29f72fd9f115298",
            }}}), encoding="utf-8")
            return subprocess.CompletedProcess(argv, 0, "", "")

        with (
            mock.patch("dotai_app.skills.skill_runtime_error", return_value=None),
            mock.patch.object(subprocess, "run", side_effect=install),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(cli.main([*command, "apply", "--only", "skills"]), 0)
        self.assertTrue((legacy.parent / "alpha" / "SKILL.md").is_file())
        with (
            mock.patch.object(subprocess, "run", side_effect=AssertionError("unexpected reinstall")),
            contextlib.redirect_stdout(io.StringIO()) as repeated,
        ):
            self.assertEqual(cli.main([*command, "apply"]), 0)
            self.assertEqual(cli.main([*command, "status", "--only", "skills", "--only", "mcp"]), 0)
        self.assertNotIn("replacement guidance", repeated.getvalue())
        self.assertEqual(self.path.read_bytes(), adopted)
        backups = self.mcp_target.parent.glob("mcp.json.bak.*")
        self.assertEqual([json.loads(path.read_bytes()) for path in backups], [installed])

    def test_skill_failure_warns_only_for_successfully_reconciled_instruction_opt_outs(self) -> None:
        local = minimal_manifest(str(self.mcp_target))
        local["skills"] = [{"source": "owner/guides", "skills": ["alpha"]}]
        local["mcp"]["servers"] = {
            "default": {"url": "https://default.example.com"},
            "enabled": {"url": "https://enabled.example.com", "instructions": True},
            "blocked": {"url": "https://blocked.example.com", "instructions": False},
            "quiet": {"url": "https://quiet.example.com", "instructions": False},
        }
        self.write_manifests(local, local)
        self.mcp_target.parent.mkdir(parents=True)
        self.mcp_target.write_text('{"disabledServers": ["blocked"]}', encoding="utf-8")
        for server in ("default", "enabled", "blocked", "quiet"):
            with (
                self.subTest(server=server),
                mock.patch("dotai_app.skills.skill_runtime_error", return_value="missing installer"),
                contextlib.redirect_stdout(io.StringIO()) as report,
            ):
                self.assertEqual(cli.main([
                    "--manifest", str(self.path), "update", "--target", "owner/guides", "--target", server,
                ]), 1)
                self.assertEqual("replacement guidance" in report.getvalue(), server == "quiet")

    def test_retired_skill_failure_during_stack_review_restores_manifest_and_preserves_state(self) -> None:
        retired_skill = {
            "source": "owner/retired",
            "agent": "universal",
            "skills": ["old-skill"],
            "checkSkills": ["old-skill"],
        }
        gh_pkg = make_package("GitHub CLI", check="gh")
        local = minimal_manifest(str(self.mcp_target))
        local["skills"] = [retired_skill]
        example = minimal_manifest(str(self.mcp_target))
        example["packages"] = [gh_pkg]
        self.write_manifests(local, example)
        state.save_managed_recommendations(self.path, [retired_skill])
        state.save_managed_stack_baseline(self.path, {"packages": [], "mcpServers": {}, "ompExtensions": []})
        manifest_before = self.path.read_bytes()

        with (
            mock.patch("dotai_app.skills.skill_runtime_error", return_value=None),
            mock.patch.object(runtime.Runner, "output", return_value="not-json"),
            mock.patch("builtins.input", return_value="a"),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            rc = cli.main(["--manifest", str(self.path), "recommendations", "apply"])

        self.assertEqual(rc, 1)
        self.assertEqual(self.path.read_bytes(), manifest_before)
        self.assertEqual(state.managed_recommendations(self.path), [retired_skill])
        self.assertEqual(
            state.managed_stack_baseline(self.path),
            {"packages": [], "mcpServers": {}, "ompExtensions": []},
        )

    def test_omp_extensions_match_semantic_expanded_or_backslash_paths_without_duplicates(self) -> None:
        expanded_rtk = str((self.root / ".pi" / "agent" / "extensions" / "rtk.ts").resolve())
        local = minimal_manifest(str(self.mcp_target))
        local["ompExtensions"] = [expanded_rtk]
        example = minimal_manifest(str(self.mcp_target))
        example["ompExtensions"] = ["~/.pi/agent/extensions/rtk.ts"]
        self.write_manifests(local, example)

        baseline, changes, conflicts, _ = recommendations.recommended_stack_plan(local, self.path)
        self.assertEqual(changes, [])
        self.assertEqual(conflicts, [])
        self.assertEqual(baseline["ompExtensions"], ["~/.pi/agent/extensions/rtk.ts"])

    def test_initialized_manifest_owns_example_baseline_before_any_successful_run(self) -> None:
        # A failed first apply must not turn later example recipe changes into DRIFT.
        old_graphify = make_package("Graphify", check="graphify", install_cmd="uv tool install graphifyy")
        new_graphify = make_package("Graphify", check="graphify", install_cmd="uv tool install --python 3.13 graphifyy")
        skill = {"source": "owner/skills", "agent": "pi", "skills": ["one"]}
        example = minimal_manifest(str(self.mcp_target))
        example["packages"] = [old_graphify]
        example["skills"] = [skill]
        self.example_path.write_text(json.dumps(example, indent=2) + "\n", encoding="utf-8")
        with mock.patch.object(manifests, "DEFAULT_MANIFEST", self.path), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["--manifest", str(self.path), "validate"]), 0)

        example["packages"] = [new_graphify]
        self.example_path.write_text(json.dumps(example, indent=2) + "\n", encoding="utf-8")
        _, changes, conflicts, _ = recommendations.recommended_stack_plan(manifests.load_manifest(self.path), self.path)
        self.assertEqual(conflicts, [])
        self.assertEqual([(change["section"], change["id"], change["kind"]) for change in changes], [("packages", "Graphify", "update")])


if __name__ == "__main__":
    unittest.main()
