import unittest

from scripts import release


class ReleaseTests(unittest.TestCase):
    def test_bumps_reset_lower_components(self):
        for kind, expected in [('patch', '0.7.10'), ('minor', '0.8.0'), ('major', '1.0.0')]:
            self.assertEqual(release.bump('0.7.9', kind), expected)

    def test_notes_preserve_migration_and_use_merge_titles(self):
        log = 'Merge pull request #47 from owner/cli\n\nAdd preview command\0Fix target selection\0Refresh routing recommendations\0'
        notes = release.notes('0.8.0', log, 'Replace install with apply.')
        self.assertIn('Replace install with apply.', notes)
        self.assertIn('## New features\n\n- Add preview command (#47)', notes)
        self.assertIn('## Bug fixes\n\n- Fix target selection', notes)
        self.assertIn('## Curated stack changes\n\n- Refresh routing recommendations', notes)
        self.assertNotIn('Merge pull request', notes)

    def test_only_exact_same_repository_release_merge_can_publish(self):
        pr = dict(merged_at='today', merge_commit_sha='abc', base={'ref': 'main'},
                  head={'ref': 'release/v0.8.0', 'repo': {'full_name': 'owner/project'}})
        def approved(item):
            return release.authorized([item], 'owner/project', 'abc', '0.8.0')
        self.assertTrue(approved(pr))
        for change in [dict(merged_at=None), dict(merge_commit_sha='other'), dict(base={'ref': 'dev'}),
                       dict(head={**pr['head'], 'ref': 'feature/foo'}),
                       dict(head={**pr['head'], 'repo': {'full_name': 'fork/project'}})]:
            self.assertFalse(approved({**pr, **change}))
