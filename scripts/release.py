"""Prepare a release branch or verify a tested main commit for publication."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys

VERSION_FILE = Path('dotai_app/releases.py')
NOTES = Path('RELEASE_NOTES.md')
VERSION = re.compile(r'^VERSION = "(\d+\.\d+\.\d+)"$', re.M)
CATEGORIES = {
    'Breaking changes and migration': r'breaking|migration|!:|replace .* with',
    'Security': r'secur|keyring|signing|checksum|verify .*installer|harden',
    'Bug fixes': r'\bfix|repair|regression|failure',
    'Curated stack changes': r'recommendation|routing|skill|curated stack',
    'New features': r'^feat|^add\b|introduce',
    'Improvements': r'.',
}


def bump(current, kind):
    parts = list(map(int, current.split('.')))
    i = ('major', 'minor', 'patch').index(kind)
    parts[i] += 1
    parts[i + 1:] = [0] * (2 - i)
    return '.'.join(map(str, parts))


def notes(version, log, migration):
    groups = {name: [] for name in CATEGORIES}
    for message in log.strip().split('\0'):
        lines = message.strip().splitlines()
        if not lines:
            continue
        title = lines[0]
        merge = re.match(r'Merge pull request #(\d+)', title)
        if merge and len(lines) > 2:
            title = f'{lines[2]} (#{merge[1]})'
        category = next(name for name, pattern in CATEGORIES.items() if re.search(pattern, title, re.I))
        groups[category].append('- ' + title)
    if migration.strip():
        groups['Breaking changes and migration'].insert(0, migration.strip() + '\n')
    sections = [f'# v{version}']
    for name, items in groups.items():
        if items:
            sections.append(f'## {name}\n\n' + '\n'.join(items).rstrip())
    return '\n\n'.join(sections) + '\n'


def authorized(pulls, repo, sha, version):
    return any(pr['merged_at'] and pr['merge_commit_sha'] == sha and pr['base']['ref'] == 'main'
               and pr['head']['ref'] == f'release/v{version}'
               and (pr['head']['repo'] or {}).get('full_name') == repo for pr in pulls)


def output(*command):
    return subprocess.check_output(command, encoding='utf-8').strip()


def version_of(source):
    version, = VERSION.findall(source)
    return version


def main():
    source = VERSION_FILE.read_text(encoding='utf-8')
    current = version_of(source)
    if sys.argv[1] == 'prepare':
        previous = f'v{current}'
        if output('gh', 'release', 'view', '--json', 'tagName', '--jq', '.tagName') != previous:
            sys.exit('Publish or reconcile the current version before preparing another release.')
        subprocess.run(['git', 'merge-base', '--is-ancestor', previous, 'HEAD'], check=True)
        log = output('git', 'log', '--first-parent', '--format=%B%x00', f'{previous}..HEAD')
        if not log:
            sys.exit('No changes since the latest release.')
        version = bump(current, sys.argv[2])
        NOTES.write_text(notes(version, log, os.getenv('MIGRATION', '')), encoding='utf-8')
        VERSION_FILE.write_text(VERSION.sub(f'VERSION = "{version}"', source), encoding='utf-8')
        print(f'v{version}')
        return

    sha = os.environ['GITHUB_SHA']
    previous = version_of(output('git', 'show', f'{sha}^1:{VERSION_FILE}'))
    if previous == current:
        return
    repo = os.environ['GITHUB_REPOSITORY']
    pulls = json.loads(output('gh', 'api', f'repos/{repo}/commits/{sha}/pulls'))
    if not authorized(pulls, repo, sha, current):
        sys.exit('Version changes require a merged release PR from this repository.')
    if current not in {bump(previous, kind) for kind in ('major', 'minor', 'patch')}:
        sys.exit('Unexpected release version increment.')
    heading, _, body = NOTES.read_text(encoding='utf-8').partition('\n')
    if heading != f'# v{current}' or not body.strip():
        sys.exit('Missing or mismatched release notes.')
    print(f'v{current}')


if __name__ == '__main__':
    main()
