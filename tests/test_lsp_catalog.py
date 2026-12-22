import hashlib
import io
import json
import os
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from dotai_app import lsp_catalog, manifest, packages, runtime


class CatalogTests(unittest.TestCase):
    def test_selectable_servers_have_usable_recipes_on_supported_platforms(self):
        data = lsp_catalog.catalog()
        for language, entry in data['languages'].items():
            for server in entry['servers']:
                selection = {language: server}
                lsp_catalog.validate(selection)
                for platform in ('windows', 'macos', 'ubuntu', 'wsl', 'arch'):
                    with self.subTest(language=language, server=server, platform=platform):
                        runner = runtime.Runner(platform)
                        package, = lsp_catalog.packages(selection, runner)
                        manifest.validate_command(runtime.selected(package['check'], platform), 'check')
                        for operation in ('install', 'update'):
                            steps = runtime.selected(package.get(operation, package['install']), platform)
                            self.assertTrue(steps)
                            manifest.validate_platform_commands(steps, operation)
                            for step in steps:
                                if step[0] == 'npm':
                                    self.assertIn('--ignore-scripts', step)
                                    self.assertIn('--global', step)

    def test_shared_package_probes_only_requested_commands_without_running_them(self):
        runner = runtime.Runner(runtime.detect_platform())
        with tempfile.TemporaryDirectory() as tmp:
            runner.env['PATH'] = tmp
            suffix = '.cmd' if os.name == 'nt' else ''
            marker = Path(tmp) / 'started'
            command = Path(tmp) / ('vscode-html-language-server' + suffix)
            command.write_text(f'echo started > "{marker}"' if suffix else f'#!/bin/sh\necho started > "{marker}"\n')
            command.chmod(0o755)
            selection = {'html': 'vscode-html-language-server'}
            html, = lsp_catalog.packages(selection, runner)
            selection['css'] = 'vscode-css-language-server'
            both, = lsp_catalog.packages(selection, runner)
            self.assertFalse(packages.package_check(both, runner))
            self.assertTrue(packages.package_check(html, runner))
            self.assertFalse(marker.exists())

    def test_wrapper_install_does_not_replace_global_typescript(self):
        runner = runtime.Runner('windows')
        selection = dict.fromkeys(('javascript', 'typescript'), 'typescript-language-server')
        wrapper, = lsp_catalog.packages(selection, runner)
        for operation in ('install', 'update'):
            for step in runtime.selected(wrapper.get(operation, wrapper['install']), runner.platform):
                self.assertNotIn('typescript', step)
                self.assertFalse(any(arg.startswith('typescript@') for arg in step))


@unittest.skipIf(os.name == 'nt', 'Windows uses Scoop instead of Unix release downloads')
class VerifiedReleaseTests(unittest.TestCase):
    def install(self, name, payload, digest=None):
        release = ('https://example.invalid/release', digest or hashlib.sha256(payload).hexdigest())
        with patch.object(lsp_catalog, '_release', return_value=release), patch.object(
            lsp_catalog.urllib.request, 'urlopen', return_value=io.BytesIO(payload)
        ):
            lsp_catalog._install_release(name, self.home)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.bin = self.home / '.local' / 'bin'

    def test_versioned_release_selects_matching_linux_architecture(self):
        source = lsp_catalog.catalog()['packages']['lua-language-server']['release']
        assets = [{'name': f'lua-language-server-1.2.3-linux-{arch}.tar.gz',
                   'browser_download_url': f'https://example.invalid/{arch}', 'digest': 'sha256:' + 'a' * 64}
                  for arch in ('x64', 'arm64')]
        with patch.object(lsp_catalog, '_read', return_value=json.dumps({'tag_name': '1.2.3', 'assets': assets})):
            for machine, arch in [('x86_64', 'x64'), ('aarch64', 'arm64')]:
                with patch.object(lsp_catalog.platform, 'machine', return_value=machine):
                    self.assertEqual(lsp_catalog._release(source), (f'https://example.invalid/{arch}', 'a' * 64))

    def test_ci_token_only_authenticates_release_metadata(self):
        binary = b'marksman'
        asset = {'name': 'marksman-linux-arm64', 'digest': 'sha256:' + hashlib.sha256(binary).hexdigest(),
                 'browser_download_url': 'https://example.invalid/binary'}
        metadata = json.dumps({'assets': [asset]}).encode()
        with patch.dict(os.environ, DOTAI_LSP_GITHUB_TOKEN='fixture'), patch.object(
            lsp_catalog.platform, 'machine', return_value='arm64'
        ), patch.object(lsp_catalog.urllib.request, 'urlopen', side_effect=[
            io.BytesIO(metadata), io.BytesIO(binary)
        ]) as fetch:
            lsp_catalog._install_release('marksman', self.home)
        api, download = (call.args[0] for call in fetch.call_args_list)
        self.assertEqual(api.host, 'api.github.com')
        self.assertEqual(api.get_header('Authorization'), 'Bearer fixture')
        self.assertNotIn('Authorization', api.headers)
        self.assertEqual(download, asset['browser_download_url'])

    def test_bad_digest_preserves_current_command_and_unmanaged_binary_is_protected(self):
        self.install('marksman', b'first')
        binary = self.bin / 'marksman'
        with self.assertRaisesRegex(ValueError, 'SHA-256'):
            self.install('marksman', b'broken', '0' * 64)
        self.assertEqual(binary.read_bytes(), b'first')
        self.install('marksman', b'updated')
        self.assertEqual(binary.read_bytes(), b'updated')
        binary.unlink()
        binary.write_bytes(b'personal')
        with self.assertRaisesRegex(ValueError, 'unmanaged'):
            self.install('marksman', b'new')
        self.assertEqual(binary.read_bytes(), b'personal')

    def test_archive_cannot_write_outside_staging_tree(self):
        payload = io.BytesIO()
        with tarfile.open(fileobj=payload, mode='w:gz') as archive:
            for name in ('bin/jdtls', str(self.home / 'escaped')):
                archive.addfile(tarfile.TarInfo(name))
        with self.assertRaisesRegex(ValueError, 'Unsafe'):
            self.install('jdtls', payload.getvalue())
        self.assertFalse((self.home / 'escaped').exists())
        self.assertFalse((self.bin / 'jdtls').exists())
