from __future__ import annotations

import contextlib
import ctypes
import hashlib
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from dotai_app import packages, runtime, terminal


def example_package(name: str) -> dict:
    path = ROOT / ("stack.rtk.json" if name == "RTK" else "stack.example.json")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    return next(package for package in manifest["packages"] if package["name"] == name)


@unittest.skipUnless(os.name == "posix", "Linux installers require /bin/sh")
class InstallerDownloadTests(unittest.TestCase):
    omp = "https://omp.sh/install"
    reference = "https://raw.githubusercontent.com/can1357/oh-my-pi/main/scripts/install.sh"
    latest = "https://api.github.com/repos/astral-sh/uv/releases/latest"
    uv = "https://github.com/astral-sh/uv/releases/download/1.2.3/uv-installer.sh"
    script = 'printf ran >> "$HOME/executed"\nexit "${INSTALLER_STATUS:-0}"\n'

    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.marker = self.root / "executed"
        self.env = {"HOME": temp.name, "PATH": temp.name}
        (self.root / "sh").symlink_to("/bin/sh")
        curl = self.root / "curl"
        curl.write_text(f"""#!{sys.executable}
import json, os, sys
url = sys.argv[-1]
sys.stdout.write(json.loads(os.environ["RESPONSES"])[url])
if url == os.environ.get("FAILED_URL"):
    sys.exit(22)
""", encoding="utf-8")
        curl.chmod(0o755)
        self.asset = {
            "name": "uv-installer.sh",
            "digest": "sha256:" + hashlib.sha256(self.script.encode()).hexdigest(),
            "browser_download_url": self.uv,
        }
        self.release = {"tag_name": "1.2.3", "prerelease": False, "draft": False, "assets": [
            {"name": "uv-installer.ps1", "digest": None}, self.asset,
        ]}
        self.responses = {self.omp: self.script, self.reference: self.script, self.uv: self.script,
                          "https://astral.sh/uv/install.sh": self.script}

    def install(self, name: str, platform: str = "ubuntu") -> subprocess.CompletedProcess[str]:
        self.marker.unlink(missing_ok=True)
        runner = runtime.Runner(platform)
        command, = runtime.selected(example_package(name)["install"], platform)
        self.responses[self.latest] = json.dumps(self.release)
        return subprocess.run(runner.argv(command), env={**self.env, "RESPONSES": json.dumps(self.responses)},
                              capture_output=True, text=True, timeout=15)

    def test_verified_installers_run_once_and_propagate_failure(self) -> None:
        for name in ("Oh My Pi", "uv"):
            for platform, status in (("ubuntu", 0), ("arch", 0), ("wsl", 27)):
                with self.subTest(name=name, platform=platform):
                    self.env["INSTALLER_STATUS"] = str(status)
                    result = self.install(name, platform)
                    self.assertEqual(result.returncode, status, result.stderr)
                    self.assertEqual(self.marker.read_text(), "ran")

    def test_failed_transfer_never_runs_even_if_bytes_match(self) -> None:
        for name, url in (("Oh My Pi", self.omp), ("Oh My Pi", self.reference), ("uv", self.latest), ("uv", self.uv)):
            with self.subTest(url=url):
                self.env["FAILED_URL"] = url
                result = self.install(name)
                self.assertFalse(self.marker.exists())
                self.assertNotEqual(result.returncode, 0)

    def test_omp_requires_nonempty_byte_identical_scripts(self) -> None:
        for script, reference in ((self.script, self.script.rstrip()), ("", "")):
            with self.subTest(script=script):
                self.responses.update({self.omp: script, self.reference: reference})
                result = self.install("Oh My Pi")
                self.assertFalse(self.marker.exists())
                self.assertNotEqual(result.returncode, 0)

    def test_uv_requires_matching_sha256_for_exact_installer(self) -> None:
        for overrides in ({"name": "other.sh"}, {"digest": None}, {"digest": "sha256:" + "0" * 64},
                          {"digest": self.asset["digest"].removeprefix("sha256:")}):
            with self.subTest(overrides=overrides):
                self.release["assets"] = [{**self.asset, **overrides}]
                result = self.install("uv")
                self.assertFalse(self.marker.exists())
                self.assertNotEqual(result.returncode, 0)


class RtkShellFixture:
    """Real shell/tools, with only architecture, download, and success verification controlled."""

    def __init__(self, root: Path, architecture: str = "x86_64", *, custom_dir: bool = True):
        self.root = root
        self.bin = root / "tools"
        self.home = root / "home"
        self.install_dir = root / "custom bin" if custom_dir else self.home / ".local" / "bin"
        self.tmp = root / "tmp"
        for directory in (self.bin, self.home, self.tmp):
            directory.mkdir()
        self.env = {
            "PATH": str(self.install_dir) + os.pathsep + str(self.bin),
            "HOME": str(self.home),
            "DOTAI_HOME": str(self.home),
            "DOTAI_STATE_DIR": str(root / "state"),
            "XDG_STATE_HOME": str(root / "xdg"),
            "GH_HOST": "github.invalid",
            "TMPDIR": str(self.tmp),
            "FIXTURE_ROOT": str(root),
            "FIXTURE_ARCH": architecture,
            "LC_ALL": "C",
        }
        if custom_dir:
            self.env["RTK_INSTALL_DIR"] = str(self.install_dir)
        for name in ("mktemp", "rm", "mkdir", "install", "sort", "sed", "sha256sum", "gzip", "awk"):
            tool = shutil.which(name)
            if not tool:
                raise RuntimeError(f"Required Linux fixture tool is absent: {name}")
            (self.bin / name).symlink_to(tool)
        self.script("uname", "import os, sys\nassert sys.argv[1:] == ['-m']\nprint(os.environ['FIXTURE_ARCH'])\n")
        self.script("curl", """import os, shutil, sys
from pathlib import Path
root = Path(os.environ['FIXTURE_ROOT'])
args = sys.argv[1:]
if args[:3] == ['-q', '--proto', '=https']:
    args = args[3:]
latest_tag = os.environ.get('FIXTURE_LATEST_TAG', 'v1.2.0')
if args == ['-fsSI', '-o', '/dev/null', '-w', '%{url_effective}', '-L', 'https://github.com/rtk-ai/rtk/releases/latest']:
    (root / 'resolved').touch(exist_ok=False)
    if os.environ.get('FIXTURE_REDIRECT_FAIL') == '1':
        sys.exit(22)
    sys.stdout.write(f'https://github.com/rtk-ai/rtk/releases/tag/{latest_tag}')
    sys.exit(0)
assert len(args) == 4 and args[0] == '-fsSL' and args[2] == '-o', args
url = args[1]
targets = ('x86_64-unknown-linux-musl', 'aarch64-unknown-linux-gnu')
assert (root / 'resolved').exists()
release = f'https://github.com/rtk-ai/rtk/releases/download/{latest_tag}'
if url == release + '/checksums.txt':
    (root / 'downloaded-checksums').write_text(url)
    if os.environ.get('FIXTURE_CHECKSUMS_FAIL') == '1':
        sys.exit(22)
    shutil.copyfile(root / 'checksums.txt', args[3])
    sys.exit(0)
target = next(target for target in targets if url == release + '/rtk-' + target + '.tar.gz')
(root / 'downloaded-target').write_text(target)
if os.environ.get('FIXTURE_DOWNLOAD_FAIL') == '1':
    Path(args[3]).write_bytes(b'partial download')
    sys.exit(22)
shutil.copyfile(root / (target + '.tar.gz'), args[3])
""")
        real_tar = shutil.which("tar")
        if not real_tar:
            raise RuntimeError("Required Linux fixture tool is absent: tar")
        self.script("tar", f"""import os, sys
from pathlib import Path
Path(os.environ['FIXTURE_ROOT'], 'extracted').touch()
os.execv({real_tar!r}, [{real_tar!r}, *sys.argv[1:]])
""")
        checksum_lines = []
        for target in ("x86_64-unknown-linux-musl", "aarch64-unknown-linux-gnu"):
            payload = (
                "#!/bin/sh\n"
                "case \"$1\" in\n"
                "  --version) printf 'rtk 1.2.0\\n';;\n"
                f"  --fixture-target) printf '{target}\\n';;\n"
                "  *) exit 2;;\n"
                "esac\n"
            ).encode()
            tar_path = root / (target + ".tar.gz")
            with tarfile.open(tar_path, "w:gz") as archive:
                member = tarfile.TarInfo("rtk")
                member.size = len(payload)
                member.mode = 0o755
                archive.addfile(member, io.BytesIO(payload))
            digest = hashlib.sha256(tar_path.read_bytes()).hexdigest()
            checksum_lines.append(f"{digest}  rtk-{target}.tar.gz\n")
            checksum_lines.append(f"{'0' * 64}  rtk-oss-{target}.tar.gz\n")
        (root / "checksums.txt").write_text("".join(checksum_lines), encoding="utf-8")

    def script(self, name: str, body: str) -> None:
        path = self.bin / name
        path.write_text(f"#!{sys.executable}\n{body}", encoding="utf-8")
        path.chmod(0o755)

    def corrupt_checksums(self, content: str | None = None) -> None:
        if content is not None:
            (self.root / "checksums.txt").write_text(content, encoding="utf-8")
        else:
            (self.root / "checksums.txt").write_text(
                f"{'f' * 64}  rtk-x86_64-unknown-linux-musl.tar.gz\n"
                f"{'e' * 64}  rtk-aarch64-unknown-linux-gnu.tar.gz\n",
                encoding="utf-8",
            )

    def existing(self, version: str = "0.40.0") -> bytes:
        self.install_dir.mkdir(parents=True, exist_ok=True)
        binary = self.install_dir / "rtk"
        binary.write_text(f"#!/bin/sh\nprintf 'rtk {version}\\n'\n", encoding="utf-8")
        binary.chmod(0o755)
        return binary.read_bytes()

    def run(self, operation: str) -> subprocess.CompletedProcess[str]:
        command = example_package("RTK")[operation]["linux"][0]
        return subprocess.run(["/bin/sh", "-c", command], env=self.env, capture_output=True, text=True, timeout=15)


@unittest.skipUnless(sys.platform.startswith("linux"), "RTK commands require Linux/GNU tools")
class InstallerShellTests(unittest.TestCase):
    def assert_fail_closed(self, fixture: RtkShellFixture, operation: str, before: bytes) -> None:
        result = fixture.run(operation)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((fixture.install_dir / "rtk").read_bytes(), before)
        self.assertFalse((fixture.root / "extracted").exists())
        self.assertEqual(list(fixture.tmp.iterdir()), [])

    def test_checksum_mismatch_preserves_existing_binary_before_extraction(self) -> None:
        for operation in ("install", "update"):
            for bad_checksums in (None, "no-matching-entries-here\n"):
                with self.subTest(operation=operation, bad_checksums=bad_checksums), tempfile.TemporaryDirectory() as directory:
                    fixture = RtkShellFixture(Path(directory))
                    fixture.corrupt_checksums(bad_checksums)
                    self.assert_fail_closed(fixture, operation, fixture.existing())
                    self.assertTrue((fixture.root / "downloaded-checksums").exists())

    def test_download_failure_preserves_existing_binary_before_extraction(self) -> None:
        for operation in ("install", "update"):
            for fail_var in ("FIXTURE_DOWNLOAD_FAIL", "FIXTURE_CHECKSUMS_FAIL"):
                with self.subTest(operation=operation, fail_var=fail_var), tempfile.TemporaryDirectory() as directory:
                    fixture = RtkShellFixture(Path(directory))
                    fixture.env[fail_var] = "1"
                    self.assert_fail_closed(fixture, operation, fixture.existing())

    def test_unresolved_release_never_downloads_or_replaces_binary(self) -> None:
        for operation in ("install", "update"):
            for setting in ({"FIXTURE_REDIRECT_FAIL": "1"}, {"FIXTURE_LATEST_TAG": "latest"},
                            {"FIXTURE_LATEST_TAG": "v1.2.0-rc1"}):
                with self.subTest(operation=operation, setting=setting), tempfile.TemporaryDirectory() as directory:
                    fixture = RtkShellFixture(Path(directory))
                    fixture.env.update(setting)
                    self.assert_fail_closed(fixture, operation, fixture.existing())
                    self.assertFalse((fixture.root / "downloaded-checksums").exists())

    def test_unsupported_architecture_never_downloads_or_replaces_binary(self) -> None:
        for operation in ("install", "update"):
            with self.subTest(operation=operation), tempfile.TemporaryDirectory() as directory:
                fixture = RtkShellFixture(Path(directory), "riscv64")
                self.assert_fail_closed(fixture, operation, fixture.existing())
                self.assertFalse((fixture.root / "downloaded-target").exists())
                self.assertFalse((fixture.root / "downloaded-checksums").exists())

    def test_success_installs_executable_for_selected_architecture(self) -> None:
        for operation in ("install", "update"):
            for architecture, target in (
                ("x86_64", "x86_64-unknown-linux-musl"),
                ("amd64", "x86_64-unknown-linux-musl"),
                ("aarch64", "aarch64-unknown-linux-gnu"),
                ("arm64", "aarch64-unknown-linux-gnu"),
            ):
                with self.subTest(operation=operation, architecture=architecture), tempfile.TemporaryDirectory() as directory:
                    fixture = RtkShellFixture(Path(directory), architecture)
                    if operation == "update":
                        fixture.existing("0.50.0")
                    result = fixture.run(operation)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    binary = fixture.install_dir / "rtk"
                    actual = subprocess.run([str(binary), "--fixture-target"], env=fixture.env, capture_output=True, text=True, check=True)
                    self.assertEqual(actual.stdout.strip(), target)
                    self.assertEqual(binary.stat().st_mode & 0o777, 0o755)
                    self.assertEqual(list(fixture.tmp.iterdir()), [])

    def test_install_uses_home_local_bin_when_override_is_absent(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            fixture = RtkShellFixture(Path(directory), custom_dir=False)
            result = fixture.run("install")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            actual = subprocess.run([str(fixture.home / ".local" / "bin" / "rtk"), "--version"], env=fixture.env, capture_output=True, text=True, check=True)
            self.assertEqual(actual.stdout.strip(), "rtk 1.2.0")

    def test_current_or_newer_update_is_noop_without_archive_download(self) -> None:
        for version in ("1.2.0", "1.3.0", "2.0.0"):
            with self.subTest(version=version), tempfile.TemporaryDirectory() as directory:
                fixture = RtkShellFixture(Path(directory), "unsupported")
                before = fixture.existing(version)
                result = fixture.run("update")
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual((fixture.install_dir / "rtk").read_bytes(), before)
                self.assertFalse((fixture.root / "downloaded-target").exists())
                self.assertFalse((fixture.root / "extracted").exists())
                self.assertEqual(list(fixture.tmp.iterdir()), [])

    def test_omp_update_advances_version_and_enables_privacy_preserving_settings(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            fixture = RtkShellFixture(Path(directory))
            state = fixture.root / "omp-state.json"
            state.write_text(json.dumps({"version": "19.4.1", "custom": "keep", "secrets.enabled": False}))
            fixture.script("omp", """import json, os, sys
from pathlib import Path
path = Path(os.environ['FIXTURE_ROOT'], 'omp-state.json')
state = json.loads(path.read_text())
args = sys.argv[1:]
if args == ['--version']:
    print('omp ' + state['version'])
elif args == ['update']:
    state['version'] = '19.4.2'
    path.write_text(json.dumps(state))
elif args == ['config', 'set', 'secrets.enabled', 'on'] and state['version'] == '19.4.2':
    state['secrets.enabled'] = 'on'
    path.write_text(json.dumps(state))
else:
    sys.exit(2)
""")
            runner = runtime.Runner("ubuntu")
            runner.env = fixture.env
            with contextlib.redirect_stdout(io.StringIO()):
                packages.reconcile_packages({"packages": [example_package("Oh My Pi")]}, runner, "update")
            self.assertEqual(runner.failures, [])
            self.assertEqual(json.loads(state.read_text()), {"version": "19.4.2", "custom": "keep", "secrets.enabled": "on"})
            self.assertFalse((fixture.root / "downloaded-target").exists())


@unittest.skipUnless(os.name == "posix" and shutil.which("sha256sum"), "APT fixture requires sh and sha256sum")
class GithubCliRecipeTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.tmp = self.root / "tmp"
        self.tmp.mkdir()
        self.apt = self.root / "etc apt"
        self.env = {"PATH": str(self.bin), "HOME": str(self.root), "TMPDIR": str(self.tmp),
                    "FIXTURE_ROOT": str(self.root), "FIXTURE_UID": "0"}
        self.installers = self.root / "checkout with spaces" / "installers"
        self.installers.mkdir(parents=True)
        for path in (ROOT / "installers").glob("githubcli-archive-keyring.*"):
            shutil.copyfile(path, self.installers / path.name)
        for name in ("mktemp", "rm", "install", "sha256sum", "cmp", "dirname"):
            (self.bin / name).symlink_to(shutil.which(name))
        self.script("id", "import os; print(os.environ['FIXTURE_UID'])")
        self.script("dpkg", "print('amd64')")
        self.script("apt-get", """import os, sys
from pathlib import Path
root = Path(os.environ['FIXTURE_ROOT'])
if os.environ.get('APT_EXIT'):
    sys.exit(int(os.environ['APT_EXIT']))
if sys.argv[1:] == ['update']:
    assert (root / 'etc apt/keyrings/githubcli-archive-keyring.gpg').read_bytes() == (
        root / 'checkout with spaces/installers/githubcli-archive-keyring.gpg'
    ).read_bytes()
    assert 'https://cli.github.com/packages stable main' in (root / 'etc apt/sources.list.d/github-cli.list').read_text()
    (root / 'metadata-ready').touch()
elif sys.argv[1:] == ['install', '-y', 'gh']:
    assert (root / 'metadata-ready').exists()
    (root / 'installed').write_text('new version')
else:
    sys.exit(90)
""")

    def script(self, name: str, body: str) -> None:
        path = self.bin / name
        path.write_text(f"#!{sys.executable}\n{body}\n", encoding="utf-8")
        path.chmod(0o755)

    def run_recipe(self, operation: str) -> subprocess.CompletedProcess:
        command = example_package("GitHub CLI")[operation]["ubuntu"][0]
        with mock.patch.object(runtime, "ROOT", self.installers.parent):
            argv = runtime.Runner("wsl").argv(command)
        script = Path(argv[1])
        source = (ROOT / "installers" / script.name).read_text(encoding="utf-8")
        script.write_text(source.replace("/etc/apt", str(self.apt)), encoding="utf-8")
        return subprocess.run(argv, env=self.env, capture_output=True, text=True, timeout=15)

    def test_root_and_sudo_install_then_update_converge(self) -> None:
        for uid in ("0", "1000"):
            with self.subTest(uid=uid):
                self.env["FIXTURE_UID"] = uid
                if uid != "0":
                    self.script("sudo", "import os, sys; os.execvp(sys.argv[1], sys.argv[1:])")
                for operation in ("install", "update"):
                    result = self.run_recipe(operation)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual((self.root / "installed").read_text(), "new version")
                    self.assertEqual(list(self.tmp.iterdir()), [])
                key = self.apt / "keyrings/githubcli-archive-keyring.gpg"
                self.assertEqual(key.stat().st_mode & 0o777, 0o644)

    def test_corrupt_keyring_preserves_repository_and_installed_version(self) -> None:
        self.assertEqual(self.run_recipe("install").returncode, 0)
        before = {path: path.read_bytes() for path in self.apt.rglob("*") if path.is_file()}
        (self.root / "installed").write_text("old version")
        (self.installers / "githubcli-archive-keyring.gpg").write_bytes(b"unreviewed")
        for operation in ("install", "update"):
            with self.subTest(operation=operation):
                result = self.run_recipe(operation)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual((self.root / "installed").read_text(), "old version")
                self.assertEqual({path: path.read_bytes() for path in before}, before)
                self.assertEqual(list(self.tmp.iterdir()), [])

    def test_failed_metadata_refresh_stops_before_package_install(self) -> None:
        (self.root / "installed").write_text("old version")
        self.env["APT_EXIT"] = "100"
        result = self.run_recipe("update")
        self.assertEqual(result.returncode, 100, result.stderr)
        self.assertEqual((self.root / "installed").read_text(), "old version")
        self.assertEqual(list(self.tmp.iterdir()), [])


class TerminalRenderingTests(unittest.TestCase):
    def setUp(self) -> None:
        previous = terminal._COLOR_ENABLED
        self.addCleanup(setattr, terminal, "_COLOR_ENABLED", previous)

    def test_command_hint_keeps_manifest_and_target_as_single_arguments(self) -> None:
        path = Path("my stacks") / "local.json"
        hint = terminal.command_hint(path, "update", "packages", "Test CLI", include_dependencies=True)
        invocation = ["python", "dotai.py"] if os.name == "nt" else ["./dotai.py"]
        self.assertEqual(shlex.split(hint), [
            *invocation, "--manifest", str(path), "update", "--only", "packages",
            "--target", "Test CLI", "--include-dependencies",
        ])

    def test_command_hint_never_suggests_a_broader_command_for_unsafe_input(self) -> None:
        for path, target in (
            (Path("custom.json"), "tool;echo injected"),
            (Path("$(echo injected).json"), "Tool"),
            (Path("local.json"), "--help"),
        ):
            with self.subTest(path=path, target=target):
                hint = terminal.command_hint(path, "update", "packages", target, include_dependencies=True)
                self.assertNotIn("dotai.py", hint)
                self.assertNotIn("injected", hint)
                for option in ("--manifest", "--only packages", "--target", "--include-dependencies"):
                    self.assertIn(option, hint)

    def test_color_policy_renders_precedence(self) -> None:
        cases = (
            ("auto", {}, False, False),
            ("auto", {}, True, True),
            ("auto", {"NO_COLOR": ""}, True, False),
            ("auto", {"FORCE_COLOR": "0"}, False, False),
            ("auto", {"FORCE_COLOR": "0"}, True, False),
            ("auto", {"FORCE_COLOR": "1"}, False, True),
            ("auto", {"FORCE_COLOR": "2"}, False, True),
            ("auto", {"TERM": "dumb"}, True, False),
            ("auto", {"TERM": "dumb", "FORCE_COLOR": "1"}, True, False),
            ("auto", {"NO_COLOR": "", "FORCE_COLOR": "1"}, True, False),
            ("always", {"NO_COLOR": "", "FORCE_COLOR": "0", "TERM": "dumb"}, False, True),
            ("never", {"FORCE_COLOR": "1"}, True, False),
        )
        for mode, environment, tty, enabled in cases:
            with self.subTest(mode=mode, environment=environment, tty=tty):
                with mock.patch.dict(os.environ, environment, clear=True), mock.patch.object(sys.stdout, "isatty", return_value=tty):
                    terminal.configure_color(mode)
                    rendered = terminal.badge("OK")
                self.assertEqual(rendered, "\033[32;1m[OK]\033[0m" if enabled else "[OK]")

    def test_label_colors_and_headings_render_without_color_leak(self) -> None:
        terminal.configure_color("always")
        for label, code in (
            ("OK", "32"), ("RUN", "36"), ("INACTIVE", "33"),
            ("DRIFT", "33"), ("UNVERIFIED", "33"), ("UPDATE", "33"),
            ("MISSING", "31"), ("FAIL", "31"), ("CUSTOM", "34"),
        ):
            with self.subTest(label=label):
                self.assertEqual(terminal.badge(label) + " detail", f"\033[{code};1m[{label}]\033[0m detail")
        self.assertEqual(terminal.heading("Stack") + " next", "\033[34;1mStack\033[0m next")
        self.assertEqual(terminal.styled("plain"), "plain")
        terminal.configure_color("never")
        self.assertEqual(terminal.heading("Stack"), "Stack")
        self.assertEqual(terminal.badge("FAIL"), "[FAIL]")

    def test_windows_console_enables_ansi_without_clearing_existing_flags(self) -> None:
        class Console:
            mode = 0x0003

            def GetStdHandle(self, which):
                return 123

            def GetConsoleMode(self, handle, pointer):
                pointer._obj.value = self.mode
                return 1

            def SetConsoleMode(self, handle, mode):
                self.mode = mode
                return 1

        console = Console()
        with mock.patch.object(terminal.os, "name", "nt"), mock.patch.object(ctypes, "windll", type("Windll", (), {"kernel32": console})(), create=True):
            terminal.configure_color("always")
        self.assertEqual(console.mode, 0x0007)
        self.assertEqual(terminal.badge("RUN"), "\033[36;1m[RUN]\033[0m")

    @unittest.skipUnless(os.name == "nt", "Native Windows redirected-console boundary")
    def test_native_windows_redirected_output_keeps_explicit_color(self) -> None:
        result = subprocess.run(
            [sys.executable, "-c", "from dotai_app import terminal; terminal.configure_color('always'); print(terminal.badge('OK'))"],
            cwd=ROOT, capture_output=True, text=True, check=True,
        )
        self.assertEqual(result.stdout.strip(), "\033[32;1m[OK]\033[0m")


if __name__ == "__main__":
    unittest.main()
