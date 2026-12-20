"""Live installer checks for disposable CI machines. System package managers are real."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotai_app import runtime

# Files, call site, symbol, expected definition. Lines are one-based.
PYTHON = ({'pyproject.toml': '', 'core.py': 'def twice(n: int) -> int:\n    return n * 2\n',
           'main.py': 'from core import twice\nanswer = twice(21)\n'}, 'main.py:2', 'twice', 'core.py:1')
TYPESCRIPT = ({'tsconfig.json': '{}', 'core.ts': 'export function twice(n: number) { return n * 2; }\n',
               'main.ts': 'import { twice } from "./core";\nconst answer = twice(21);\n'},
              'main.ts:2', 'twice', 'core.ts:1')
SMOKE = {
    'ty': PYTHON,
    'typescript-native': TYPESCRIPT,
    'bashls': ({'core.sh': 'twice() { echo $((2 * $1)); }\n',
                'main.sh': '#!/bin/bash\nsource ./core.sh\ntwice 21\n'}, 'main.sh:3', 'twice', 'core.sh:1'),
    'marksman': ({'.marksman.toml': '', 'target.md': '# Target\n', 'main.md': '[[target]]\n'},
                 'main.md:1', 'target', 'target.md:1'),
}
NAVIGATION = {**SMOKE, 'pyright': PYTHON, 'typescript-language-server': TYPESCRIPT}


def navigate(run, project, server, env):
    files, caller, symbol, definition = NAVIGATION[server]
    for name, text in files.items():
        (project / name).write_text(text, encoding='utf-8')
    if server == 'bashls':
        (project / '.git').mkdir()
    if server == 'typescript-language-server':
        subprocess.run([shutil.which('npm'), 'install', '--ignore-scripts', '--no-save', 'typescript@6'],
                       cwd=project, env=env, timeout=120, check=True)
    file, line = caller.split(':')
    run('lsp', 'check', file)
    run('lsp', 'test', file, '--line', line, '--symbol', symbol,
        '--definition', definition, '--reference', caller)


def verify(home, language, server, github_token=None):
    stack = home / 'stack.json'
    shutil.copyfile(ROOT / 'stack.example.json', stack)
    project = home / 'project'
    project.mkdir()
    env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), DOTAI_HOME=str(home),
               DOTAI_STATE_DIR=str(home / 'state'), XDG_STATE_HOME=str(home / 'state'),
               PI_CODING_AGENT_DIR=str(home / 'agent'), DOTAI_NO_UPDATE_CHECK='1',
               UV_TOOL_DIR=str(home / 'tools'), UV_TOOL_BIN_DIR=str(home / '.local/bin'),
               DOTNET_CLI_HOME=str(home), GOPATH=str(home / 'go'),
               NPM_CONFIG_PREFIX=str(home / 'npm' if os.name == 'nt' else home / '.local'),
               PATH=str(home / 'npm') + os.pathsep + os.environ['PATH'], NO_COLOR='1')

    def run(*args):
        command = [sys.executable, ROOT / 'dotai.py', '--manifest', stack, *args]
        child_env = env
        if github_token and (args[:2] == ('lsp', 'install') or args[0] == 'update'):
            child_env = dict(env, DOTAI_LSP_GITHUB_TOKEN=github_token)
        result = subprocess.run(command, cwd=project, env=child_env, timeout=600,
                                stdout=subprocess.PIPE, encoding='utf-8', errors='replace')
        print(result.stdout, end='', flush=True)
        result.check_returncode()
        return result.stdout

    install = ('lsp', 'install', language, '--server', server)
    run(*install)
    saved = stack.read_bytes()
    if json.loads(saved)['lsp'] != {language: server}:
        raise ValueError('Wrong server selection')
    run('status', '--only', 'lsp')
    if '[RUN]' in run(*install) or stack.read_bytes() != saved:
        raise ValueError('Repeated install was not idempotent')
    run('update', '--only', 'lsp')
    run('status', '--only', 'lsp', '--target', language)
    if server in NAVIGATION:
        navigate(run, project, server, env)
    run('lsp', 'remove', language)
    if json.loads(stack.read_bytes()).get('lsp'):
        raise ValueError('Removal left managed servers')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--full', action='store_true', help='Exercise every catalog server')
    args = parser.parse_args()
    catalog = json.loads((ROOT / 'lsp-recommendations.json').read_bytes())
    languages = {}
    for language, entry in catalog['languages'].items():
        for server in entry['servers']:
            languages.setdefault(server, language)
    # Keep the job credential out of server processes and ecosystem installers.
    token = os.environ.pop('DOTAI_LSP_GITHUB_TOKEN', None)
    platform = runtime.detect_platform()
    failures = []
    for server in catalog['servers'] if args.full else SMOKE:
        print(f'::group::{server}', flush=True)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                package = catalog['packages'][catalog['servers'][server]['package']]
                steps = runtime.selected(package['install'], platform) if 'release' in package else []
                github_release = 'github' in package.get('release', {}) and any(
                    '{repo}/dotai_app/lsp_catalog.py' in step for step in steps
                )
                verify(Path(tmp).resolve(), languages[server], server, token if github_release else None)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
            print(f'::error::{server}: {exc}', flush=True)
            failures.append(server)
        finally:
            print('::endgroup::', flush=True)
    if failures:
        sys.exit('Failed servers: ' + ', '.join(failures))


if __name__ == '__main__':
    main()
