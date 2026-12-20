from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from dotai_app import health, packages, reconcile, runtime, terminal


class RuntimeCoverageTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name).resolve()
        environment = os.environ.copy()
        for key in ("DOTAI_PLATFORM", "LOCALAPPDATA", "APPDATA", "SCOOP"):
            environment.pop(key, None)
        environment.update({
            "HOME": str(self.home), "USERPROFILE": str(self.home),
            "DOTAI_HOME": str(self.home), "DOTAI_STATE_DIR": str(self.home / "state"),
            "XDG_STATE_HOME": str(self.home / "xdg"), "GH_HOST": "github.com",
            "NO_COLOR": "1",
        })
        patch = mock.patch.dict(os.environ, environment, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        color = mock.patch.object(terminal, "_COLOR_ENABLED", False)
        color.start()
        self.addCleanup(color.stop)
        self.platform = "windows" if os.name == "nt" else "linux"

    def python(self, code: str) -> list[str]:
        return [sys.executable, "-c", code]

    def marker_command(self, path: Path, value: str) -> list[str]:
        return self.python(f"from pathlib import Path; Path({str(path)!r}).write_text({value!r}, encoding='utf-8')")

    def manifest(self, package: dict) -> dict:
        return {
            "version": 1, "packages": [package], "skills": [], "marketplaces": [],
            "plugins": [], "ompExtensions": [],
            "mcp": {"target": str(self.home / "mcp.json"), "servers": {}},
        }

    def test_nonzero_capture_reports_both_streams_and_only_required_failures(self) -> None:
        command = self.python("import sys; print('stdout-detail'); print('stderr-detail', file=sys.stderr); sys.exit(7)")
        for required in (False, True):
            with self.subTest(required=required):
                runner = runtime.Runner(self.platform)
                report = io.StringIO()
                with contextlib.redirect_stdout(report):
                    result = runner.run(command, "failing tool", capture=True, required=required)
                self.assertEqual(result.returncode, 7)
                self.assertIn("stdout-detail", result.stdout)
                self.assertIn("stderr-detail", result.stderr)
                self.assertNotIn("stderr-detail", result.stdout)
                self.assertIn("stderr-detail", report.getvalue())
                self.assertEqual(len(runner.failures), int(required))
                if required:
                    self.assertIn("exit 7", runner.failures[0])
                    self.assertIn("stderr-detail", runner.failures[0])

    def test_nonexistent_executable_records_only_required_failure(self) -> None:
        command = [str(self.home / "nonexistent-executable")]
        for required in (False, True):
            with self.subTest(required=required):
                runner = runtime.Runner(self.platform)
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertIsNone(runner.run(command, "missing tool", required=required))
                self.assertEqual(len(runner.failures), int(required))
                self.assertFalse(runner.succeeds(command))
                self.assertEqual(runner.output(command), "")

    def test_probes_reject_nonzero_stdout_and_output_excludes_stderr(self) -> None:
        runner = runtime.Runner(self.platform)
        failed = self.python("import sys; print('not-valid-data'); sys.exit(3)")
        self.assertFalse(runner.succeeds(failed))
        self.assertEqual(runner.output(failed), "")
        self.assertEqual(runner.output(self.python("import sys; print('valid-data'); print('warning', file=sys.stderr)")), "valid-data")
        self.assertTrue(runner.succeeds(self.python("pass")))
        self.assertEqual(runner.failures, [])

    def test_verbose_capture_reveals_output_without_failure(self) -> None:
        for verbose in (False, True):
            with self.subTest(verbose=verbose):
                runner = runtime.Runner(self.platform, verbose=verbose)
                report = io.StringIO()
                # Keep the payload out of the displayed command so its presence proves output rendering.
                script = self.home / "output.py"
                script.write_text("print('captured-' + 'payload')\n", encoding="utf-8")
                with contextlib.redirect_stdout(report):
                    result = runner.run([sys.executable, str(script)], "output tool", capture=True)
                self.assertEqual(result.stdout.strip(), "captured-payload")
                self.assertEqual("captured-payload" in report.getvalue(), verbose)
                self.assertEqual(runner.failures, [])

    def test_dry_run_does_not_execute_or_record_nonexistent_command(self) -> None:
        marker = self.home / "dry-marker"
        runner = runtime.Runner(self.platform, dry_run=True)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertIsNone(runner.run(self.marker_command(marker, "changed"), "mutation"))
            self.assertIsNone(runner.run([str(self.home / "missing")], "missing"))
        self.assertFalse(marker.exists())
        self.assertEqual(runner.failures, [])

    @unittest.skipIf(os.name == "nt", "POSIX /bin/sh execution requires a POSIX host")
    def test_posix_shell_string_expands_environment_and_sequences_commands(self) -> None:
        marker = self.home / "shell marker"
        runner = runtime.Runner("linux")
        runner.env["DOTAI_MARKER_VALUE"] = "value with spaces"
        command = f'printf "%s" "$DOTAI_MARKER_VALUE" > {shlex.quote(str(marker))}; printf shell-output'
        with contextlib.redirect_stdout(io.StringIO()):
            result = runner.run(command, "shell marker", capture=True)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "shell-output")
        self.assertEqual(marker.read_text(encoding="utf-8"), "value with spaces")
        self.assertEqual(runner.failures, [])

    @unittest.skipUnless(os.name == "nt", "Real PowerShell and registry PATH require native Windows")
    def test_native_windows_shell_marker_preserves_inherited_path_after_refresh(self) -> None:
        marker = self.home / "powershell marker"
        runner = runtime.Runner("windows")
        inherited = str(self.home / "inherited-path-entry")
        runner.env["PATH"] = inherited + os.pathsep + runner.env["PATH"]
        runner.env["DOTAI_MARKER_VALUE"] = "native-value"
        escaped = str(marker).replace("'", "''")
        with contextlib.redirect_stdout(io.StringIO()):
            result = runner.run(f"[IO.File]::WriteAllText('{escaped}', $env:DOTAI_MARKER_VALUE); Write-Output 'native-output'", "native shell", capture=True)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(marker.read_text(encoding="utf-8"), "native-value")
        self.assertIn("native-output", result.stdout)
        self.assertIn(inherited, runner.env["PATH"].split(os.pathsep))
        registry = subprocess.run([
            "powershell.exe", "-NoProfile", "-Command",
            "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false); "
            "[Environment]::GetEnvironmentVariable('Path','Machine')+';'+[Environment]::GetEnvironmentVariable('Path','User')",
        ], encoding="utf-8", errors="replace", stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=False)
        self.assertEqual(registry.returncode, 0)
        self.assertTrue(runner.env["PATH"].startswith(registry.stdout.strip() + os.pathsep))
        child_path = runner.output(self.python("import os; print(os.environ['PATH'])"))
        self.assertEqual(child_path, runner.env["PATH"])
        self.assertEqual(runner.failures, [])

    def test_windows_path_refresh_reaches_real_child_and_preserves_inherited_path(self) -> None:
        runner = runtime.Runner("windows")
        original_path = runner.env["PATH"]
        new_path = str(self.home / "new-shims")
        real_run = subprocess.run

        def windows_boundary(command, **kwargs):
            if command[0] == "powershell.exe":
                return subprocess.CompletedProcess(command, 0, new_path + "\n")
            return real_run(command, **kwargs)

        with mock.patch.object(runtime.subprocess, "run", side_effect=windows_boundary), contextlib.redirect_stdout(io.StringIO()):
            result = runner.run(self.python("print('installed')"), "synthetic installer", capture=True)
            child_path = runner.output(self.python("import os; print(os.environ['PATH'])"))
        self.assertEqual(result.stdout.strip(), "installed")
        self.assertEqual(child_path, new_path + os.pathsep + original_path)
        self.assertEqual(runner.failures, [])

    def test_repeated_windows_refresh_keeps_registry_paths_once(self) -> None:
        runner = runtime.Runner("windows")
        inherited = str(self.home / "inherited")
        shared = str(self.home / "shared")
        installed = str(self.home / "new-shims")
        runner.env["PATH"] = os.pathsep.join([inherited, shared])
        registry_path = os.pathsep.join([shared, installed])
        expected = os.pathsep.join([shared, installed, inherited])
        real_run = subprocess.run

        def windows_boundary(command, **kwargs):
            if command[0] == "powershell.exe":
                return subprocess.CompletedProcess(command, 0, registry_path + "\n")
            return real_run(command, **kwargs)

        with mock.patch.object(runtime.subprocess, "run", side_effect=windows_boundary), contextlib.redirect_stdout(io.StringIO()):
            for _ in range(3):
                result = runner.run(self.python("print('refreshed')"), "refresh", capture=True)
                self.assertEqual(result.returncode, 0)
                self.assertEqual(runner.output(self.python("import os; print(os.environ['PATH'])")), expected)
        self.assertEqual(runner.failures, [])

    def test_windows_refresh_failure_does_not_break_successful_command(self) -> None:
        for outcome in (OSError("PowerShell unavailable"), (1, "bad-path"), (0, " \n")):
            with self.subTest(outcome=outcome):
                runner = runtime.Runner("windows")
                original_path = runner.env["PATH"]
                real_run = subprocess.run

                def windows_boundary(command, **kwargs):
                    if command[0] == "powershell.exe":
                        if isinstance(outcome, OSError):
                            raise outcome
                        return subprocess.CompletedProcess(command, *outcome)
                    return real_run(command, **kwargs)

                with mock.patch.object(runtime.subprocess, "run", side_effect=windows_boundary), contextlib.redirect_stdout(io.StringIO()):
                    result = runner.run(self.python("print('success')"), "tool", capture=True)
                self.assertEqual(result.returncode, 0)
                self.assertEqual(runner.env["PATH"], original_path)
                self.assertEqual(runner.failures, [])

    def test_platform_detection_precedence_uses_controlled_os_sources(self) -> None:
        # Simultaneous lower-priority sources make ordering errors observable.
        cases = [
            ("custom", "nt", "darwin", "Microsoft", True, "Ubuntu", "custom"),
            (None, "nt", "darwin", "Microsoft", True, "Ubuntu", "windows"),
            (None, "posix", "darwin", "Microsoft", True, "Ubuntu", "macos"),
            (None, "posix", "linux", "MICROSOFT WSL", True, "Ubuntu", "wsl"),
            (None, "posix", "linux", "Linux", True, "Ubuntu", "arch"),
            (None, "posix", "linux", "Linux", False, 'ID="Ubuntu"', "ubuntu"),
            (None, "posix", "linux", None, False, "ID=debian", "ubuntu"),
            (None, "posix", "linux", "Linux", False, "ID=fedora", "linux"),
            (None, "posix", "linux", None, False, None, "linux"),
        ]
        for override, os_name, system, proc, arch, release, expected in cases:
            with self.subTest(expected=expected, release=release):
                sources = self.home / "sources"
                sources.mkdir(exist_ok=True)
                mapping = {name: sources / filename for name, filename in (
                    ("/proc/version", "version"), ("/etc/arch-release", "arch"), ("/etc/os-release", "release"),
                )}
                for path, content in ((mapping["/proc/version"], proc), (mapping["/etc/arch-release"], "" if arch else None), (mapping["/etc/os-release"], release)):
                    if content is None:
                        path.unlink(missing_ok=True)
                    else:
                        path.write_text(content, encoding="utf-8")
                environment = dict(os.environ)
                if override:
                    environment["DOTAI_PLATFORM"] = override
                with mock.patch.object(runtime, "os", SimpleNamespace(name=os_name, environ=environment)), mock.patch.object(runtime.sys, "platform", system), mock.patch.object(runtime, "Path", side_effect=lambda value: mapping[value]):
                    self.assertEqual(runtime.detect_platform(), expected)

    def test_state_directory_override_and_native_family_fallbacks(self) -> None:
        cases = [
            ("nt", {"DOTAI_STATE_DIR": str(self.home / "override"), "LOCALAPPDATA": str(self.home / "local")}, self.home / "override"),
            ("posix", {"DOTAI_STATE_DIR": str(self.home / "override"), "XDG_STATE_HOME": str(self.home / "xdg")}, self.home / "override"),
            ("nt", {"LOCALAPPDATA": str(self.home / "local")}, self.home / "local" / "DotAi"),
            ("nt", {}, self.home / "AppData" / "Local" / "DotAi"),
            ("posix", {"XDG_STATE_HOME": str(self.home / "xdg")}, self.home / "xdg" / "dotai"),
            ("posix", {}, self.home / ".local" / "state" / "dotai"),
        ]
        for os_name, values, expected in cases:
            with self.subTest(os_name=os_name, values=values):
                environment = {"DOTAI_HOME": str(self.home), **values}
                with mock.patch.object(runtime, "os", SimpleNamespace(name=os_name, environ=environment)):
                    self.assertEqual(runtime.state_dir(), expected)

    def test_platform_selection_executes_most_specific_available_command(self) -> None:
        marker = self.home / "selected"
        commands = {key: self.marker_command(marker, key) for key in ("wsl", "ubuntu", "arch", "macos", "unix", "linux", "windows", "custom", "default")}
        cases = [
            ("wsl", ("wsl", "ubuntu", "linux", "default")),
            ("ubuntu", ("ubuntu", "linux", "default")),
            ("arch", ("arch", "linux", "default")),
            ("macos", ("macos", "unix", "default")),
            ("windows", ("windows", "default")),
            ("linux", ("linux", "default")),
            ("custom", ("custom", "default")),
        ]
        runner = runtime.Runner(self.platform)
        for platform, precedence in cases:
            available = dict(commands)
            for expected in precedence:
                with self.subTest(platform=platform, expected=expected):
                    with contextlib.redirect_stdout(io.StringIO()):
                        result = runner.run(runtime.selected(available, platform), "selected", capture=True)
                    self.assertEqual(result.returncode, 0)
                    self.assertEqual(marker.read_text(encoding="utf-8"), expected)
                    available.pop(expected)
            self.assertEqual(runtime.selected(available, platform), [])
        self.assertEqual(runtime.selected({"linux": [], "default": ["not-used"]}, "linux"), [])

    def test_invalid_step_records_failure_without_skipping_later_valid_step(self) -> None:
        marker = self.home / "valid-step"
        runner = runtime.Runner(self.platform)
        with contextlib.redirect_stdout(io.StringIO()):
            runtime.run_steps([{"not": "command"}, self.marker_command(marker, "ran")], runner, "steps")
        self.assertEqual(marker.read_text(encoding="utf-8"), "ran")
        self.assertEqual(len(runner.failures), 1)

    def test_package_version_failures_are_unhealthy_with_useful_reports(self) -> None:
        cases = [
            (self.python("print('tool 1.9.9')"), "tool 1.9.9"),
            (self.python("print('version unknown')"), "version unknown"),
            (self.python("import sys; print('tool 9.0.0'); sys.exit(4)"), "tool 9.0.0"),
            ([str(self.home / "missing-version-tool")], "not found"),
            ([], "not found"),
        ]
        runner = runtime.Runner(self.platform)
        for command, report in cases:
            with self.subTest(report=report, command=command):
                package = {"name": "tool", "check": command, "minimumVersion": "2.0"}
                self.assertEqual(packages.package_version_check(package, runner, command), (False, report))
                self.assertFalse(packages.package_check(package, runner))
        self.assertEqual(runner.failures, [])

    def test_package_version_probes_decode_both_streams_without_tracebacks(self) -> None:
        cases = [
            (b"tool \xc3\xa9 2.1.0\n", b"", True, "tool é 2.1.0"),
            (b"", b"tool \xc3\xa9 2.1.0\n", True, "tool é 2.1.0"),
            (b"checking installation\n", b"tool 2.1.0\n", True, "tool 2.1.0"),
            (b"\xff", b"tool 2.1.0\n", False, None),
            (b"tool 2.1.0\n", b"\xff", False, None),
            (b"tool 2.1.0\xff", b"", False, None),
            (b"", b"tool 2.1.0\xff", False, None),
        ]
        # Capture outside the probing process: Windows reader-thread failures
        # can escape the caller's exception handler onto inherited stderr.
        probe = (
            "import json, sys; from dotai_app import packages, runtime; "
            "command = [sys.executable, '-c', sys.argv[1]]; "
            "package = dict(check=command, minimumVersion='2.0'); "
            "runner = runtime.Runner(sys.argv[2]); "
            "print(json.dumps(packages.package_version_check(package, runner, command)))"
        )
        for utf8_mode in ("0", "1"):
            environment = dict(
                os.environ, PYTHONUTF8=utf8_mode, PYTHONCOERCECLOCALE="0", LC_ALL="C",
                PYTHONDONTWRITEBYTECODE="1",
            )
            for stdout, stderr, healthy, report in cases:
                with self.subTest(utf8_mode=utf8_mode, stdout=stdout, stderr=stderr):
                    command = (
                        f"import sys; sys.stdout.buffer.write({stdout!r}); "
                        f"sys.stderr.buffer.write({stderr!r})"
                    )
                    result = subprocess.run(
                        self.python(probe) + [command, self.platform], cwd=ROOT,
                        env=environment, capture_output=True, timeout=30,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stderr, b"")
                    actual_healthy, actual_report = json.loads(result.stdout)
                    self.assertEqual(actual_healthy, healthy, actual_report)
                    if report is not None:
                        self.assertEqual(actual_report, report)

    def test_reconciliation_failure_never_overwrites_previous_success_state(self) -> None:
        for failure in ("nonzero", "missing", "verification", "unsupported"):
            with self.subTest(failure=failure):
                state_dir = self.home / "state"
                state_dir.mkdir(exist_ok=True)
                saved = state_dir / "state.json"
                saved.write_text('{"lastSuccess":"previous"}\n', encoding="utf-8")
                marker = self.home / failure
                package = {"name": "synthetic", "check": self.python("import sys; sys.exit(1)"), "install": {"default": [self.marker_command(marker, "installed")]}}
                if failure == "nonzero":
                    package["install"]["default"] = [self.python("import sys; sys.exit(8)")]
                elif failure == "missing":
                    package["install"]["default"] = [[str(self.home / "missing-installer")]]
                elif failure == "unsupported":
                    package["install"] = {"linux" if self.platform == "windows" else "windows": [self.marker_command(marker, "wrong")]}
                manifest = self.manifest(package)
                path = self.home / "synthetic.json"
                path.write_text(json.dumps(manifest), encoding="utf-8")
                runner = runtime.Runner(self.platform)
                with contextlib.redirect_stdout(io.StringIO()):
                    result = reconcile.reconcile(manifest, path, runner, "update")
                self.assertEqual(result, 1)
                self.assertTrue(any("synthetic" in item for item in runner.failures))
                self.assertEqual(saved.read_text(encoding="utf-8"), '{"lastSuccess":"previous"}\n')
                self.assertFalse((state_dir / "recommended-skills.json").exists())
                self.assertEqual(marker.exists(), failure == "verification")

    def test_install_skip_and_unmanaged_update_still_configure_and_verify(self) -> None:
        for mode in ("install", "update"):
            with self.subTest(mode=mode):
                install_marker = self.home / (mode + "-install")
                configured = self.home / (mode + "-configured")
                package = {"name": "present", "check": self.python("pass"), "install": {"default": [self.marker_command(install_marker, "unexpected")]}, "update": {}, "configure": {"default": [self.marker_command(configured, "configured")]}}
                runner = runtime.Runner(self.platform)
                with contextlib.redirect_stdout(io.StringIO()):
                    packages.reconcile_packages(self.manifest(package), runner, mode)
                self.assertFalse(install_marker.exists())
                self.assertEqual(configured.read_text(encoding="utf-8"), "configured")
                self.assertEqual(runner.failures, [])

    def test_outdated_or_unparseable_present_package_uses_update_then_verifies(self) -> None:
        for initial in ("tool 1.0.0", "unknown"):
            with self.subTest(initial=initial):
                version_file = self.home / "version.txt"
                version_file.write_text(initial, encoding="utf-8")
                unexpected = self.home / "install"
                check = self.python(f"from pathlib import Path; print(Path({str(version_file)!r}).read_text(encoding='utf-8'))")
                package = {"name": "tool", "minimumVersion": "2.0", "check": check, "install": {"default": [self.marker_command(unexpected, "wrong")]}, "update": {"default": [self.marker_command(version_file, "tool 2.0.0")]}}
                runner = runtime.Runner(self.platform)
                with contextlib.redirect_stdout(io.StringIO()):
                    packages.reconcile_packages(self.manifest(package), runner, "install")
                self.assertEqual(version_file.read_text(encoding="utf-8"), "tool 2.0.0")
                self.assertFalse(unexpected.exists())
                self.assertEqual(runner.failures, [])

    def test_missing_package_install_makes_verification_healthy(self) -> None:
        marker = self.home / "installed"
        check = self.python(f"from pathlib import Path; import sys; sys.exit(0 if Path({str(marker)!r}).exists() else 1)")
        package = {"name": "missing", "check": check, "install": {"default": [self.marker_command(marker, "installed")]}}
        runner = runtime.Runner(self.platform)
        with contextlib.redirect_stdout(io.StringIO()):
            packages.reconcile_packages(self.manifest(package), runner, "update")
        self.assertEqual(marker.read_text(encoding="utf-8"), "installed")
        self.assertTrue(packages.package_check(package, runner))
        self.assertEqual(runner.failures, [])

    def test_verification_failure_reports_final_traceback_line(self) -> None:
        # Tracebacks put the exception last; a head-truncated cause hides it.
        check = self.python(
            "import sys\nprint('Traceback (most recent call last):', file=sys.stderr)\n"
            "for i in range(30): print(f'  File \"frame{i}.py\", line {i}', file=sys.stderr)\n"
            "print('RuntimeError: final verification cause', file=sys.stderr)\nsys.exit(1)\n"
        )
        package = {"name": "broken", "check": check, "install": {"default": [self.python("pass")]}}
        for verbose in (False, True):
            with self.subTest(verbose=verbose):
                runner = runtime.Runner(self.platform, verbose=verbose)
                with contextlib.redirect_stdout(io.StringIO()) as report:
                    packages.reconcile_packages(self.manifest(package), runner, "install")
                self.assertIn("RuntimeError: final verification cause", report.getvalue())
                self.assertIn("RuntimeError: final verification cause", runner.failures[-1])

    def test_update_compares_versions_not_probe_chatter_and_handles_unknown_versions(self) -> None:
        version = self.home / "version"
        version.write_text("v1.2.0", encoding="utf-8")
        check = self.python(
            f"from pathlib import Path; import sys; print('private chatter'); "
            f"print(Path({str(version)!r}).read_text(encoding='utf-8'), file=sys.stderr)"
        )
        manifest = self.manifest({
            "name": "Tool", "check": check, "install": {},
            "update": {"default": [self.marker_command(version, "2.0.0")]},
        })
        manifest["packages"].extend([
            {
                "name": "Unknown", "install": {},
                "check": self.python(
                    "import json; from pathlib import Path; "
                    "print('v3.0' if Path(r'{home}/new').exists() else json.dumps({'private': '99.12.3'}))"
                ),
                "update": [self.marker_command(self.home / "new", "updated")],
            },
            {"name": "Dependency", "check": self.python("print('1.0')"), "install": {}, "updateGroup": "dependency"},
        ])
        path = self.home / "manifest.json"
        path.write_text(json.dumps(manifest), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()) as report:
            code = reconcile.reconcile(manifest, path, runtime.Runner(self.platform), "update")
        self.assertEqual(code, 0)
        text = report.getvalue()
        self.assertIn("Updated: Tool 1.2.0 -> 2.0.0", text)
        self.assertIn("Checked: Unknown (version unknown)", text)
        self.assertNotIn("Unchanged: Unknown", text)
        self.assertNotIn("Updated: Unknown", text)
        self.assertNotIn("99.12.3", text)
        self.assertIn("Skipped dependency: Dependency", text)
        self.assertNotIn("private chatter", text)

    def test_unhealthy_skipped_dependency_fails_with_scoped_retry_and_no_third_probe(self) -> None:
        counter = self.home / "probes"
        check = self.python(
            f"from pathlib import Path; p = Path({str(counter)!r}); "
            "p.write_text((p.read_text() if p.exists() else '') + 'x'); print('tool 1.2.0')"
        )
        manifest = self.manifest({
            "name": "Build Tool", "check": check, "minimumVersion": "2.0", "updateGroup": "dependency",
        })
        path = self.home / "other stack.json"
        with contextlib.redirect_stdout(io.StringIO()) as report:
            code = reconcile.reconcile(manifest, path, runtime.Runner(self.platform), "update")
        self.assertEqual(code, 1)
        summary = report.getvalue().partition("Update summary")[2]
        self.assertIn("Skipped dependency: Build Tool", summary)
        self.assertIn("verification", summary)
        self.assertIn("--manifest", summary)
        self.assertIn(str(path), summary)
        self.assertIn("--only packages", summary)
        self.assertIn("--target", summary)
        self.assertIn("--include-dependencies", summary)
        self.assertEqual(counter.read_text(), "xx")

    def test_dry_reconciliation_preserves_files_and_success_state(self) -> None:
        marker = self.home / "not-installed"
        package = {"name": "missing", "check": self.python("import sys; sys.exit(1)"), "install": {"default": [self.marker_command(marker, "wrong")]}}
        manifest = self.manifest(package)
        path = self.home / "manifest.json"
        path.write_text(json.dumps(manifest), encoding="utf-8")
        runner = runtime.Runner(self.platform, dry_run=True)
        with contextlib.redirect_stdout(io.StringIO()) as report:
            result = reconcile.reconcile(manifest, path, runner, "update")
        self.assertEqual(result, 0)
        self.assertNotIn("Update summary", report.getvalue())
        self.assertNotIn("Installed: missing", report.getvalue())
        self.assertEqual(runner.failures, [])
        self.assertFalse(marker.exists())
        self.assertFalse((self.home / "state").exists())
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), manifest)

    def test_status_probes_each_package_once_and_rejects_malformed_utf8_streams(self) -> None:
        counter = self.home / "status-probes"
        counter.write_text("0", encoding="utf-8")
        probe_script = (
            "from pathlib import Path; "
            f"path = Path({str(counter)!r}); "
            "count = int(path.read_text(encoding='utf-8')) + 1; "
            "path.write_text(str(count), encoding='utf-8'); "
            "print(f'plain-tool 1.2.{count}')"
        )
        manifest = {
            "version": 1,
            "packages": [{"name": "PlainTool", "check": self.python(probe_script), "install": {}}],
            "skills": [], "marketplaces": [], "plugins": [], "ompExtensions": [],
            "mcp": {"target": str(self.home / "mcp.json"), "servers": {}},
        }
        report = io.StringIO()
        with contextlib.redirect_stdout(report):
            self.assertTrue(health.print_status(manifest, runtime.Runner(self.platform)))
        self.assertEqual(counter.read_text(encoding="utf-8"), "1")
        self.assertIn("[OK] PlainTool: plain-tool 1.2.1", report.getvalue())

        for stdout, stderr in ((b"\xff", b"plain 1.0\n"), (b"plain 1.0\n", b"\xff")):
            with self.subTest(stdout=stdout, stderr=stderr):
                bad_check = self.python(
                    f"import sys; sys.stdout.buffer.write({stdout!r}); sys.stderr.buffer.write({stderr!r})"
                )
                bad_package = {"name": "BadUtf8", "check": bad_check, "install": {}}
                self.assertEqual(packages.probe_package(bad_package, runtime.Runner(self.platform)), (False, False, "not found"))

    def test_reconcile_probes_outdated_versioned_package_once_before_update(self) -> None:
        counter = self.home / "reconcile-probes"
        counter.write_text("0", encoding="utf-8")
        probe_script = (
            "from pathlib import Path; "
            f"path = Path({str(counter)!r}); "
            "count = int(path.read_text(encoding='utf-8')) + 1; "
            "path.write_text(str(count), encoding='utf-8'); "
            "print('versioned-tool 1.0.0')"
        )
        package = {
            "name": "VersionedTool",
            "minimumVersion": "2.0",
            "check": self.python(probe_script),
            "install": {"default": [self.python("pass")]},
            "update": {"default": [self.python("pass")]},
        }
        runner = runtime.Runner(self.platform, dry_run=True)
        report = io.StringIO()
        with contextlib.redirect_stdout(report):
            packages.reconcile_packages(self.manifest(package), runner, "install")
        self.assertEqual(counter.read_text(encoding="utf-8"), "1")
        self.assertIn("Check/update VersionedTool", report.getvalue())


    def test_runner_decodes_utf8_and_non_utf8_bytes_without_readerthread_tracebacks(self) -> None:
        # Reproduces Windows cp1252 failure on box-drawing UTF-8 (0xe2 0x94 0x90 -> byte 0x90)
        # and raw non-UTF-8 bytes under C/non-UTF-8 locales.
        driver = (
            "import json, sys; from dotai_app import runtime; "
            "runner = runtime.Runner(sys.argv[2]); "
            "cmd = [sys.executable, '-c', sys.argv[1]]; "
            "res = runner.run(cmd, 'box-drawing', capture=True); "
            "out = runner.output(cmd); "
            "assert res is not None and res.returncode == 0; "
            "print(json.dumps({'stdout': res.stdout, 'stderr': res.stderr, 'output': out}))"
        )
        payloads = [
            (b"skills \xe2\x94\x90 installed\n", b"warn \xe2\x94\x90 line\n", "skills ┐ installed", "skills ┐ installed"),
            (b"raw \x90\xff ok\n", b"err \x90\xff\n", "raw \ufffd\ufffd ok", ""),
        ]
        for utf8_mode in ("0", "1"):
            environment = dict(
                os.environ,
                PYTHONUTF8=utf8_mode,
                PYTHONCOERCECLOCALE="0",
                LC_ALL="C",
                PYTHONDONTWRITEBYTECODE="1",
            )
            for stdout_bytes, stderr_bytes, expected_run, expected_out in payloads:
                with self.subTest(utf8_mode=utf8_mode, stdout_bytes=stdout_bytes):
                    child_code = (
                        f"import sys; sys.stdout.buffer.write({stdout_bytes!r}); "
                        f"sys.stderr.buffer.write({stderr_bytes!r})"
                    )
                    result = subprocess.run(
                        [sys.executable, "-c", driver, child_code, self.platform],
                        cwd=ROOT,
                        env=environment,
                        capture_output=True,
                        timeout=20,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stderr, b"")
                    lines = result.stdout.decode("utf-8").strip().splitlines()
                    parsed = json.loads(lines[-1])
                    self.assertEqual(parsed["output"], expected_out)
                    self.assertIn(expected_run, parsed["stdout"])

    def test_windows_scoop_prerequisite_prompts_installs_when_confirmed_and_continues(self) -> None:
        shim_dir = self.home / "scoop" / "shims"
        installed_marker = self.home / "gh-installed"

        def create_scoop_and_gh() -> None:
            shim_dir.mkdir(parents=True, exist_ok=True)
            if os.name == "nt":
                (shim_dir / "scoop.cmd").write_text(
                    f'@echo off\r\nif "%1"=="--version" (echo Current Scoop version: 0.5.3 & exit /b 0)\r\n'
                    f'if "%1"=="install" ("{sys.executable}" -c "from pathlib import Path; Path({str(installed_marker)!r}).write_text(\'gh 2.60.0\', encoding=\'utf-8\')" & exit /b 0)\r\n'
                    f'exit /b 1\r\n',
                    encoding="utf-8",
                )
            else:
                scoop_bin = shim_dir / "scoop"
                scoop_bin.write_text(
                    f"#!{sys.executable}\nimport sys\nfrom pathlib import Path\n"
                    "if sys.argv[1:] == ['--version']:\n    print('Current Scoop version: 0.5.3')\n    sys.exit(0)\n"
                    f"if sys.argv[1:2] == ['install']:\n    Path({str(installed_marker)!r}).write_text('gh 2.60.0', encoding='utf-8')\n    sys.exit(0)\n"
                    "sys.exit(1)\n",
                    encoding="utf-8",
                )
                scoop_bin.chmod(0o755)

        check_gh = self.python(
            f"import sys; from pathlib import Path; p = Path({str(installed_marker)!r}); "
            "print(p.read_text(encoding='utf-8')) if p.exists() else sys.exit(1)"
        )
        package = {
            "name": "GitHub CLI",
            "check": check_gh,
            "install": {"windows": [["scoop", "install", "gh"]]},
        }
        runner = runtime.Runner("windows")
        runner.env["PATH"] = str(shim_dir)
        real_run = subprocess.run

        def fake_windows_boundary(command, *args, **kwargs):
            if isinstance(command, list) and command[0] == "powershell.exe":
                joined = " ".join(command)
                is_text = bool(kwargs.get("text") or kwargs.get("encoding") or kwargs.get("universal_newlines"))
                if "get.scoop.sh" in joined:
                    create_scoop_and_gh()
                    out = "Scoop was installed successfully!\n" if is_text else b"Scoop was installed successfully!\n"
                    err = "" if is_text else b""
                    return subprocess.CompletedProcess(command, 0, out, err)
                if "GetEnvironmentVariable" in joined:
                    out = f"{shim_dir}\n" if is_text else f"{shim_dir}\n".encode("utf-8")
                    err = "" if is_text else b""
                    return subprocess.CompletedProcess(command, 0, out, err)
            return real_run(command, *args, **kwargs)

        report = io.StringIO()
        with (
            mock.patch.object(runtime.subprocess, "run", side_effect=fake_windows_boundary),
            mock.patch.object(sys.stdin, "isatty", return_value=True),
            mock.patch("builtins.input", return_value="y") as prompt_mock,
            contextlib.redirect_stdout(report),
        ):
            packages.reconcile_packages(self.manifest(package), runner, "install")
        prompt_mock.assert_called_once()
        self.assertEqual(runner.failures, [])
        self.assertTrue(installed_marker.exists())
        self.assertIn("Install Scoop", report.getvalue())

    def test_windows_scoop_prerequisite_declined_or_noninteractive_fails_cleanly_without_prompt_loop(self) -> None:
        check_missing = self.python("import sys; sys.exit(1)")
        manifest = {
            "version": 1,
            "packages": [
                {"name": "curl", "check": check_missing, "install": {"windows": [["scoop", "install", "curl"]]}},
                {"name": "GitHub CLI", "check": check_missing, "install": {"windows": [["scoop", "install", "gh"]]}},
                {
                    "name": "Graphify",
                    "check": self.python("print('graphify 1.0.0')"),
                    "install": {"default": [self.python("pass")]},
                },
            ],
            "skills": [], "marketplaces": [], "plugins": [], "ompExtensions": [],
            "mcp": {"target": str(self.home / "mcp.json"), "servers": {}},
        }

        # Declined interactive prompt asks once, skips Scoop-dependent packages, and still checks non-Scoop packages.
        runner_declined = runtime.Runner("windows")
        runner_declined.env["PATH"] = str(self.home / "empty-bin")
        report_declined = io.StringIO()
        with (
            mock.patch.object(sys.stdin, "isatty", return_value=True),
            mock.patch("builtins.input", return_value="n") as prompt_mock,
            contextlib.redirect_stdout(report_declined),
        ):
            packages.reconcile_packages(manifest, runner_declined, "install")
        prompt_mock.assert_called_once()
        self.assertEqual(len(runner_declined.failures), 1)
        self.assertIn("Scoop", runner_declined.failures[0])
        self.assertIn("[OK] Graphify: already installed", report_declined.getvalue())
        self.assertNotIn("command not found: scoop", report_declined.getvalue())

        # Non-interactive stdin does not prompt and fails cleanly.
        runner_non_tty = runtime.Runner("windows")
        runner_non_tty.env["PATH"] = str(self.home / "empty-bin")
        report_non_tty = io.StringIO()
        with (
            mock.patch.object(sys.stdin, "isatty", return_value=False),
            mock.patch("builtins.input") as uncalled_prompt,
            contextlib.redirect_stdout(report_non_tty),
        ):
            packages.reconcile_packages(manifest, runner_non_tty, "install")
        uncalled_prompt.assert_not_called()
        self.assertEqual(len(runner_non_tty.failures), 1)
        self.assertIn("Scoop", runner_non_tty.failures[0])

        # Dry run previews Scoop installation without prompting or failing.
        runner_dry = runtime.Runner("windows", dry_run=True)
        runner_dry.env["PATH"] = str(self.home / "empty-bin")
        report_dry = io.StringIO()
        with (
            mock.patch("builtins.input") as dry_prompt,
            contextlib.redirect_stdout(report_dry),
        ):
            packages.reconcile_packages(manifest, runner_dry, "install")
        dry_prompt.assert_not_called()
        self.assertEqual(runner_dry.failures, [])
        self.assertIn("Install Scoop", report_dry.getvalue())

    def test_macos_homebrew_prerequisite_prompts_with_interactive_install_or_skips_cleanly(self) -> None:
        brew_dir = self.home / "homebrew" / "bin"
        installed_marker = self.home / "gh-macos-installed"

        brew_script = brew_dir / "brew_driver.py"

        def create_brew() -> None:
            brew_dir.mkdir(parents=True, exist_ok=True)
            brew_script.write_text(
                "import sys\nfrom pathlib import Path\n"
                "if sys.argv[1:] == ['--version']:\n    print('Homebrew 4.4.0')\n    sys.exit(0)\n"
                f"if sys.argv[1:2] == ['install']:\n    Path({str(installed_marker)!r}).write_text('gh 2.60.0', encoding='utf-8')\n    sys.exit(0)\n"
                "sys.exit(1)\n",
                encoding="utf-8",
            )

        check_gh = self.python(
            f"import sys; from pathlib import Path; p = Path({str(installed_marker)!r}); "
            "print(p.read_text(encoding='utf-8')) if p.exists() else sys.exit(1)"
        )
        package = {
            "name": "GitHub CLI",
            "check": check_gh,
            "install": {"macos": [["brew", "install", "gh"]]},
        }
        runner = runtime.Runner("macos")
        runner.env["PATH"] = str(brew_dir)
        real_run = subprocess.run
        interactive_calls: list[bool] = []

        def fake_macos_boundary(command, *args, **kwargs):
            if isinstance(command, list) and command[0] == "/bin/sh" and "Homebrew/install" in command[-1]:
                interactive_calls.append(kwargs.get("stdin") is None)
                create_brew()
                return subprocess.CompletedProcess(command, 0, None, None)
            if isinstance(command, list) and command and command[0] == "brew":
                if not brew_script.is_file():
                    raise FileNotFoundError("brew")
                command = [sys.executable, str(brew_script), *command[1:]]
            return real_run(command, *args, **kwargs)

        with (
            mock.patch.object(subprocess, "run", side_effect=fake_macos_boundary),
            mock.patch.object(sys.stdin, "isatty", return_value=True),
            mock.patch("builtins.input", return_value="yes") as prompt_mock,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            packages.reconcile_packages(self.manifest(package), runner, "install")
        prompt_mock.assert_called_once()
        self.assertEqual(interactive_calls, [True])
        self.assertEqual(runner.failures, [])
        self.assertTrue(installed_marker.exists())

    def test_windows_refresh_forces_utf8_console_encoding_and_brew_prefix_reaches_runner_path(self) -> None:
        runner = runtime.Runner("windows")
        captured_scripts: list[str] = []
        non_ascii_dir = str(self.home / "Jörg" / "scoop" / "shims")
        real_run = subprocess.run

        def windows_boundary(command, *args, **kwargs):
            if isinstance(command, list) and command[0] == "powershell.exe":
                captured_scripts.append(command[-1])
                is_text = bool(kwargs.get("text") or kwargs.get("encoding") or kwargs.get("universal_newlines"))
                out = f"{non_ascii_dir}\n" if is_text else f"{non_ascii_dir}\n".encode("utf-8")
                return subprocess.CompletedProcess(command, 0, out, "" if is_text else b"")
            return real_run(command, *args, **kwargs)

        with mock.patch.object(runtime.subprocess, "run", side_effect=windows_boundary), contextlib.redirect_stdout(io.StringIO()):
            runner.run(self.python("print('ok')"), "probe", capture=True)
        self.assertEqual(len(captured_scripts), 1)
        self.assertIn("[Console]::OutputEncoding", captured_scripts[0])
        self.assertIn("UTF8Encoding", captured_scripts[0])
        self.assertTrue(runner.env["PATH"].startswith(non_ascii_dir + os.pathsep))

        custom_brew = self.home / "custom-brew"
        with mock.patch.dict(os.environ, {"HOMEBREW_PREFIX": str(custom_brew)}):
            macos_runner = runtime.Runner("macos")
        self.assertEqual(macos_runner.env["PATH"].split(os.pathsep)[0], str(custom_brew / "bin"))

    @unittest.skipUnless(shutil.which("pwsh") or os.name == "nt", "requires PowerShell")
    def test_scoop_bootstrap_requires_complete_download_and_leaves_policy_alone(self) -> None:
        argv = runtime.Runner("windows").argv(packages._PREREQUISITE_MANAGERS["windows"]["install"])
        argv[0] = shutil.which("pwsh") or "powershell.exe"
        stubs = """
            function Set-ExecutionPolicy { 'changed' > policy }
            function Invoke-RestMethod { throw 'Unexpected network request' }
            function Invoke-WebRequest {
                [CmdletBinding()] param($Uri, [switch]$UseBasicParsing)
                $size = $env:BODY.Length
                if ($env:CASE -eq 'error') { Write-Error 'transfer failed' }
                [pscustomobject]@{
                    StatusCode = if ($env:CASE -eq 'partial') { 206 } else { 200 }
                    Content = $env:BODY
                    RawContentLength = $size
                    Headers = @{'Content-Length' = $size + [int]($env:CASE -eq 'short')}
                }
            }
        """
        argv[-1] = stubs + argv[-1]
        for case in ("error", "partial", "short", "empty", "break", "success"):
            with self.subTest(case=case):
                (self.home / "marker").unlink(missing_ok=True)
                body = "'installed' > marker"
                if case == "empty":
                    body = " "
                elif case == "break":
                    body = "$global:LASTEXITCODE = 17; break"
                result = subprocess.run(
                    argv, cwd=self.home, env=dict(os.environ, CASE=case, BODY=body),
                    capture_output=True, stdin=subprocess.DEVNULL,
                )
                self.assertEqual((self.home / "marker").exists(), case == "success")
                self.assertFalse((self.home / "policy").exists())
                if case == "break":
                    self.assertEqual(result.returncode, 17)
                else:
                    self.assertEqual(result.returncode == 0, case == "success", result.stderr)

    @unittest.skipUnless(os.name == "posix", "requires sh and bash")
    def test_brew_bootstrap_checks_download_before_running_and_preserves_stdin(self) -> None:
        curl = self.home / "curl"
        curl.write_text(
            '#!/bin/sh\nprintf "%s" "$BODY"\n'
            'case "$*" in *http_code*) printf "%s" "$STATUS";; esac\nexit "$CODE"\n',
            encoding="utf-8",
        )
        curl.chmod(0o755)
        argv = runtime.Runner("macos").argv(packages._PREREQUISITE_MANAGERS["macos"]["install"])
        script = 'read -r answer; echo "$answer" > marker'
        for body, status, code in ((script, 200, 18), (script, 206, 0), (" ", 200, 0), (script + "; if", 200, 0), (script, 200, 0)):
            with self.subTest(body=body, status=status, code=code):
                marker = self.home / "marker"
                marker.unlink(missing_ok=True)
                result = subprocess.run(
                    argv, cwd=self.home, input=b"confirmed\n", capture_output=True,
                    env=dict(os.environ, PATH=str(self.home), BODY=body, STATUS=str(status), CODE=str(code)),
                )
                if (body, status, code) == (script, 200, 0):
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(marker.read_text(), "confirmed\n")
                else:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertFalse(marker.exists())

    def test_blocked_scoop_shim_does_not_trigger_reinstallation(self) -> None:
        runner = runtime.Runner("windows")
        runner.env["PATH"] = str(self.home)
        shim = self.home / ("scoop.cmd" if os.name == "nt" else "scoop")
        shim.write_text("@exit /b 1\n" if os.name == "nt" else "#!/bin/sh\nexit 1\n", encoding="utf-8")
        shim.chmod(0o755)
        with (
            mock.patch.object(sys.stdin, "isatty", return_value=True),
            mock.patch("builtins.input", return_value="n") as prompt,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertFalse(packages._ensure_prerequisite_manager(runner, packages._PREREQUISITE_MANAGERS["windows"]))
        prompt.assert_not_called()
        self.assertIn("execution policy", runner.failures[0])

    def test_omp_apply_upgrades_only_unsupported_versions_before_configuring(self) -> None:
        baseline = json.loads((ROOT / "stack.example.json").read_text(encoding="utf-8"))
        package = next(pkg for pkg in baseline["packages"] if pkg["name"] == "Oh My Pi")
        for version, upgrade in (("19.4.1", True), ("19.4.2", False), ("19.8.4", False), ("unknown", True)):
            with self.subTest(version=version):
                runner = runtime.Runner("ubuntu")
                commands = []

                def run(argv, **kwargs):
                    if argv == ["omp", "--version"]:
                        current = "19.4.2" if ["omp", "update"] in commands else version
                        return subprocess.CompletedProcess(argv, 0, f"omp/{current}".encode(), b"")
                    commands.append(argv)
                    return subprocess.CompletedProcess(argv, 0, "", "")

                with mock.patch.object(subprocess, "run", side_effect=run), contextlib.redirect_stdout(io.StringIO()):
                    manifest = {"packages": [package]}
                    self.assertEqual(health.print_status(manifest, runner, sections={"packages"}), not upgrade)
                    packages.reconcile_packages(manifest, runner, "install")
                self.assertEqual(runner.failures, [])
                expected = [["omp", "update"]] if upgrade else []
                self.assertEqual(commands, [*expected, ["omp", "config", "set", "secrets.enabled", "on"]])

    def test_baseline_manager_updates_never_retry_as_install(self) -> None:
        baseline = json.loads((ROOT / "stack.example.json").read_text(encoding="utf-8"))
        optional = json.loads((ROOT / "stack.rtk.json").read_text(encoding="utf-8"))
        by_name = {pkg["name"]: pkg for pkg in baseline["packages"] + optional["packages"]}
        for platform in ("windows", "macos", "ubuntu", "arch"):
            targets = {"Graphify": ["uv", "tool", "upgrade", "--python", "3.13", "graphifyy"]}
            if platform in ("windows", "macos"):
                for name, scoop, brew in (
                    ("Node.js", "nodejs-lts", "node"), ("Oh My Pi", "oh-my-pi", "can1357/tap/omp"),
                    ("RTK", "rtk", "rtk"), ("uv", "uv", "uv"),
                ):
                    targets[name] = ["scoop", "update", scoop] if platform == "windows" else ["brew", "upgrade", brew]
            for name, upgrade in targets.items():
                package = by_name[name]
                for missing, failure in ((False, ""), (False, "network offline"), (False, "not managed"), (True, "")):
                    with self.subTest(platform=platform, name=name, missing=missing, failure=failure):
                        runner = runtime.Runner(platform)
                        runner.env["PATH"] = str(self.home / "empty-bin")
                        calls = []

                        def manager(argv, **kwargs):
                            if argv == package["check"]:
                                version = package.get("minimumVersion", "1.0.0").encode()
                                return subprocess.CompletedProcess(argv, int(missing and not calls), version, b"")
                            if argv[1] in ("--version", "config", "init"):
                                return subprocess.CompletedProcess(argv, 0, b"", b"")
                            calls.append(argv)
                            return subprocess.CompletedProcess(argv, 17 if failure else 0, "", failure)

                        with (
                            mock.patch.object(subprocess, "run", side_effect=manager),
                            mock.patch.object(runner, "_refresh_windows_path"),
                            contextlib.redirect_stdout(io.StringIO()),
                        ):
                            packages.reconcile_packages({"packages": [package]}, runner, "update", include_dependencies=True)
                        expected = runtime.selected(package["install"], platform) if missing else [upgrade]
                        self.assertEqual(calls, expected)
                        if failure:
                            self.assertIn(f"exit 17: {failure}", "\n".join(runner.failures))
                        else:
                            self.assertEqual(runner.failures, [])

    def test_steps_use_command_matches_invocations_and_ignores_argument_mentions(self) -> None:
        self.assertTrue(packages._steps_use_command([["scoop", "install", "gh"]], "scoop"))
        self.assertTrue(packages._steps_use_command([["/opt/homebrew/bin/brew", "install", "gh"]], "brew"))
        self.assertTrue(packages._steps_use_command(["scoop update rtk; if ($LASTEXITCODE -ne 0) { scoop install rtk }"], "scoop"))
        self.assertTrue(packages._steps_use_command(["brew upgrade rtk || brew install rtk"], "brew"))
        self.assertTrue(packages._steps_use_command(["HOMEBREW_NO_AUTO_UPDATE=1 brew upgrade rtk"], "brew"))
        self.assertFalse(packages._steps_use_command(["echo 'no scoop required'"], "scoop"))
        self.assertFalse(packages._steps_use_command(["python setup.py brew"], "brew"))
        self.assertFalse(packages._steps_use_command(["curl -fsSL https://example.com/brew/install.sh | sh"], "brew"))

    def test_prerequisite_failure_paths_and_present_package_configure_verification(self) -> None:
        configured = self.home / "omp-configured"
        manifest = {
            "version": 1,
            "packages": [
                {
                    "name": "Oh My Pi",
                    "check": self.python("print('omp 1.0.0')"),
                    "install": {"windows": [["scoop", "install", "oh-my-pi"]]},
                    "update": {"windows": [["scoop", "update", "oh-my-pi"]]},
                    "configure": {
                        "default": [
                            self.python(
                                f"from pathlib import Path; Path({str(configured)!r}).write_text('configured', encoding='utf-8')"
                            )
                        ]
                    },
                },
                {
                    "name": "RTK",
                    "minimumVersion": "0.43",
                    "check": self.python("print('rtk 0.40.0')"),
                    "install": {"windows": [["scoop", "install", "rtk"]]},
                    "update": {"windows": [["scoop", "update", "rtk"]]},
                },
            ],
            "skills": [], "marketplaces": [], "plugins": [], "ompExtensions": [],
            "mcp": {"target": str(self.home / "mcp.json"), "servers": {}},
        }

        # EOFError on prompt declines cleanly; present healthy Oh My Pi still configures, outdated RTK still fails minimumVersion.
        runner_eof = runtime.Runner("windows")
        runner_eof.env["PATH"] = str(self.home / "empty-bin")
        report_eof = io.StringIO()
        with (
            mock.patch.object(sys.stdin, "isatty", return_value=True),
            mock.patch("builtins.input", side_effect=EOFError),
            contextlib.redirect_stdout(report_eof),
        ):
            packages.reconcile_packages(manifest, runner_eof, "update")
        self.assertTrue(configured.exists())
        self.assertNotIn("[INACTIVE]", report_eof.getvalue())
        self.assertIn("Scoop installation declined", "\n".join(runner_eof.failures))
        self.assertTrue(any(f.startswith("RTK: verification command failed") for f in runner_eof.failures))

        # Bootstrap exit nonzero fails cleanly without duplicate verification error.
        pkg = {"name": "curl", "check": self.python("import sys; sys.exit(1)"), "install": {"windows": [["scoop", "install", "curl"]]}}
        real_run = subprocess.run

        def fake_nonzero_bootstrap(command, *args, **kwargs):
            if isinstance(command, list) and command[0] == "powershell.exe" and "get.scoop.sh" in " ".join(command):
                is_text = bool(kwargs.get("text") or kwargs.get("encoding") or kwargs.get("universal_newlines"))
                msg = "Running the installer as administrator is disabled by default.\n"
                return subprocess.CompletedProcess(command, 1, msg if is_text else msg.encode("utf-8"), "" if is_text else b"")
            if isinstance(command, list) and command[0] == "powershell.exe":
                is_text = bool(kwargs.get("text") or kwargs.get("encoding") or kwargs.get("universal_newlines"))
                return subprocess.CompletedProcess(command, 0, "" if is_text else b"", "" if is_text else b"")
            return real_run(command, *args, **kwargs)

        runner_nonzero = runtime.Runner("windows")
        runner_nonzero.env["PATH"] = str(self.home / "empty-bin")
        with (
            mock.patch.object(runtime.subprocess, "run", side_effect=fake_nonzero_bootstrap),
            mock.patch.object(sys.stdin, "isatty", return_value=True),
            mock.patch("builtins.input", return_value="y"),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            packages.reconcile_packages(self.manifest(pkg), runner_nonzero, "install")
        self.assertEqual(len(runner_nonzero.failures), 1)
        self.assertIn("administrator is disabled", runner_nonzero.failures[0])

        # Bootstrap exits 0 without placing scoop on PATH -> reports verification failed after installation.
        def fake_silent_bootstrap(command, *args, **kwargs):
            if isinstance(command, list) and command[0] == "powershell.exe":
                is_text = bool(kwargs.get("text") or kwargs.get("encoding") or kwargs.get("universal_newlines"))
                return subprocess.CompletedProcess(command, 0, "" if is_text else b"", "" if is_text else b"")
            return real_run(command, *args, **kwargs)

        runner_unverified = runtime.Runner("windows")
        runner_unverified.env["PATH"] = str(self.home / "empty-bin")
        with (
            mock.patch.object(runtime.subprocess, "run", side_effect=fake_silent_bootstrap),
            mock.patch.object(sys.stdin, "isatty", return_value=True),
            mock.patch("builtins.input", return_value="y"),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            packages.reconcile_packages(self.manifest(pkg), runner_unverified, "install")
        self.assertEqual(len(runner_unverified.failures), 1)
        self.assertIn("Scoop: verification failed after installation", runner_unverified.failures[0])

if __name__ == "__main__":
    unittest.main()
