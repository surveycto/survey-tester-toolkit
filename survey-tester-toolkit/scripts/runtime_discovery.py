"""Shared local package/runtime probes. No credentials or server calls. Original project setup code."""
import hashlib,json,os,re,shutil,subprocess,sys
from pathlib import Path
import paths
from iso_time import iso_datetime
from paths import PACKAGE, SetupError
SHARED_MODULES=tuple(paths.EDITION_INFO['required_modules'])
PYTHON_MODULES={role:tuple(mods) for role,mods in paths.EDITION_INFO['python_roles'].items()}


def package_files(package=PACKAGE):
    """Verify every packaged file against PACKAGE-FILES.json (written by the edition build)."""
    record = package / 'PACKAGE-FILES.json'
    if not record.is_file():
        return {'status': 'not_packaged', 'note': 'source tree: no build file list to compare'}
    try:
        data = json.loads(record.read_text(encoding='utf-8-sig'))
        files = data['files']
    except (OSError, ValueError, KeyError, TypeError):
        return {'status': 'component_missing'}
    for rel, expected in files.items():
        try:
            if hashlib.sha256((package / rel).read_bytes()).hexdigest() != expected:
                return {'status': 'component_identity_mismatch', 'file': rel}
        except OSError:
            return {'status': 'component_missing', 'file': rel}
    # Release files are checked byte for byte above. Anything else is reported, never ignored:
    # generated Python caches separately from other added files.
    extra = sorted(p.relative_to(package).as_posix() for p in package.rglob('*')
                   if p.is_file() and p.name != 'PACKAGE-FILES.json' and '__pycache__' not in p.parts
                   and p.relative_to(package).as_posix() not in files)
    caches = sorted(p.relative_to(package).as_posix() for p in package.rglob('__pycache__') if p.is_dir())
    if data.get('edition') != paths.EDITION:
        return {'status': 'edition_declaration_invalid'}
    result = {'status': 'verified', 'edition': data.get('edition'), 'files': len(files)}
    if data.get('candidate'):
        result['candidate'] = data['candidate']
    if extra:
        result['added_files'] = extra[:20]
        result['added_file_count'] = len(extra)
    if caches:
        result['generated_caches'] = caches[:20]
        result['note'] = ('release files unchanged; generated Python cache folders were added by running code '
                          'outside the documented invocation; they are not release files')
    return result


def shared_modules():
    missing = [m for m in SHARED_MODULES if not (paths.SCRIPTS / m).is_file()]
    return {'status': 'component_missing', 'missing': missing} if missing else {'status': 'verified'}


def local_call(args, timeout=8, env=None):
    safe = {'PATH', 'HOME', 'TMPDIR', 'TMP', 'TEMP', 'LANG', 'LC_ALL', 'SYSTEMROOT', 'WINDIR', 'LOCALAPPDATA', 'PROGRAMFILES', 'PROGRAMFILES(X86)'}
    source = os.environ if env is None else env
    result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            stdin=subprocess.DEVNULL, text=True, timeout=timeout, check=True,
                            env={k: v for k, v in source.items() if k.upper() in safe})
    return result.stdout.strip()


def bytecode_policy_status(python):
    try:
        data=json.loads(local_call([str(python), '-I', '-c',
            'import sys,sysconfig,json; from pathlib import Path; p=Path(sysconfig.get_path("purelib"))/"sfc_no_bytecode.pth"; '
            'print(json.dumps({"present":p.is_file(),"active":sys.dont_write_bytecode}))']))
        ok=data.get('present') is True and data.get('active') is True
        return {'status':'verified' if ok else 'runtime_bytecode_policy_missing',
                'action':None if ok else 'Rerun setup.py install to restore its bytecode policy.'}
    except (OSError,ValueError,subprocess.SubprocessError):
        return {'status':'runtime_bytecode_policy_unverified','action':'Check the selected runtime and rerun setup install.'}


def python_status(python, role, modules=()):
    if role not in PYTHON_MODULES:
        return {'status': 'not_included', 'role': role, 'edition': paths.EDITION}
    wanted = tuple(PYTHON_MODULES[role]) + tuple(modules)
    try:
        if not python or not Path(python).exists():
            raise OSError
        version = local_call([str(python), '-I', '-c', 'import sys; print(sys.version.split()[0])'])
        if not re.fullmatch(r'[0-9]+(?:\.[0-9]+)+(?:[A-Za-z0-9.-]*)', version):
            raise ValueError
    except (OSError, ValueError, subprocess.SubprocessError):
        return {'status': 'runtime_unavailable', 'path': str(python) if python else None}
    try:
        missing = json.loads(local_call([str(python), '-I', '-c', """
import importlib, json, sys
missing = []
for name in sys.argv[1:]:
    try:
        importlib.import_module(name)
    except Exception:
        missing.append(name)
print(json.dumps(missing))
""", *wanted]))
        if not isinstance(missing, list) or any(m not in wanted for m in missing):
            raise ValueError
    except (OSError, ValueError, subprocess.SubprocessError):
        return {'status': 'runtime_probe_failed', 'path': str(python)}
    if missing:
        return {'status': 'runtime_dependency_missing', 'path': str(python), 'missing': missing}
    return {'status': 'verified', 'path': str(python), 'version': version}


def runtime_python(home=None):
    runtime = paths.current_runtime(home)
    return str(paths.venv_python(runtime['path'])) if runtime else None


def require_python(config_path, role, *, current=False, home=None):
    """The package runtime's interpreter, verified for ``role``. Never falls back to PATH."""
    if role not in PYTHON_MODULES:
        raise ValueError('not_included')
    python = runtime_python(home)
    if python is None:
        raise ValueError('runtime_not_installed')
    status = python_status(python, role)
    if status['status'] != 'verified':
        raise ValueError(status['status'])
    if current and Path(sys.executable).absolute() != Path(status['path']).absolute():
        raise ValueError('configured_python_mismatch')
    return status['path']


BROWSER_CHECK = r"""
const path = require('node:path');
const {createRequire} = require('node:module');
const req = createRequire(path.resolve(process.argv[1], 'sfc-resolve.js'));
(async () => {
  const {chromium} = req('playwright-core');
  const version = req('playwright-core/package.json').version;
  const browser = await chromium.launch({
    channel: 'chrome', headless: true, timeout: 14000,
    args: ['--disable-background-networking', '--disable-component-update',
           '--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND']
  });
  try {
    const page = await browser.newPage();
    await page.route('**/*', route => route.abort());
    await page.setContent('<title>Local browser check</title>');
    if (await page.title() !== 'Local browser check') throw Error();
    console.log(JSON.stringify({playwright: version, chrome: browser.version()}));
  } finally { await browser.close(); }
})().catch(() => process.exitCode = 1);
"""


CHROME_PATHS = {
    'macos': ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
              '~/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'],
    'linux': ['/opt/google/chrome/chrome', '/usr/bin/google-chrome', '/usr/bin/google-chrome-stable'],
    'windows': [r'%PROGRAMFILES%\Google\Chrome\Application\chrome.exe',
                r'%PROGRAMFILES(X86)%\Google\Chrome\Application\chrome.exe',
                r'%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe'],
}


def chrome_installed(platform=None):
    for raw in CHROME_PATHS.get(paths.platform_name(platform), []):
        if Path(os.path.expandvars(os.path.expanduser(raw))).is_file():
            return True
    return False


def node_status(node):
    if not node:
        return {'status': 'node_not_found'}
    try:
        version = local_call([node, '--version'])
        major = int(re.fullmatch(r'v([0-9]+)\.[0-9]+\.[0-9]+', version).group(1))
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        return {'status': 'node_not_found', 'path': node}
    if major < paths.NODE_MIN:
        return {'status': 'node_version_unsupported', 'path': node, 'version': version,
                'required': '>= %d' % paths.NODE_MIN}
    return {'status': 'verified', 'path': node, 'version': version}


def browser_status(node, resolution, *, launch=True, browser_check=local_call, platform=None):
    """Node, the locked playwright-core and a local headless Chrome launch. No network page is opened."""
    status = node_status(node)
    if status['status'] != 'verified':
        return status
    detail = {'node': node, 'node_version': status['version']}
    try:
        if resolution is None:
            raise OSError
        version = local_call([node, '-e',
            "const req=require('node:module').createRequire(require('node:path').resolve(process.argv[1], 'resolve.js'));"
            "console.log(req('playwright-core/package.json').version)", str(resolution)])
    except (OSError, ValueError, subprocess.SubprocessError):
        return {'status': 'playwright_not_installed', **detail}
    detail['playwright'] = version
    if not chrome_installed(platform):
        return {'status': 'chrome_not_found', **detail, 'required': 'Google Chrome (stable channel)'}
    if not launch:
        return {'status': 'not_checked', **detail, 'note': 'local launch not attempted'}
    try:
        result = json.loads(browser_check([node, '-e', BROWSER_CHECK, str(resolution)], timeout=30))
        if result.get('playwright') != version or not result.get('chrome'):
            raise ValueError
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        return {'status': 'browser_launch_failed', **detail,
                'note': 'Local headless Chrome launch failed. Not an authentication result.'}
    return {'status': 'verified', **detail, 'chrome': result['chrome']}


def find_node(config=None):
    override = ((config or {}).get('runtime') or {}).get('node')
    if override:
        return str(Path(override).expanduser())
    runtime = paths.current_runtime()
    if runtime and runtime.get('node'):
        return runtime['node']
    return shutil.which('node')


def marker_details(state, markers, canonical_root=None):
    import datetime,socket
    details=[]
    for name in markers:
        candidates=[Path(state)/name] if state else []
        if canonical_root:candidates.append(Path(canonical_root)/name)
        path=next((p for p in candidates if p.is_file()),None)
        try:data=json.loads(path.read_text(encoding='utf-8-sig')) if path else {}
        except (OSError,ValueError):data={}
        age=None
        try:
            stamp=iso_datetime(data.get('time','').replace('Z','+00:00'))
            if stamp.tzinfo:age=max(0,int((datetime.datetime.now(datetime.timezone.utc)-stamp).total_seconds()))
        except (ValueError,TypeError):pass
        process='unknown'
        # os.kill(pid, 0) is a non-mutating probe only on POSIX.
        if os.name == 'posix' and data.get('host') == socket.gethostname() and type(data.get('pid')) is int and data['pid'] > 0:
            try:os.kill(data['pid'],0);process='alive'
            except ProcessLookupError:process='not_alive'
            except (PermissionError,OSError):pass
        details.append({'file':name,'stage':data.get('stage','unknown'),'time':data.get('time'),
                        'age_seconds':age,'pid':data.get('pid'),'same_host':data.get('host')==socket.gethostname() if data.get('host') else None,
                        'process_state':process,'restoration':'unverified; marker does not establish restoration'})
    return details
