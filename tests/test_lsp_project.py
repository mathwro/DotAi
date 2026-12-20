import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from dotai_app import lsp_catalog, lsp_project, runtime


# A deterministic stdio peer. Do not start a user's installed server or load project modules.
_SERVER = r'''
import json, sys, time
from pathlib import Path

def send(message):
    body = json.dumps(dict(jsonrpc="2.0", **message)).encode()
    sys.stdout.buffer.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
    sys.stdout.buffer.flush()

def location(name, line):
    uri = (Path.cwd() / name).as_uri()
    if sys.platform == "win32" and sys.argv[1] == "encoded":
        uri = "file:" + uri.removeprefix("file:").replace(":/", "%3A/" if line else "%3a/", 1)
    return {"uri": uri, "range": {"start": {"line": line, "character": 0}}}

while True:
    header = sys.stdin.buffer.readline()
    size = int(header.split(b":")[1])
    assert sys.stdin.buffer.readline() == b"\r\n"
    request = json.loads(sys.stdin.buffer.read(size))
    method = request.get("method")
    if method == "exit":
        break
    if "id" not in request or not method:
        continue
    if method == "initialize":
        if sys.argv[1] == "malformed":
            sys.stdout.buffer.write(b"Content-Length: PRIVATE-DATA\r\n\r\n")
            sys.stdout.buffer.flush()
            break
        if sys.argv[1] == "stall":
            sys.stdout.buffer.write(b"Content-Length: 500\r\n\r\n{")
            sys.stdout.buffer.flush()
            time.sleep(60)
        result = {"capabilities": {"definitionProvider": True, "referencesProvider": True}}
    elif method == "textDocument/definition":
        assert request["params"]["position"] == {"line": 1, "character": 6}
        send({"method": "window/logMessage", "params": {"type": 3, "message": "loading"}})
        result = location("lib file.py", 0)
    elif method == "textDocument/references":
        assert not request["params"]["context"]["includeDeclaration"]
        assert request["params"]["textDocument"]["uri"] == location("lib file.py", 0)["uri"]
        assert request["params"]["position"] == {"line": 0, "character": 0}
        result = [location("caller.py", 1)]
    else:
        assert method == "shutdown"
        assert "params" not in request
        result = None
    send({"id": request["id"], "result": result})
'''


class ProjectTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        agent = self.home / "agent"
        agent.mkdir()
        self.policy = agent / "config.yml"
        env = mock.patch.dict(os.environ, {"DOTAI_HOME": str(self.home), "OMP_PROFILE": "default",
                                          "PI_CODING_AGENT_DIR": str(agent)})
        env.start()
        self.addCleanup(env.stop)
        self.root = self.home / "project"
        self.root.mkdir()
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.root)
        self.runner = runtime.Runner(runtime.detect_platform())
        self.runner.env["PATH"] = str(self.home / "tools")
        self.messages = []
        self.runner.say = self.messages.append

    def test_suggest_excludes_outputs_and_respects_installed_compiler(self):
        for tree in ("dist", "node_modules", ".venv", "vendor", "target"):
            Path(tree).mkdir()
            (Path(tree) / "ignored.py").touch()
        Path("index.ts").touch()
        Path("package.json").write_text('{"devDependencies":{"typescript":"^7.0.0"}}')
        metadata = Path("node_modules/typescript/package.json")
        metadata.parent.mkdir()
        metadata.write_text('{"version":"6.0.3"}')
        self.assertEqual(lsp_project.suggest({}, self.runner), 0)
        self.assertIn("--server typescript-language-server", str(self.messages))
        self.assertEqual({message.partition(":")[0] for message in self.messages}, {"json", "typescript"})
        metadata.unlink()
        self.assertEqual(lsp_project.typescript_server(self.root), "typescript-native")
        Path("package.json").write_text('{"dependencies":{"typescript":"^6 || ^7"}}')
        self.assertIsNone(lsp_project.typescript_server(self.root))

    def test_nested_marker_and_local_policy_are_observational(self):
        source = Path("pkg/main.py")
        source.parent.mkdir()
        source.touch()
        local = source.parent / ".venv/bin" / ("ty.exe" if os.name == "nt" else "ty")
        local.parent.mkdir(parents=True)
        local.touch(mode=0o755)
        with mock.patch("subprocess.Popen", side_effect=AssertionError("unexpected execution")):
            self.assertEqual(lsp_project.check({"python": "ty"}, self.runner, source), 1)
            self.assertIn("missing root marker", str(self.messages))
            (source.parent / "pyproject.toml").touch()
            self.assertEqual(lsp_project.check({}, self.runner, source), 0)
            self.assertIn("project-local", str(self.messages))
            self.policy.write_text("lsp:\n  localBinaries: false\n")
            self.assertEqual(lsp_project.check({"python": "ty"}, self.runner, source), 1)
            self.assertIn("missing ty", str(self.messages))

    def test_project_override_never_controls_command(self):
        Path("source.py").touch()
        Path("pyproject.toml").touch()
        Path(".omp").mkdir()
        Path(".omp/lsp.json").write_text(json.dumps({"servers": {"ty": {"command": "other"}}}))
        with mock.patch("subprocess.Popen", side_effect=AssertionError("unexpected execution")):
            self.assertEqual(lsp_project.check({"python": "ty"}, self.runner), 1)
            self.assertIn("custom command", str(self.messages))
            self.policy.write_text("lsp.projectConfig: false\n")
            self.assertEqual(lsp_project.check({"python": "ty"}, self.runner), 1)
            self.assertIn("missing ty", str(self.messages))

    def probe(self, definition="lib file.py:1", reference="caller.py:2", mode="normal"):
        Path("pyproject.toml").touch()
        Path("caller.py").write_text('pass\n"\U00010000"; f()\n', encoding="utf-8")
        Path("lib file.py").write_text("def f(): pass\n")
        Path("other.py").write_text("def f(): pass\n")
        python = Path(sys.executable)
        self.runner.env["PATH"] = str(python.parent)
        catalog = {"languages": {"python": {"extensions": [".py"], "servers": ["fixture"]}},
                   "servers": {"fixture": {"command": python.stem if os.name == "nt" else python.name,
                                           "args": ["-I", "-c", _SERVER, mode], "rootMarkers": ["pyproject.toml"]}}}
        with mock.patch.object(lsp_catalog, "catalog", return_value=catalog):
            return lsp_project.test({}, self.runner, Path("caller.py"), 2, "f", definition, reference)

    def test_stdio_known_answer_and_wrong_locations(self):
        self.assertEqual(self.probe(), 0, self.messages)
        self.assertIn("not OMP", str(self.messages))
        self.assertEqual(self.probe(definition="other.py:1"), 1)
        self.assertEqual(self.probe(reference="caller.py:1"), 1)
        self.assertEqual(self.probe(reference="lib file.py:2"), 1)

    @unittest.skipUnless(os.name == "nt", "Windows drive letters")
    def test_stdio_accepts_percent_encoded_drive_colons(self):
        self.assertEqual(self.probe(mode="encoded"), 0, self.messages)

    def test_yaml_override_blocks_direct_execution(self):
        Path(".lsp.yml").write_text("fixture:\\n  disabled: true\\n")
        with mock.patch("subprocess.Popen", side_effect=AssertionError("unexpected execution")):
            with self.assertRaisesRegex(runtime.DotAiError, "YAML"):
                self.probe()

    def test_malformed_header_is_not_echoed(self):
        self.assertEqual(self.probe(mode="malformed"), 1)
        self.assertNotIn("PRIVATE-DATA", str(self.messages))

    def test_untrusted_root_markers_cannot_search_outside_project_or_recurse(self):
        Path("source.py").touch()
        for marker in ("..", "**", "../escape"):
            Path("lsp.json").write_text(json.dumps({"ty": {"rootMarkers": [marker]}}))
            self.assertEqual(lsp_project.check({"python": "ty"}, self.runner, Path("source.py")), 1)
            self.assertIn("unsupported project root markers", self.messages[-1])

    def test_partial_frame_times_out_and_reaps_server(self):
        processes = []
        popen = subprocess.Popen

        def start(*args, **kwargs):
            proc = popen(*args, **kwargs)
            processes.append(proc)
            return proc

        with mock.patch.object(lsp_project, "_TIMEOUT", 0.3), mock.patch("subprocess.Popen", start):
            self.assertEqual(self.probe(mode="stall"), 1)
        self.assertIn("timed out", str(self.messages))
        self.assertIsNotNone(processes[0].poll())
