"""Curated OMP language servers and their opt-in package recipes."""

from __future__ import annotations

from functools import cache
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import sys
import tarfile
import tempfile
import urllib.request

if __package__:
    from . import runtime


_CATALOG = Path(__file__).resolve().parents[1] / 'lsp-recommendations.json'


def _check(commands: list[str]) -> list[str]:
    # Most stdio servers do not implement --version. Never start one to check PATH.
    return ['{python}', '-I', '-S', '-c',
            'import shutil, sys; missing = [c for c in sys.argv[1:] if not shutil.which(c)]; '
            'sys.exit("Missing: " + ", ".join(missing) if missing else 0)', *commands]


@cache
def catalog() -> dict:
    """Expand shared recipes once. Callers treat the returned catalog as read-only."""
    try:
        data = json.loads(_CATALOG.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise runtime.DotAiError(f'Cannot load {_CATALOG.name}: {exc}') from exc
    for name, package in data['packages'].items():
        package['name'] = name
        if 'npm' in package:
            package['requires'] = ['node', 'npm']
            npm = ['npm', 'install', '--global', '--ignore-scripts']
            package['install'] = {
                'windows': [[*npm, package['npm']]],
                'default': [[*npm, '--prefix', '{home}/.local', package['npm']]],
            }
        if 'check' not in package:
            binaries = [s['command'] for s in data['servers'].values() if s['package'] == name]
            package['check'] = _check(binaries)
            if len(binaries) > 1:
                package['binaries'] = binaries
    return data


def validate(selections: dict) -> None:
    if not isinstance(selections, dict):
        raise runtime.DotAiError("Manifest 'lsp' must map languages to server names")
    for language, server in selections.items():
        entry = catalog()['languages'].get(language)
        if not entry:
            raise runtime.DotAiError(f'Unknown LSP language {language}; see dotai lsp list')
        if server not in entry['servers']:
            choices = ', '.join(entry['servers'])
            raise runtime.DotAiError(f"Manifest 'lsp.{language}' must select one of: {choices}")


def packages(selections: dict, runner: runtime.Runner) -> list[dict]:
    """Reconcile a shared distribution once, probing only the selected binaries."""
    if not selections:
        return []
    data = catalog()
    commands: dict[str, list[str]] = {}
    for key in dict.fromkeys(selections.values()):
        server = data['servers'][key]
        commands.setdefault(server['package'], []).append(server['command'])
    result = []
    for name, binaries in commands.items():
        package = data['packages'][name]
        if 'binaries' in package:
            package = {**package, 'check': _check(binaries)}
        result.append(package)
    return result


def _read(url: str | urllib.request.Request) -> str:
    with urllib.request.urlopen(url, timeout=30) as response:
        return response.read().decode('utf-8')


def _release(source: dict) -> tuple[str, str]:
    if 'eclipse' in source:
        base = source['eclipse']
        versions = re.findall(r'/(\d+\.\d+\.\d+)[/\'\"]', _read(base))
        version = max(versions, key=lambda v: tuple(map(int, v.split('.'))))
        directory = f'{base}{version}/'
        asset = re.search(r'jdt-language-server-[\d.]+-\d+\.tar\.gz', _read(directory))
        if not asset:
            raise ValueError('Missing Eclipse milestone archive')
        url = directory + asset.group()
        return url, _read(url + '.sha256').split()[0]

    arch = {'x86_64': 'x64', 'aarch64': 'arm64', 'arm64': 'arm64'}.get(platform.machine())
    if not arch:
        raise ValueError(f'Unsupported architecture: {platform.machine()}')
    request = urllib.request.Request(f"https://api.github.com/repos/{source['github']}/releases/latest")
    if token := os.environ.get('DOTAI_LSP_GITHUB_TOKEN'):
        request.add_unredirected_header('Authorization', f'Bearer {token}')
    metadata = json.loads(_read(request))
    name = source['asset'].format(arch=arch, tag=metadata.get('tag_name'),
                                  os='osx' if sys.platform == 'darwin' else 'linux')
    for asset in metadata['assets']:
        if asset['name'] == name:
            return asset['browser_download_url'], (asset.get('digest') or '').removeprefix('sha256:')
    raise ValueError(f'No release asset for {name}')


def _install_release(name: str, home: Path) -> None:
    """Unix fallback when the native repository lacks a package. Publish via atomic symlink."""
    source = json.loads(_CATALOG.read_text(encoding='utf-8'))['packages'][name]['release']
    url, digest = _release(source)
    if not re.fullmatch('[a-f0-9]{64}', digest):
        raise ValueError('Missing release SHA-256')
    parent = (home / '.local' / 'share' / 'dotai' / 'lsp' / name).resolve()
    target = home / '.local' / 'bin' / name
    if (target.exists() or target.is_symlink()) and (
        not target.is_symlink() or not target.resolve().is_relative_to(parent)
    ):
        raise ValueError(f'Refusing to overwrite unmanaged {target}')
    release = parent / digest
    entry = source.get('entry', name)
    if target.is_file() and target.resolve() == release / entry:
        return
    parent.mkdir(parents=True, exist_ok=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent) as tmp:
        stage = Path(tmp)
        archive = stage / 'download'
        sha = hashlib.sha256()
        with urllib.request.urlopen(url, timeout=60) as response, archive.open('wb') as output:
            while chunk := response.read(1024 * 1024):
                sha.update(chunk)
                output.write(chunk)
        if sha.hexdigest() != digest:
            raise ValueError(f'SHA-256 mismatch for {name}')
        tree = stage / 'files'
        tree.mkdir()
        if 'entry' in source:
            with tarfile.open(archive, 'r:gz') as tar:
                for member in tar:
                    if member.isdir():
                        continue
                    path = tree / member.name
                    if not member.isfile() or not path.resolve().is_relative_to(tree):
                        raise ValueError('Unsafe release archive member')
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with tar.extractfile(member) as src, path.open('xb') as dst:
                        shutil.copyfileobj(src, dst)
                    path.chmod(member.mode & 0o755)
        else:
            archive.rename(tree / entry)
        (tree / entry).chmod(0o755)
        if not release.exists():
            tree.rename(release)
        link = stage / 'link'
        link.symlink_to(release / entry)
        link.replace(target)


if __name__ == '__main__':
    try:
        _install_release(sys.argv[1], Path(sys.argv[2]))
    except (OSError, ValueError, KeyError, tarfile.TarError) as exc:
        sys.exit(f'Cannot install language server: {exc}')
