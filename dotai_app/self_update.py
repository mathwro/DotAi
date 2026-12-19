"""Advance a clean DotAi checkout to a published release, never to the tip of main."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

from . import releases, runtime, terminal


OFFICIAL_ORIGINS = {
    'https://github.com/mathwro/DotAi', 'https://github.com/mathwro/DotAi.git',
    'git@github.com:mathwro/DotAi.git', 'ssh://git@github.com/mathwro/DotAi.git',
}
STABLE = 'refs/remotes/origin/stable'


def _git(*args: str) -> str:
    try:
        result = subprocess.run(
            ['git', '--no-replace-objects', *args], cwd=runtime.ROOT,
            env={**os.environ, 'GIT_TERMINAL_PROMPT': '0'}, stdin=subprocess.DEVNULL,
            capture_output=True, timeout=60, check=True,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise runtime.DotAiError(f'Git {args[0]} failed; check the checkout and connection.') from exc
    return result.stdout.decode('utf-8', errors='replace').strip()


def _check_checkout() -> None:
    if (not (runtime.ROOT / '.git').exists() or Path(_git('rev-parse', '--show-toplevel')).resolve() != runtime.ROOT
            or _git('remote', 'get-url', 'origin') not in OFFICIAL_ORIGINS
            or _git('branch', '--show-current') not in {'main', 'stable'}):
        raise runtime.DotAiError('Use a stable or main checkout of the official DotAi repository.')
    git_dir = Path(_git('rev-parse', '--absolute-git-dir'))
    if any((git_dir / name).exists() for name in (
        'MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'rebase-merge', 'rebase-apply', 'sequencer', 'BISECT_LOG',
    )) or _git('status', '--porcelain', '--untracked-files=normal', '--ignore-submodules=none'):
        raise runtime.DotAiError('Finish pending Git operations and preserve local changes before updating DotAi.')


def published_checkout(version: str) -> bool:
    """Use local publication evidence even when the network check is disabled."""
    try:
        _check_checkout()
        if _git('rev-parse', 'HEAD') != _git('rev-parse', '--verify', f'refs/tags/v{version}^{{commit}}'):
            return False
        _git('merge-base', '--is-ancestor', 'HEAD', STABLE)
    except runtime.DotAiError:
        return False
    return True


def offer(manifest_path: Path, runner: runtime.Runner, argv: list[str]) -> int | None:
    """Return the restarted CLI's exit code, or None to keep running this version."""
    previous = os.environ.pop('DOTAI_UPDATED_FROM', '')
    runner.env.pop('DOTAI_UPDATED_FROM', None)
    if releases.VERSION_PATTERN.fullmatch(previous):
        runner.update_results.append(f'DotAi: {previous} -> {releases.VERSION}')
        return None
    if not releases.check_enabled():
        return None
    version = releases.latest_release_version()
    if not version:
        runner.say(f"{terminal.badge('UNVERIFIED')} Could not check for a DotAi release. Continuing locally.")
        return None
    if not releases.is_newer(version):
        return None
    runner.say(f"{terminal.badge('UPDATE')} DotAi {releases.VERSION} -> {version}")
    runner.say(f'  https://github.com/mathwro/DotAi/releases/tag/v{version}')
    try:
        _check_checkout()
    except runtime.DotAiError as exc:
        runner.say(f"{terminal.badge('INACTIVE')} Skipping self-update. {exc}")
        return None
    if input('Update DotAi and restart this command? [y/N] ').strip().lower() not in {'y', 'yes'}:
        return None
    advance(version, manifest_path, runner)
    runner.say(f"{terminal.badge('OK')} Updated DotAi to {version}. Restarting update.")
    return subprocess.run(
        [sys.executable, str(runtime.ROOT / 'dotai.py'), *argv],
        env={**os.environ, 'DOTAI_UPDATED_FROM': releases.VERSION},
    ).returncode


def advance(version: str, manifest_path: Path, runner: runtime.Runner) -> None:
    _check_checkout()
    tag = f'refs/tags/v{version}'
    runner.say(f"{terminal.badge('RUN')} Fetch DotAi v{version}")
    try:
        _git('fetch', '--atomic', '--no-tags', '--no-prune', '--no-recurse-submodules', '--refmap=',
             'origin', f'{tag}:{tag}', f'refs/heads/stable:{STABLE}')
        target = _git('rev-parse', '--verify', f'{tag}^{{commit}}')
        if target != _git('rev-parse', STABLE):
            raise runtime.DotAiError('The release tag and published stable branch disagree. Retry later.')
        if f'VERSION = "{version}"' not in _git('show', f'{target}:dotai_app/releases.py').splitlines():
            raise runtime.DotAiError('DotAi version does not match the release tag.')
        _git('merge-base', '--is-ancestor', 'HEAD', target)
        path = manifest_path.resolve()
        if path.is_relative_to(runtime.ROOT) and _git(
            'diff', '--name-only', 'HEAD', target, '--', f':(literal){path.relative_to(runtime.ROOT).as_posix()}'
        ):
            raise runtime.DotAiError('The release would change the selected manifest. Use a user-owned manifest.')
        _check_checkout()
        _git('merge', '--ff-only', '--no-autostash', '--no-overwrite-ignore', target)
        if _git('rev-parse', 'HEAD') != target:
            raise runtime.DotAiError('Checkout did not reach the requested release.')
    except runtime.DotAiError as exc:
        if runner.verbose and isinstance(exc.__cause__, subprocess.CalledProcessError):
            runner.say(terminal.diagnostic(exc.__cause__.stderr.decode('utf-8', errors='replace'), runner.secrets))
        raise
