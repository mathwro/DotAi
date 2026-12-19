from __future__ import annotations

import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_gh_keyring as rotation


OLD = 'A' * 40
NEW = 'B' * 40
EXTRA = 'C' * 40


class KeyringReviewTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.key = Path(temporary.name) / 'githubcli-archive-keyring.gpg'
        self.output = self.key.parent / 'action-output'
        environment = mock.patch.dict(os.environ, {'GITHUB_OUTPUT': str(self.output)})
        environment.start()
        self.addCleanup(environment.stop)
        self.key.write_bytes(b'old')
        self.digest = self.key.with_suffix('.sha256')
        self.digest.write_text(f'{hashlib.sha256(b"old").hexdigest()}  {self.key.name}\n')
        self.new_hash = hashlib.sha256(b'new').hexdigest()
        self.guide = (
            f'> - `{NEW}`\n> - `{rotation.KEY_URL}` (Binary):\n>    ```\n'
            f'>    SHA256: {self.new_hash}\n>    ```\n'
        )

    def test_no_change_needs_no_review_or_second_download(self) -> None:
        with mock.patch.object(rotation, 'fetch', side_effect=[b'old']):
            self.assertEqual(rotation.check(self.key, prepare=True), '')
        self.assertFalse(self.output.exists())

    def test_unavailable_keyring_is_not_a_rotation(self) -> None:
        with mock.patch.object(rotation, 'fetch', side_effect=OSError('offline')):
            with self.assertRaises(OSError):
                rotation.check(self.key, prepare=True)
        self.assertFalse(self.output.exists())

    def test_report_and_prepare_include_only_verified_primary_keys(self) -> None:
        def gpg(args, *, input, **kwargs):
            primary = OLD if input == b'old' else NEW
            output = f'pub:e:::::::::\nfpr:::::::::{primary}:\nsub::::::::::\nfpr:::::::::{EXTRA}:\n'
            return mock.Mock(stdout=output.encode())

        for prepare in (False, True):
            with self.subTest(prepare=prepare), mock.patch.object(
                rotation, 'fetch', side_effect=[b'new', self.guide.encode()]
            ), mock.patch.object(rotation.subprocess, 'run', side_effect=gpg):
                report = rotation.check(self.key, prepare=prepare)
                self.assertIn(OLD, report)
                self.assertIn(NEW, report)
                self.assertNotIn(EXTRA, report)
                self.assertIn(self.new_hash, report)
                self.assertEqual(self.key.read_bytes(), b'new' if prepare else b'old')
                self.assertEqual(self.new_hash in self.digest.read_text(), prepare)
                self.assertEqual(self.output.exists(), prepare)

    def test_unverified_changes_never_rewrite_trusted_files(self) -> None:
        original = self.digest.read_bytes()
        for guide, keys in (
            (self.guide.replace(self.new_hash, '0' * 64), {NEW}),
            (self.guide.replace('.gpg', '.asc'), {NEW}),
            (self.guide, {NEW, EXTRA}),
            (self.guide, {OLD}),
            ('', set()),
        ):
            with self.subTest(guide=guide, keys=keys), mock.patch.object(
                rotation, 'fetch', side_effect=[b'new', guide.encode()]
            ), mock.patch.object(rotation, 'fingerprints', return_value=keys):
                with self.assertRaises(ValueError):
                    rotation.check(self.key, prepare=True)
                self.assertEqual(self.key.read_bytes(), b'old')
                self.assertEqual(self.digest.read_bytes(), original)
                self.assertIn('changed=true', self.output.read_text().splitlines())
