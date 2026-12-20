import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

from dotai_app import cli, manifest, releases, runtime, self_update, state


class GuidedUpdateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.path = self.root / 'user stack.json'
        self.example = self.root / 'stack.example.json'
        self.mcp = self.root / 'mcp.json'
        self.local = {'version': 1, 'packages': [], 'skills': [], 'plugins': [], 'marketplaces': [],
                      'mcp': {'target': str(self.mcp), 'servers': {}}}
        self.path.write_text(json.dumps(self.local), encoding='utf-8')
        self.servers = {name: {'url': f'https://{name}.example.invalid'} for name in ('one', 'two')}
        self.example.write_text(json.dumps({
            **self.local, 'mcp': {'target': str(self.mcp), 'servers': self.servers},
        }), encoding='utf-8')
        for patch in (
            mock.patch.dict(os.environ, {'HOME': str(self.root), 'DOTAI_HOME': str(self.root),
                                         'DOTAI_STATE_DIR': str(self.root / 'state'),
                                         'XDG_STATE_HOME': str(self.root / 'xdg'), 'DOTAI_NO_UPDATE_CHECK': ''}),
            mock.patch.object(runtime, 'ROOT', self.root),
            mock.patch.object(manifest, 'EXAMPLE_MANIFEST', self.example),
            mock.patch.object(releases, 'VERSION', '1.0.0'),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def update(self, *args, tty=True, answers=(), latest=None, published=True):
        output = io.StringIO()
        with (
            contextlib.redirect_stdout(output), contextlib.redirect_stderr(output),
            mock.patch.object(sys.stdin, 'isatty', return_value=tty),
            mock.patch.object(sys.stdout, 'isatty', return_value=tty),
            mock.patch('builtins.input', side_effect=answers),
            mock.patch.object(releases, 'latest_release_version', return_value=latest),
            mock.patch.object(self_update, 'published_checkout', return_value=published),
            mock.patch.object(self_update, '_check_checkout'),
        ):
            code = cli.main(['--manifest', str(self.path), '--color', 'never', 'update', *args])
        return code, output.getvalue()

    def test_selective_review_updates_only_accepted_server_immediately(self):
        code, output = self.update(answers=['e', 'yes', 'n'])
        self.assertEqual(code, 0, output)
        expected = {'one': self.servers['one']}
        self.assertEqual(json.loads(self.path.read_text())['mcp']['servers'], expected)
        self.assertEqual(json.loads(self.mcp.read_text())['mcpServers'], expected)
        self.assertEqual(state.managed_stack_baseline(self.path)['mcpServers'], expected)
        self.assertIn('Add MCP server one (http)', output)
        self.assertIn('1 adopted', output)
        self.assertIn('1 declined', output)

    def test_guided_policy_update_keeps_personal_headers_out_of_ownership(self):
        old = self.servers['one']
        self.local['mcp']['servers'] = dict(self.servers)
        self.path.write_text(json.dumps(self.local), encoding='utf-8')
        state.record_initialized_baseline(self.path)
        custom = {**old, 'headers': {'X-Key': '${DOCS_KEY}'}}
        self.local['mcp']['servers']['one'] = custom
        self.path.write_text(json.dumps(self.local), encoding='utf-8')
        desired = {**old, 'instructions': False}
        policies = {'one': desired, 'two': {**self.servers['two'], 'instructions': False}}
        self.example.write_text(json.dumps({
            **self.local, 'mcp': {'target': str(self.mcp), 'servers': policies},
        }), encoding='utf-8')
        code, output = self.update(answers=['e', 'y', 'n'])
        self.assertEqual(code, 0, output)
        self.assertLess(output.index('Update MCP server one'), output.index('Update MCP server two'))
        self.assertEqual(json.loads(self.mcp.read_text())['mcpServers'],
                         {'one': {**custom, 'instructions': False}, 'two': self.servers['two']})
        self.assertEqual(state.managed_stack_baseline(self.path)['mcpServers'], {**self.servers, 'one': desired})
        code, output = self.update(answers=['a'])
        self.assertEqual(code, 0, output)
        self.assertNotIn('unresolved conflict', output)
        self.assertNotIn('Update MCP server one', output)
        self.assertEqual(state.managed_stack_baseline(self.path)['mcpServers'], policies)

    def test_guided_keep_survives_reconciliation_and_does_not_prompt_again(self):
        self.example.write_text(json.dumps(self.local), encoding='utf-8')
        self.local['packages'] = [{
            'name': 'Personal', 'check': [sys.executable, '--version'],
            'install': {'default': [[sys.executable, '--version']]},
            'update': {'default': []},
        }]
        self.path.write_text(json.dumps(self.local), encoding='utf-8')
        state.record_initialized_baseline(self.path)
        code, output = self.update(answers=['e', 'k'])
        self.assertEqual(code, 0, output)
        self.assertIn('0 adopted, 0 declined, 1 kept as personal', output)
        self.assertEqual(state.managed_stack_baseline(self.path)['packages'], [])
        code, output = self.update()
        self.assertEqual(code, 0, output)
        self.assertEqual(json.loads(self.path.read_text()), self.local)

    def test_stack_only_scoped_preview_and_noninteractive_never_offer_or_adopt(self):
        for args, tty in ((['--stack-only'], True), (['--only', 'mcp'], True),
                          (['--dry-run'], True), ([], False)):
            with self.subTest(args=args, tty=tty):
                code, output = self.update(*args, tty=tty, latest='1.1.0')
                self.assertEqual(code, 0, output)
                self.assertNotIn('1.1.0', output)
                self.assertEqual(json.loads(self.path.read_text()), self.local)
                self.assertFalse(self.mcp.exists())

    def test_unpublished_checkout_never_offers_development_recommendations(self):
        code, output = self.update(published=False, latest='1.0.0')
        self.assertEqual(code, 0, output)
        self.assertEqual(json.loads(self.path.read_text()), self.local)
        self.assertFalse(self.mcp.exists())

    def test_declining_release_can_still_adopt_current_release(self):
        code, output = self.update(latest='1.1.0', answers=['n', 'a'])
        self.assertEqual(code, 0, output)
        self.assertEqual(json.loads(self.mcp.read_text())['mcpServers'], self.servers)

    def test_disabled_network_check_does_not_disable_local_review(self):
        with mock.patch.dict(os.environ, {'DOTAI_NO_UPDATE_CHECK': '1'}):
            code, output = self.update(latest='1.1.0', answers=['a'])
        self.assertEqual(code, 0, output)
        self.assertNotIn('1.1.0', output)
        self.assertEqual(json.loads(self.mcp.read_text())['mcpServers'], self.servers)

    def test_declined_recommendations_do_not_prevent_refresh_of_existing_stack(self):
        self.local['mcp']['servers'] = {'custom': {'url': 'https://custom.example.invalid'}}
        self.path.write_text(json.dumps(self.local), encoding='utf-8')
        code, output = self.update(answers=['n'])
        self.assertEqual(code, 0, output)
        self.assertEqual(json.loads(self.mcp.read_text())['mcpServers'], self.local['mcp']['servers'])
        self.assertEqual(json.loads(self.path.read_text()), self.local)

    def test_failed_integration_health_does_not_record_success(self):
        self.local['plugins'] = [{'id': 'missing@store'}]
        self.path.write_text(json.dumps(self.local), encoding='utf-8')
        with mock.patch.object(runtime.Runner, 'run', return_value=None):
            code, output = self.update(answers=['n'])
        self.assertEqual(code, 1, output)
        self.assertIn('missing@store', output)
        self.assertFalse(state.read_state(self.path))

    def test_failed_upgrade_stops_without_applying_recommendations_or_stack(self):
        with mock.patch.object(self_update, 'advance', side_effect=runtime.DotAiError('fetch failed')):
            code, output = self.update(latest='1.1.0', answers=['yes'])
        self.assertIn('fetch failed', output)
        self.assertEqual(code, 1, output)
        self.assertEqual(json.loads(self.path.read_text()), self.local)
        self.assertFalse(state.read_state(self.path))

    def test_interrupted_review_does_not_apply_partial_selection_or_update(self):
        code, output = self.update(answers=['e', 'y', KeyboardInterrupt()])
        self.assertNotEqual(code, 0, output)
        self.assertEqual(json.loads(self.path.read_text()), self.local)
        self.assertFalse(state.read_state(self.path))
