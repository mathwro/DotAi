"""Opt-in server selection and package lifecycle. Project probes are separate."""

from __future__ import annotations

from copy import copy
import os
from pathlib import Path
import re

from . import lsp_catalog, lsp_config, lsp_project, manifest, packages, runtime, terminal


def _tool_runner(runner: runtime.Runner) -> runtime.Runner:
    # Keep counters, failures and update results on the original operation, but
    # don't leak tool-specific search paths to other stack operations.
    tools = copy(runner)
    # Global package operations must not load a project's npm/SDK configuration.
    tools.cwd = runtime.ROOT
    home = runtime.home_dir()
    paths = [home / '.dotnet' / 'tools', home / 'go' / 'bin']
    if runner.platform == 'macos':
        paths.extend(Path(prefix) / 'opt/llvm/bin' for prefix in ('/opt/homebrew', '/usr/local'))
    paths.extend(Path(entry) for entry in runner.env['PATH'].split(os.pathsep) if entry)
    cwd = Path.cwd()
    search = [str(p) for p in paths if p.is_absolute() and p != cwd
              and not {'node_modules', '.venv', 'venv'}.intersection(p.parts)
              and not (runner.platform == 'wsl' and str(p).startswith('/mnt/'))]
    tools.env = {**runner.env, 'PATH': os.pathsep.join(search), 'NoDefaultCurrentDirectoryInExePath': '1'}
    return tools


def _prerequisites(package: dict, runner: runtime.Runner) -> list[str]:
    missing = [name for name in package.get('requires', []) if not runner.tool_path(name)]
    # Java feature releases can have one to four components, unlike package semver.
    if 'minimumJava' in package and 'java' not in missing:
        minimum = package['minimumJava']
        version = re.search(r'(?m)^(?:openjdk|java) (\d+)(?:[.\s+]|$)', runner.output(['java', '--version']))
        if not version or int(version[1]) < minimum:
            missing.append(f'java >= {minimum}')
    for key, binary in (('minimumNode', 'node'), ('minimumDotnet', 'dotnet')):
        minimum = package.get(key)
        if minimum and binary not in missing:
            ok, _ = packages.package_version_check({'minimumVersion': minimum}, runner, [binary, '--version'])
            if not ok:
                missing.append(f'{binary} >= {minimum}')
    return missing


def health(selections: dict, runner: runtime.Runner) -> int:
    tools = _tool_runner(runner)
    unhealthy = 0
    for package in lsp_catalog.packages(selections, tools):
        missing = _prerequisites(package, tools)
        installed = not missing and packages.package_check(package, tools)
        detail = f"; requires {', '.join(missing)}" if missing else ''
        runner.say(f"{terminal.badge('OK' if installed else 'MISSING')} {package['name']}{detail}")
        unhealthy += not installed
    return unhealthy + lsp_config.health(selections, runner)


def reconcile(selections: dict, runner: runtime.Runner, mode: str, force: bool = False) -> int:
    tools = _tool_runner(runner)
    before = len(runner.failures)
    ready = []
    servers = lsp_catalog.catalog()['servers']
    targets = {servers[server]['package']: lang for lang, server in selections.items()}
    for package in lsp_catalog.packages(selections, tools):
        target = targets[package['name']]
        missing = _prerequisites(package, tools)
        if runner.dry_run:
            missing = [m for m in missing if m.split()[0] not in runner.planned_tools]
        if missing:
            detail = f"{package['name']} requires {', '.join(missing)}; install prerequisites and retry"
            runner.say(f"{terminal.badge('MISSING')} {detail}")
            runner.failures.append(detail)
            if mode == 'update' and not runner.dry_run:
                runner.update_failed('lsp', target)
            continue
        ready.append({**package, 'language': target})
    packages.reconcile_packages({'packages': ready}, tools, 'install' if mode == 'apply' else mode,
                                force, section='lsp')
    runner.planned_steps = tools.planned_steps
    if len(runner.failures) == before:
        lsp_config.reconcile(selections, runner)
        if mode == 'update' and not runner.dry_run and len(runner.failures) > before:
            for language in selections:
                runner.update_failed('lsp', language)
    return len(runner.failures) - before


def _recommended(language: str) -> str:
    choices = lsp_catalog.catalog()['languages'][language]['servers']
    if 'typescript-native' in choices:
        local = lsp_project.typescript_server(Path.cwd())
        if local:
            return local
    return choices[0]


def recommendations(selections: dict, runner: runtime.Runner) -> None:
    for language, selected in selections.items():
        suggested = _recommended(language)
        if suggested != selected:
            hint = terminal.command_hint(runner.manifest_path, f'lsp install {language} --server {suggested}')
            runner.say(f'LSP {language}: keeping {selected}. To switch: {hint}')


def _list(selections: dict, runner: runtime.Runner) -> None:
    data = lsp_catalog.catalog()
    for language, entry in data['languages'].items():
        suggested = _recommended(language)
        for name in entry['servers']:
            server = data['servers'][name]
            package = data['packages'][server['package']]
            found = runner.tool_path(server['command'])
            state = 'detected' if found else 'available' if runtime.selected(package['install'], runner.platform) else 'unsupported'
            if selections.get(language) == name:
                state = 'selected, ' + ('detected' if found else 'missing')
            preferred = ' (recommended)' if name == suggested else ''
            runner.say(f'{language}: {name}{preferred} — {state}')


def command(args, stack: dict, runner: runtime.Runner) -> int:
    selections = stack.get('lsp', {})
    if args.action == 'list':
        _list(selections, _tool_runner(runner))
        return 0
    if args.action == 'suggest':
        return lsp_project.suggest(selections, runner)
    if args.action == 'check':
        return lsp_project.check(selections, _tool_runner(runner), args.file)
    if args.action == 'test':
        return lsp_project.test(selections, _tool_runner(runner), args.file, args.line, args.symbol,
                                args.definition, args.reference)
    if 'managedSections' in stack and 'lsp' not in stack['managedSections']:
        raise runtime.DotAiError('This manifest does not manage lsp')
    installing = args.action == 'install'
    if installing and args.server is not None and len(args.languages) != 1:
        raise runtime.DotAiError('--server requires a single language')
    updated = selections.copy()
    for language in dict.fromkeys(args.languages):
        if language not in lsp_catalog.catalog()['languages']:
            raise runtime.DotAiError(f'Unknown language {language}; see dotai lsp list')
        if installing:
            updated[language] = args.server if args.server is not None else selections.get(language) or _recommended(language)
        elif language in updated:
            del updated[language]
        else:
            raise runtime.DotAiError(f'{language} is not selected')
    if updated != selections:
        candidate = {**stack, 'lsp': updated}
        if runner.dry_run:
            if candidate.get('ompRouting') == {}:
                candidate['ompRouting'] = None
            manifest.validate_manifest(candidate)
        else:
            manifest.write_manifest(args.manifest, candidate, backup=True)
        for language in dict.fromkeys(args.languages):
            runner.say(f"{'Preview' if runner.dry_run else 'Saved'}: {language}: {updated.get(language, 'unmanaged')}")
    if not installing:
        runner.say('Installed tools and OMP settings are unchanged.')
        return 0
    selected = {lang: updated[lang] for lang in args.languages}
    if reconcile(selected, runner, 'apply'):
        runner.say('Resolve the errors and retry: ' + terminal.command_hint(runner.manifest_path, 'apply', 'lsp'))
        return 1
    if not runner.dry_run:
        runner.say('Reload LSP configuration in OMP or restart OMP after PATH changes.')
    return 0
