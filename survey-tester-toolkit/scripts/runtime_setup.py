"""Shared local runtime installation and host entry points. Original project setup code; no server setup."""
import argparse,datetime,json,os,re,shutil,subprocess,sys
from pathlib import Path
import paths

def emit(data, code=0):
    sys.stdout.write(json.dumps(data, indent=2) + '\n')
    sys.exit(code)


def probe_python(path):
    """(major, minor, micro) of an interpreter, or None. Runs isolated, captures nothing else."""
    try:
        out = subprocess.run([str(path), '-I', '-c', 'import sys; print("%d.%d.%d" % sys.version_info[:3])'],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                             text=True, timeout=10, check=True).stdout.strip()
        return tuple(int(x) for x in re.fullmatch(r'(\d+)\.(\d+)\.(\d+)', out).groups())
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        return None


def suitable(version):
    return version is not None and paths.PYTHON_MIN <= version[:2]


def find_python(explicit=None):
    """Use the starting interpreter unless the caller explicitly selects another."""
    python = str(Path(explicit or sys.executable).absolute())
    version = probe_python(python) if explicit else tuple(sys.version_info[:3])
    checked = [{'path': python, 'version': '.'.join(map(str, version)) if version else None}]
    return (python, version, checked) if suitable(version) else (None, None, checked)


MINIMUM = '%d.%d' % paths.PYTHON_MIN
SOURCES = ('Install only from the default registries or the publisher\'s own installer, or from a mirror or cache '
           'the tester\'s organisation provides; never a third-party mirror, a portable download or anything that '
           'needs administrator rights. If installing is blocked, do not look for another way: see "Where software '
           'comes from" in references/setup.md.')
PYTHON_ADVICE = ('Use any local Python %s or later and rerun setup with it. If this computer has none, '
                 'recommend Python 3.12 and ask the tester before installing anything. '
                 '3.9 and 3.12 are tested. ' % MINIMUM) + SOURCES


def require_supported_python():
    if not suitable(sys.version_info[:3]):
        emit({'status': 'python_version_unsupported', 'category': 'missing_software',
              'running': sys.version.split()[0], 'required': '>= %s' % MINIMUM, 'action': PYTHON_ADVICE}, 2)


def browser_routes(result):
    """The ways a case can be entered on this computer, in the order to prefer them. Offline; opens nothing live."""
    checks = result.get('checks') or {}
    configured = (result.get('capabilities') or {}).get('configured_browser')
    window = (checks.get('browser_runtime') or {}).get('status') or 'not_checked'
    disabled = configured == 'disabled' or window == 'disabled'
    return {
        'preferred_order': ['connected_browser', 'packaged_window', 'by_hand'],
        'connected_browser': {'status': 'disabled' if configured == 'disabled' else 'check_via_host',
                              'means': 'a browser already connected to the assistant',
                              'next': 'Look at the browser tools this session has. When one can open and operate a page, use '
                                      'it and do not ask for Node.js or Chrome.',
                              'when_none': 'Tell the tester, before the plan, what they can switch on in the application they '
                                           'are using so that nothing needs installing. If you cannot tell what it offers, '
                                           'say so and ask whether its settings mention a built-in browser or browser control.'},
        'packaged_window': {'status': 'usable' if window == 'verified' and not disabled else
                            'not_tested_here' if window == 'not_checked' and not disabled else 'not_usable',
                            'reason': window,
                            'reason_note': 'The check stopped at the first problem. Say nothing about other software it did '
                                           'not reach.', 'means': 'the separate browser window in this package',
                            'next': 'Only when no browser is connected. On Windows also run browser-host folder-check PROJECT.'},
        'by_hand': {'status': 'usable_if_the_tester_agrees',
                    'means': 'the tester enters each case in any browser from an entry sheet'},
        'none': 'When no route is usable or wanted, the profile test can finish without the browser (references/reporting.md). '
                'run_record.py readiness records the usable routes and prints what to tell the tester when none can be driven '
                'from this session: that the test can still be completed, and the choices.',
        'say_before_the_plan': 'Tell the tester which of these is usable here before writing the plan (with when_none if no '
                               'browser is connected), and name the '
                               'chosen one in the plan as browser_route in CAPABILITIES.json.'}


def cmd_check(args):
    require_supported_python()
    import discover
    project = Path(args.project).absolute() if args.project else Path.cwd()
    try:
        result = discover.discover_project(project, launch=not args.no_launch)
    except paths.SetupError as error:
        emit({'status': str(error), 'category': 'configuration'}, 1)
    result.update(version=paths.VERSION, edition=paths.EDITION, candidate=paths.EDITION_INFO.get('candidate'))
    # The summary uses the check's own word when the packaged browser was not checked (a Python-only install).
    capabilities = result.get('capabilities') or {}
    browser_check = (result.get('checks') or {}).get('browser_runtime') or {}
    if capabilities.get('packaged_browser') == 'pending' and browser_check.get('status') in ('not_checked', 'disabled'):
        capabilities['packaged_browser'] = browser_check['status']
    result['browser_routes'] = browser_routes(result)
    result['project'] = str(project)
    result['setup_python'] = {'path': sys.executable, 'version': sys.version.split()[0],
                              'tested': sys.version_info[:2] in paths.PYTHON_TESTED}
    if args.out:
        from durable_state import write_json
        write_json(args.out, result, exclusive=True)
    emit(result)


def run_logged(cmd, log, cwd=None, timeout=900):
    """Run an installer step with output to a local log. Returns True on success."""
    env = {k: v for k, v in os.environ.items() if k not in {'PYTHONPATH', 'PYTHONHOME', 'PIP_REQUIRE_VIRTUALENV'}}
    with open(log, 'a', encoding='utf-8') as stream:
        stream.write('\n$ ' + ' '.join('"%s"' % c if ' ' in c else c for c in cmd) + '\n')
        stream.flush()
        try:
            proc = subprocess.run(cmd, stdout=stream, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                  cwd=cwd, env=env, timeout=timeout)
        except (OSError, subprocess.SubprocessError):
            return False
    return proc.returncode == 0


def installation_failed(stage, runtime, log, extra=None):
    record = {'status': 'installation_failed', 'stage': stage, 'runtime_id': runtime.name,
              'time': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'log': str(log)}
    try:
        (runtime / 'install-failed.json').write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
    except OSError:
        pass
    emit({**record, 'category': 'installation', **(extra or {}),
          'ready': False, 'action': ('Run setup.py install --reinstall with the same offline cache options to repair the browser runtime.'
                                     if stage == 'verify_browser_runtime' else
                                     'See the local install log, fix the cause, and rerun setup install. ' + SOURCES)}, 1)


def install_runtime_policy(python):
    """Every runtime invocation, including imported session scripts, keeps package bytes unchanged."""
    result = subprocess.run([str(python), '-I', '-c', 'import sysconfig; print(sysconfig.get_path("purelib"))'],
                            capture_output=True, text=True, check=True)
    site = Path(result.stdout.strip())
    if not site.resolve().is_relative_to(Path(python).absolute().parent.parent.resolve()) or not site.is_dir():
        raise ValueError('runtime_site_packages_unavailable')
    (site / 'sfc_no_bytecode.pth').write_text('import sys; sys.dont_write_bytecode = True\n', encoding='utf-8')
    return site / 'sfc_no_bytecode.pth'


def cmd_install(args):
    require_supported_python()
    python, version, checked = find_python(args.python)
    if python is None:
        emit({'status': 'python_version_unsupported' if checked else 'python_not_found',
              'category': 'missing_software', 'checked': checked, 'required': '>= %s' % MINIMUM,
              'action': PYTHON_ADVICE, 'ready': False}, 2)
    home = paths.user_home()
    runtime = paths.runtime_root(home) / paths.runtime_id(version)
    existing = paths.current_runtime(home)
    if existing and Path(existing['path']) == runtime and not args.reinstall:
        reused = True
    else:
        reused = False
        if runtime.exists():
            # Only ever our own runtime directory under the package home.
            if runtime.parent != paths.runtime_root(home):
                emit({'status': 'installation_failed', 'stage': 'runtime_location', 'category': 'installation'}, 1)
            shutil.rmtree(runtime)
        runtime.mkdir(parents=True)
        log = runtime / 'install.log'
        venv = runtime / 'python'
        if not run_logged([python, '-m', 'venv', str(venv)], log):
            installation_failed('create_virtual_environment', runtime, log)
        vpy = str(paths.venv_python(runtime))
        pip = [vpy, '-m', 'pip', 'install', '--require-hashes', '--no-deps', '--only-binary', ':all:',
               '--disable-pip-version-check', '--no-input']
        for lock in paths.requirement_locks():
            pip += ['-r', str(lock)]
        if args.wheelhouse:
            pip += ['--no-index', '--find-links', str(Path(args.wheelhouse).absolute())]
        if not run_logged(pip, log):
            installation_failed('python_packages', runtime, log)
    import discover
    vpy = paths.venv_python(runtime)
    install_runtime_policy(vpy)
    roles = {role: discover.python_status(vpy, role) for role in discover.PYTHON_MODULES}
    if any(r['status'] != 'verified' for r in roles.values()):
        if not reused:
            installation_failed('verify_imports', runtime, runtime / 'install.log',
                                {'roles': {k: v['status'] for k, v in roles.items()}})
        emit({'status': 'runtime_dependency_missing', 'category': 'installation', 'ready': False,
              'action': 'Rerun setup install --reinstall.'}, 1)
    node = npm = None
    browser_issue = None
    if not args.skip_browser:
        node = args.node or shutil.which('node')
        if not node or discover.node_status(node)['status'] != 'verified':
            browser_issue = 'node_not_found_or_unsupported'
        else:
            node = str(Path(node).absolute())
            npm = shutil.which('npm', path=str(Path(node).parent) + os.pathsep + os.environ.get('PATH', ''))
    upgrade_browser = reused and not args.skip_browser and existing.get('browser_runtime') == 'skipped'
    if not args.skip_browser and not browser_issue and (not reused or upgrade_browser):
        log = runtime / 'install.log'
        nodedir = runtime / 'node'
        nodedir.mkdir(exist_ok=True)
        for name in ('package.json', 'package-lock.json'):
            shutil.copyfile(paths.RUNTIME_SPEC / 'node' / name, nodedir / name)
        npm_command = [npm]
        if npm and os.name == 'nt':
            # npm.cmd is a shell wrapper. Pass paths and arguments directly to Node.
            cli = Path(npm).parent / 'node_modules' / 'npm' / 'bin' / 'npm-cli.js'
            if cli.is_file():
                npm_command = [node, str(cli)]
        cmd = [*npm_command, 'ci', '--ignore-scripts', '--no-audit', '--no-fund']
        if args.npm_cache:
            cmd += ['--offline', '--cache', str(Path(args.npm_cache).absolute())]
        if not npm or not run_logged(cmd, log, cwd=str(nodedir)):
            browser_issue = 'node_packages_unavailable'
    browser = {'status': 'disabled'}
    if not args.skip_browser and not browser_issue:
        browser = discover.browser_status(node, runtime / 'node', launch=not args.no_launch)
        lock = json.loads((paths.RUNTIME_SPEC / 'node' / 'package-lock.json').read_text(encoding='utf-8-sig'))
        if browser.get('playwright') != lock['packages']['node_modules/playwright-core']['version']:
            browser_issue = 'verify_browser_runtime'
    if browser_issue:
        node = None
        action = ('The packaged browser needs Node.js 18 or later. If the tester wants it, they install Node.js and '
                  'rerun setup.py install. ' + SOURCES
                  if browser_issue == 'node_not_found_or_unsupported'
                  else 'Run setup.py install --reinstall to repair the packaged browser.')
        browser = {'status': 'skipped', 'reason': browser_issue,
                   'action': 'The Python runtime is ready. Use the configured browser or add the packaged browser. ' + action}
    if not reused or upgrade_browser or browser_issue:
        record = {'status': 'installed', 'runtime_id': runtime.name, 'package_version': paths.VERSION,
                  'edition': paths.EDITION,
                  'created': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                  'base_python': python, 'python_version': '.'.join(map(str, version)),
                  'node': node, 'browser_runtime': 'installed' if node else 'skipped',
                  'lock_sha256': paths.lock_digest(), 'platform': paths.platform_name()}
        temp = runtime / 'runtime.json.tmp'
        temp.write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
        temp.replace(runtime / 'runtime.json')
        (runtime / 'install-failed.json').unlink(missing_ok=True)
    emit({'status': 'installed', 'reused': reused, 'ready': True, 'runtime': str(runtime),
          'edition': paths.EDITION, 'routes_included': list(paths.ROUTES_INCLUDED),
          'python': str(vpy), 'python_version': '.'.join(map(str, version)),
          'python_tested': version[:2] in paths.PYTHON_TESTED,
          'warnings': ['This newer Python has not been tested; use Python 3.12 if a dependency cannot be installed.'] if version[:2] >= (3,14) else [],
          'roles': {k: v['status'] for k, v in roles.items()},
          'browser_runtime': browser, 'platform': paths.platform_name(),
          'platform_tested': paths.platform_name() == 'macos'})


def cmd_python(args):
    require_supported_python()
    import discover
    if args.role not in discover.PYTHON_MODULES:
        emit({'status': 'not_included', 'role': args.role, 'edition': paths.EDITION,
              'note': 'This role is not part of this edition.'}, 1)
    try:
        python = discover.require_python(None, args.role)
        if args.path_only:
            sys.stdout.write(python + '\n')
            sys.exit(0)
        emit({'status': 'verified', 'python': python})
    except ValueError as error:
        emit({'status': str(error), 'category': discover.CATEGORY.get(str(error), 'installation'),
              'action': 'Run setup install.'}, 1)


def cmd_browser_host(args):
    """Use the installed package runtime from an unrelated desktop terminal."""
    require_supported_python()
    import discover
    runtime = paths.current_runtime()
    if not runtime or runtime.get('browser_runtime') != 'installed':
        emit({'status': 'browser_runtime_required', 'action': 'Run setup.py install to install the browser runtime.'}, 1)
    node = runtime.get('node')
    if discover.node_status(node)['status'] != 'verified':
        emit({'status': 'configured_node_unavailable', 'action': 'Run setup.py install --node PATH --reinstall.'}, 1)
    directory = runtime['path'] / 'node'
    env = {**os.environ, 'SFC_PLAYWRIGHT_DIR': str(directory),
           'SFC_BROWSER_PYTHON': str(paths.venv_python(runtime['path']))}
    host = Path(__file__).resolve().with_name('browser_host.mjs')
    cmd = [node, str(host), args.action, str(Path(args.project).absolute()), *args.arguments]
    if args.action == 'install-site-engine':
        cmd = [node, str(directory / 'node_modules/playwright-core/cli.js'), 'install', 'chromium', '--no-shell']
    try:
        if os.name == 'nt':
            sys.exit(subprocess.run(cmd, env=env).returncode)
        os.execve(node, cmd, env)
    except OSError:
        emit({'status': 'browser_runtime_launch_failed'}, 1)
