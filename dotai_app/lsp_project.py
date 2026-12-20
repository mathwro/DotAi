"""Read-only project hints and an explicit, direct stdio navigation probe."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import signal
import subprocess
import threading
from urllib.parse import urlsplit
from urllib.request import url2pathname

from . import lsp_catalog, lsp_config, runtime, terminal

_SKIP = {'node_modules', 'vendor', 'dist', 'build', 'target', 'coverage', 'venv', 'env',
         '__pycache__', 'bin', 'obj', 'out', 'generated', 'third_party', 'site-packages'}
_TS = ('typescript', 'javascript')
_TIMEOUT = 30


def _files(file: Path | None, languages: dict) -> dict[str, Path]:
    extensions = {ext.lower(): lang for lang, spec in languages.items() for ext in spec['extensions']}

    def language(path):
        return extensions.get(path.name.lower()) or extensions.get(path.suffix.lower())

    cwd = Path.cwd()
    if file is not None:
        path = file.resolve()
        if not path.is_relative_to(cwd) or not path.is_file() or not language(path):
            raise runtime.DotAiError('Choose a supported source file inside the current project.')
        return {language(path): path}

    found = {}
    for directory, dirs, names in os.walk(cwd):
        root = Path(directory)
        dirs[:] = sorted(d for d in dirs if not d.startswith('.') and d.lower() not in _SKIP
                         and not (root / d).is_symlink() and (root / d).resolve() == root / d)
        for name in sorted(names):
            path = root / name
            lang = language(path)
            if name in ('package-lock.json', 'pnpm-lock.yaml', 'composer.lock', 'yarn.lock'):
                continue
            if lang and lang not in found and not name.startswith('.') and not name.endswith(
                ('.min.js', '.min.css', '.map', '.g.cs', '.generated.cs', '.d.ts')
            ) and not path.is_symlink() and path.is_file():
                found[lang] = path
    return found


def _parents(path: Path):
    cwd = Path.cwd().resolve()
    while path.is_relative_to(cwd):
        yield path
        if path == cwd:
            break
        path = path.parent


def _json(path: Path) -> dict:
    if not path.is_file() or path.stat().st_size > 2_000_000:
        raise ValueError('Expected a small JSON file')
    data = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(data, dict):
        raise ValueError('Expected an object')
    return data


def typescript_server(root: Path) -> str | None:
    """Use installed package metadata first. Do not execute tsc or guess at arbitrary ranges."""
    roots = list(_parents(root.resolve()))
    for installed in (True, False):
        for directory in roots:
            path = directory / ('node_modules/typescript/package.json' if installed else 'package.json')
            if not path.is_file() or not path.resolve().is_relative_to(Path.cwd().resolve()):
                continue
            try:
                package = _json(path)
            except (OSError, ValueError, RecursionError):
                return None
            version = package.get('version') if installed else next((
                deps['typescript'] for key in ('devDependencies', 'dependencies')
                if isinstance(deps := package.get(key), dict) and 'typescript' in deps
            ), None)
            if version is not None:
                match = re.fullmatch(r'[~^]?(\d{1,3})(?:\.(?:\d+|x)){0,2}(?:-[\w.-]+)?', str(version))
                if not match:
                    return None
                return 'typescript-native' if int(match[1]) >= 7 else 'typescript-language-server'
    return None


def suggest(selections, runner) -> int:
    languages = lsp_catalog.catalog()['languages']
    files = _files(None, languages)
    if not files:
        runner.say('No supported source files detected.')
    for lang, path in sorted(files.items()):
        server = (typescript_server(path.parent) if lang in _TS else None) or languages[lang]['servers'][0]
        current = selections.get(lang)
        action = 'selected' if current == server else terminal.command_hint(
            runner.manifest_path, f'lsp install {lang} --server {server}'
        )
        runner.say(f'{lang}: {server} ({action})')
    return 0


def _policy(agent: Path) -> dict:
    # Only ordinary boolean mappings are understood; never evaluate YAML tags or run omp in the project.
    policy = dict(enabled=True, projectConfig=True, localBinaries=True)
    for name in ('config.yml', 'config.yaml', 'settings.json'):
        path = agent / name
        if not path.is_file():
            continue
        text = path.read_text(encoding='utf-8-sig')
        if text.lstrip().startswith('{') or name == 'settings.json':
            settings = json.loads(text)
            nested = settings.get('lsp', {})
            for key in policy:
                policy[key] = settings.get('lsp.' + key, nested.get(key, True))
        else:
            inside = False
            for row in text.splitlines():
                row = row.partition('#')[0].rstrip()
                if not row:
                    continue
                key, _, value = row.partition(':')
                key = key.strip().strip('\"\'')
                if not row[0].isspace():
                    inside = key == 'lsp'
                    if inside and value.strip():
                        raise ValueError('Unsupported inline LSP settings')
                if inside or key.startswith('lsp.'):
                    key = key.removeprefix('lsp.')
                    if key in policy:
                        policy[key] = {'true': True, 'false': False}.get(value.strip().lower())
        if not all(isinstance(value, bool) for value in policy.values()):
            raise ValueError('Invalid LSP policy')
        break
    return policy


def _overrides(agent, policy, runner, executing):
    overrides = {}
    roots = [runtime.home_dir(), agent]
    if policy['projectConfig']:
        roots.extend([Path.cwd() / '.omp', Path.cwd()])
    for root in roots:
        for ext in ('yml', 'yaml', 'json'):
            for prefix in ('.lsp', 'lsp'):
                path = root / f'{prefix}.{ext}'
                if not path.is_file():
                    continue
                if ext != 'json':
                    if executing:
                        raise runtime.DotAiError('Cannot safely run a direct test with YAML LSP overrides; review them in OMP.')
                    runner.say('Review YAML LSP overrides in OMP; static checks only inspect JSON.')
                    continue
                data = _json(path)
                for name, spec in data.get('servers', data).items():
                    if isinstance(spec, dict):
                        overrides.setdefault(name, {}).update(spec)
    return overrides


def _binary(command, root, local, runner):
    bins = []
    if local:
        for folder in dict.fromkeys((root, Path.cwd())):
            if any((folder / f).is_file() for f in ('package.json', 'package-lock.json', 'yarn.lock', 'pnpm-lock.yaml')):
                bins.append(folder / 'node_modules/.bin')
            if any((folder / f).is_file() for f in ('pyproject.toml', 'ty.toml', 'requirements.txt', 'setup.py',
                                                    'setup.cfg', 'Pipfile', 'pyrightconfig.json', 'ruff.toml', '.ruff.toml')):
                bins.extend(folder / v / d for v in ('.venv', 'venv', '.env') for d in ('bin', 'Scripts'))
            if any((folder / f).is_file() for f in ('go.mod', 'go.sum', 'go.work')):
                bins.append(folder / 'bin')
    # Avoid shutil.which's implicit cwd search on Windows, even for PATH-only policy.
    for source, folders in [('project-local', bins), ('PATH', map(Path, runner.env['PATH'].split(os.pathsep)))]:
        for folder in folders:
            if not folder.is_absolute():
                continue
            for suffix in (('.exe', '.cmd', '.bat') if os.name == 'nt' else ('',)):
                path = folder / (command + suffix)
                if path.is_file():
                    if not os.access(path, os.X_OK):
                        raise ValueError(f'{source} {command} is not executable')
                    return path, source
    raise ValueError(f'missing {command}; check PATH and project dependencies')


def _resolve(lang, path, selections, catalog, runner, policy, overrides):
    choices = catalog['languages'][lang]['servers']
    project = typescript_server(path.parent) if lang in _TS else None
    if project and selections.get(lang, project) != project:
        runner.say(f'{lang}: project TypeScript needs {project}, not the managed {selections[lang]}.')
    preferred = project or selections.get(lang, choices[0])
    candidates = [preferred] if project or lang in selections else choices
    errors = []
    for name in candidates:
        spec = catalog['servers'][name]
        override = overrides.get(name, {})
        if override.get('disabled'):
            errors.append(f'{name} disabled by OMP configuration')
            continue
        if any(key in override and override[key] != spec[key] for key in ('command', 'args')):
            errors.append(f'{name} has a custom command; review it in OMP')
            continue
        markers = override.get('rootMarkers', spec['rootMarkers'])
        if not isinstance(markers, list) or not all(
            isinstance(m, str) and re.fullmatch(r'[\w.* -]+', m) and '..' not in m and '**' not in m
            for m in markers
        ):
            raise ValueError('unsupported project root markers')
        root = next((p for p in _parents(path.parent) if not markers or any(
            (p / m).exists() if '*' not in m else any(p.glob(m)) for m in markers
        )), None)
        if not root:
            errors.append(f'{name} missing root marker ({", ".join(markers)})')
            continue
        try:
            binary, source = _binary(spec['command'], root, policy['localBinaries'], runner)
        except ValueError as exc:
            errors.append(str(exc))
            continue
        runner.say(f'{lang}: {name} ({source}: {binary}); root {root}')
        if lang not in selections:
            runner.say(f'{lang}: not managed by DotAi.')
        if lang in _TS and not project:
            runner.say('TypeScript version unknown. Verify tsc is 7+ for native LSP, or use typescript-language-server for 6 and earlier.')
        elif len(choices) > 1 and not project:
            runner.say('Check alternate servers and actual precedence in OMP.')
        return root, [str(binary), *(str(os.getpid()) if arg == '$PID' else arg for arg in spec['args'])]
    raise ValueError('; '.join(errors))


def _settings(runner, *, executing=False):
    agent = lsp_config.agent_dir()
    try:
        policy = _policy(agent)
        if not policy['enabled']:
            raise runtime.DotAiError('lsp.enabled is false in user settings.')
        runner.say(f"User settings: lsp.localBinaries={policy['localBinaries']}, lsp.projectConfig={policy['projectConfig']}")
        return policy, _overrides(agent, policy, runner, executing)
    except (OSError, ValueError, AttributeError, RecursionError) as exc:
        raise runtime.DotAiError('Cannot interpret LSP settings; review your OMP profile and project overrides.') from exc


def check(selections, runner, file: Path | None = None) -> int:
    catalog = lsp_catalog.catalog()
    files = _files(file, catalog['languages'])
    runner.say('Static readiness only (one file per language); no server started or OMP session inspected.')
    if not files:
        runner.say('No supported source files detected. Specify a file to check.')
        return 1
    policy, overrides = _settings(runner)
    failed = False
    for lang, path in sorted(files.items()):
        try:
            _resolve(lang, path, selections, catalog, runner, policy, overrides)
        except ValueError as exc:
            runner.say(f'{lang}: {exc}')
            failed = True
    return int(failed)


class _ProtocolError(ValueError):
    """Only these protocol errors contain messages safe to display."""


def _send(proc, **message):
    data = json.dumps({'jsonrpc': '2.0', **message}).encode()
    proc.stdin.write(f'Content-Length: {len(data)}\r\n\r\n'.encode() + data)
    proc.stdin.flush()


def _request(proc, number, method, params):
    if params is None:
        _send(proc, id=number, method=method)
    else:
        _send(proc, id=number, method=method, params=params)
    while True:
        length = 0
        while (line := proc.stdout.readline(8192)) != b'\r\n':
            if not line.endswith(b'\n'):
                raise _ProtocolError(f'{method}: server stopped or sent invalid headers')
            if line.lower().startswith(b'content-length:'):
                length = int(line.split(b':', 1)[1])
        if not 0 < length <= 16 * 1024 * 1024:
            raise _ProtocolError(f'{method}: invalid or oversized response')
        reply = json.loads(proc.stdout.read(length))
        if 'id' not in reply:
            continue
        if 'method' in reply:
            if reply['method'] == 'workspace/configuration':
                _send(proc, id=reply['id'], result=[None] * len(reply['params']['items']))
            else:
                _send(proc, id=reply['id'], error={'code': -32601, 'message': 'Unsupported request'})
        elif reply['id'] == number:
            if 'error' in reply:
                raise _ProtocolError(f'{method}: server rejected request')
            return reply['result']


def _locations(result):
    locations = set()
    for item in ([result] if isinstance(result, dict) else result or []):
        uri = urlsplit(item.get('targetUri') or item['uri'])
        if uri.scheme != 'file' or uri.netloc not in ('', 'localhost'):
            continue
        path_part = uri.path
        if os.name == 'nt':
            # url2pathname recognizes a drive before percent-decoding the URL.
            path_part = re.sub(r'^/([A-Za-z])%3[Aa]/', r'/\1:/', path_part)
        path = Path(url2pathname(path_part))
        start = (item.get('targetSelectionRange') or item['range'])['start']
        if path.is_absolute() and type(start['line']) is int:
            locations.add((path.resolve(), start['line'] + 1))
    return locations


def _navigate(proc, root, document, position):
    # The TS wrapper's syntax-only startup server resolves imports to local aliases.
    wrapper = Path(proc.args[0]).stem == 'typescript-language-server'
    initialize = {
        'processId': os.getpid(), 'rootUri': root.as_uri(), 'capabilities': {},
        'workspaceFolders': [{'uri': root.as_uri(), 'name': root.name}],
    }
    if wrapper:
        initialize['initializationOptions'] = {'tsserver': {'useSyntaxServer': 'never'}}
    _request(proc, 1, 'initialize', initialize)
    _send(proc, method='initialized', params={})
    _send(proc, method='textDocument/didOpen', params={'textDocument': document})
    params = {'textDocument': {'uri': document['uri']}, 'position': position}
    definitions = _request(proc, 2, 'textDocument/definition', params)
    # Some servers exclude the queried occurrence. The TS wrapper instead
    # requires the references request to target the open document.
    locations = definitions if isinstance(definitions, list) else [definitions]
    if not wrapper and len(locations) == 1 and locations[0]:
        location = locations[0]
        params = {'textDocument': {'uri': location.get('targetUri') or location['uri']},
                  'position': (location.get('targetSelectionRange') or location['range'])['start']}
    references = _request(proc, 3, 'textDocument/references', {**params, 'context': {'includeDeclaration': False}})
    _request(proc, 4, 'shutdown', None)
    _send(proc, method='exit')
    return _locations(definitions), _locations(references)


def _probe(argv, runner, root, document, position):
    # Bound the entire exchange, including blocked writes and partial responses on Windows pipes.
    env = runner.env
    folder = Path(argv[0]).parent
    if folder.name in ('bin', 'Scripts') and (folder.parent / 'pyvenv.cfg').is_file():
        env = dict(env, VIRTUAL_ENV=str(folder.parent), PATH=str(folder) + os.pathsep + env['PATH'])
    proc = subprocess.Popen(argv, cwd=root, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, start_new_session=os.name != 'nt')
    results = []

    def exchange():
        try:
            results.append(_navigate(proc, root, document, position))
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError) as exc:
            results.append(exc)

    worker = threading.Thread(target=exchange, daemon=True)
    worker.start()
    try:
        worker.join(_TIMEOUT)
        if worker.is_alive():
            raise ValueError('server timed out during navigation or shutdown')
        if not results or isinstance(results[0], Exception):
            if results and isinstance(results[0], _ProtocolError):
                raise results[0]
            raise ValueError('server stopped or sent invalid LSP data')
        return results[0]
    finally:
        if results and isinstance(results[0], tuple):
            try:
                proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                pass
        if os.name == 'nt' and proc.poll() is None:
            try:
                taskkill = Path(os.environ['SystemRoot']) / 'System32/taskkill.exe'
                subprocess.run([str(taskkill), '/PID', str(proc.pid), '/T', '/F'], timeout=3,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except (OSError, subprocess.TimeoutExpired):
                pass
        elif os.name != 'nt':
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            except PermissionError:
                # macOS can deny signaling an exited group during child teardown.
                if proc.poll() is None:
                    raise
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=3)
        worker.join(1)
        if not worker.is_alive():
            proc.stdout.close()
            try:
                proc.stdin.close()
            except BrokenPipeError:
                pass


def _expected(value):
    name, _, line = value.rpartition(':')
    path = Path(name).resolve()
    if not path.is_relative_to(Path.cwd()) or not path.is_file() or not line.isdecimal() or int(line) < 1:
        raise ValueError('Expected an existing project file and a positive line number (FILE:LINE).')
    return path, int(line)


def test(selections, runner, file: Path, line: int, symbol: str, definition: str, reference: str) -> int:
    catalog = lsp_catalog.catalog()
    (lang, path), = _files(file, catalog['languages']).items()
    try:
        target, caller = _expected(definition), _expected(reference)
        if target[0] == caller[0]:
            raise ValueError('The reference must be in a different file from the definition.')
        text = path.read_text(encoding='utf-8-sig')
        lines = text.splitlines()
        if line < 1 or line > len(lines) or not symbol:
            raise ValueError('Choose a valid 1-based line and symbol.')
        row = lines[line - 1]
        matches = list(re.finditer(r'(?<!\w)' + re.escape(symbol) + r'(?!\w)', row))
        if len(matches) != 1:
            raise ValueError('Expected exactly one occurrence of the symbol on the specified line.')
        column = len(row[:matches[0].start()].encode('utf-16-le')) // 2
        root, argv = _resolve(lang, path, selections, catalog, runner, *_settings(runner, executing=True))
        runner.say('Direct stdio test (not OMP). The server may execute project code.')
        document = {'uri': path.as_uri(), 'languageId': {'.tsx': 'typescriptreact', '.jsx': 'javascriptreact'}.get(
            path.suffix, lang), 'version': 1, 'text': text}
        definitions, references = _probe(argv, runner, root, document, {'line': line - 1, 'character': column})
        if definitions != {target}:
            raise ValueError('Expected definition was missing or ambiguous.')
        if caller not in references:
            raise ValueError('Expected cross-file reference was not returned.')
        runner.say('Matched definition and requested cross-file reference; other references not verified.')
        return 0
    except OSError as exc:
        runner.say(f'Could not read the file or start/stop the language server: {exc.strerror} (errno {exc.errno}).')
    except subprocess.TimeoutExpired:
        runner.say('Timed out stopping the language server.')
    except ValueError as exc:
        runner.say(f'Navigation failed: {exc}')
    return 1
