import contextlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from dotai_app import releases, runtime, self_update


class ReleaseCheckoutTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.origin = root / 'upstream'
        self.repo = root / 'user clone'
        env = mock.patch.dict(os.environ, {'HOME': str(root), 'GIT_CONFIG_NOSYSTEM': '1',
                                           'GIT_CONFIG_GLOBAL': os.devnull})
        env.start()
        self.addCleanup(env.stop)
        self.git(root, 'init', '-b', 'main', str(self.origin))
        self.git(self.origin, 'config', 'user.name', 'Fixture')
        self.git(self.origin, 'config', 'user.email', 'fixture@example.invalid')
        (self.origin / '.gitignore').write_text('stack.json\n', encoding='utf-8')
        (self.origin / 'dotai_app').mkdir()
        self.old = self.publish('1.0.0')
        self.git(root, 'clone', '--branch', 'stable', str(self.origin), str(self.repo))
        self.stack = self.repo / 'stack.json'
        self.stack.write_text('personal', encoding='utf-8')
        for patch in (mock.patch.object(runtime, 'ROOT', self.repo),
                      mock.patch.object(self_update, 'OFFICIAL_ORIGINS', {self.git(self.repo, 'remote', 'get-url', 'origin')}),
                      contextlib.redirect_stdout(io.StringIO())):
            patch.__enter__()
            self.addCleanup(patch.__exit__, None, None, None)
        self.runner = runtime.Runner('linux')

    def git(self, directory, *args):
        return subprocess.check_output(['git', *args], cwd=directory, stderr=subprocess.PIPE, text=True).strip()

    def publish(self, version):
        path = self.origin / 'dotai_app/releases.py'
        source = path.read_text(encoding='utf-8') if path.exists() else 'VERSION = ""\n'
        path.write_text(re.sub(r'^VERSION = .*', f'VERSION = "{version}"', source, flags=re.M), encoding='utf-8')
        self.git(self.origin, 'add', '.')
        self.git(self.origin, 'commit', '-m', version)
        self.git(self.origin, 'tag', f'v{version}')
        self.git(self.origin, 'branch', '-f', 'stable')
        return self.git(self.origin, 'rev-parse', 'HEAD')

    def test_only_the_published_commit_is_installed_not_later_main(self):
        target = self.publish('1.1.0')
        self.git(self.origin, 'commit', '--allow-empty', '-m', 'unreleased')
        self.assertTrue(self_update.published_checkout('1.0.0'))
        self_update.advance('1.1.0', self.stack, self.runner)
        self.assertEqual(self.git(self.repo, 'rev-parse', 'HEAD'), target)
        self.assertTrue(self_update.published_checkout('1.1.0'))
        self.assertEqual(self.stack.read_text(), 'personal')
        self.git(self.repo, 'switch', 'main')
        self.git(self.repo, 'pull', '--ff-only')
        self.assertFalse(self_update.published_checkout('1.1.0'))

    def test_accepted_release_restarts_with_original_manifest_and_options(self):
        # The new entry point runs the real CLI with a non-interactive child.
        source = Path(__file__).resolve().parents[1]
        shutil.copyfile(source / 'dotai.py', self.origin / 'dotai.py')
        shutil.copytree(source / 'dotai_app', self.origin / 'dotai_app', dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns('__pycache__'))
        data = {'version': 1, 'packages': [], 'skills': [], 'plugins': [], 'marketplaces': [],
                'mcp': {'target': str(self.repo.parent / 'mcp.json'), 'servers': {}}}
        (self.origin / 'stack.example.json').write_text(json.dumps(data), encoding='utf-8')
        self.publish('1.1.0')
        marker = self.repo.parent / 'updated'
        data['packages'] = [{
            'name': 'dependency', 'updateGroup': 'dependency',
            'check': [sys.executable, '-c', 'print(\"1.0.0\")'],
            'install': {'default': []},
            'update': {'default': [[sys.executable, '-c', f'from pathlib import Path; Path({str(marker)!r}).touch()']]},
        }]
        custom = self.repo.parent / 'custom stack.json'
        custom.write_text(json.dumps(data), encoding='utf-8')
        with (
            mock.patch.dict(os.environ, {'DOTAI_NO_UPDATE_CHECK': '', 'DOTAI_HOME': str(self.repo.parent),
                                         'DOTAI_STATE_DIR': str(self.repo.parent / 'state')}),
            mock.patch.object(releases, 'VERSION', '1.0.0'),
            mock.patch.object(releases, 'latest_release_version', return_value='1.1.0'),
            mock.patch('builtins.input', return_value='yes'),
        ):
            code = self_update.offer(custom, self.runner, ['--manifest', str(custom), 'update', '--include-dependencies'])
        self.assertEqual(code, 0)
        self.assertTrue(marker.exists())
        self.assertEqual(self.stack.read_text(), 'personal')

    def test_unpublished_tag_and_retargeted_tag_cannot_move_checkout(self):
        self.publish('1.1.0')
        self.git(self.origin, 'branch', '-f', 'stable', self.old)
        with self.assertRaises(runtime.DotAiError):
            self_update.advance('1.1.0', self.stack, self.runner)
        self.assertEqual(self.git(self.repo, 'rev-parse', 'HEAD'), self.old)
        self.git(self.origin, 'branch', '-f', 'stable')
        self.git(self.repo, 'tag', '-f', 'v1.1.0', self.old)
        with self.assertRaises(runtime.DotAiError):
            self_update.advance('1.1.0', self.stack, self.runner)
        self.assertEqual(self.git(self.repo, 'rev-parse', 'HEAD'), self.old)

    def test_edited_checkout_development_branch_and_foreign_remote_are_preserved(self):
        self.publish('1.1.0')
        path = self.repo / 'dotai_app/releases.py'
        before = path.read_bytes()
        path.write_text('local edit', encoding='utf-8')
        with self.assertRaises(runtime.DotAiError):
            self_update.advance('1.1.0', self.stack, self.runner)
        self.assertEqual(path.read_text(), 'local edit')
        path.write_bytes(before)
        self.git(self.repo, 'switch', '-c', 'topic')
        with self.assertRaises(runtime.DotAiError):
            self_update.advance('1.1.0', self.stack, self.runner)
        self.git(self.repo, 'switch', 'stable')
        self.git(self.repo, 'remote', 'set-url', 'origin', 'https://example.invalid/repo')
        with self.assertRaises(runtime.DotAiError):
            self_update.advance('1.1.0', self.stack, self.runner)
        self.assertEqual(self.git(self.repo, 'rev-parse', 'HEAD'), self.old)

    def test_divergence_and_ignored_manifest_collision_are_not_overwritten(self):
        (self.origin / 'stack.json').write_text('not personal', encoding='utf-8')
        self.git(self.origin, 'add', '-f', 'stack.json')
        self.publish('1.1.0')
        with self.assertRaises(runtime.DotAiError):
            self_update.advance('1.1.0', self.stack, self.runner)
        self.assertEqual(self.stack.read_text(), 'personal')
        self.git(self.repo, '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                 'commit', '--allow-empty', '-m', 'local')
        local = self.git(self.repo, 'rev-parse', 'HEAD')
        self.git(self.origin, 'rm', 'stack.json')
        self.publish('1.2.0')
        with self.assertRaises(runtime.DotAiError):
            self_update.advance('1.2.0', self.stack, self.runner)
        self.assertEqual(self.git(self.repo, 'rev-parse', 'HEAD'), local)
