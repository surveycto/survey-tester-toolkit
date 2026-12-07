"""Package-relative components and stable per-user locations.

Kept importable by any Python 3.8+ so that setup can explain an incompatible
interpreter instead of failing on syntax. Nothing here reads credentials or
contacts a network service.
"""
import hashlib
import json
import os
import re
import sys
from pathlib import Path

APP = 'surveycto-study-form-check'
VERSION = '0.4.25'
PACKAGE = Path(__file__).resolve().parent.parent
SCRIPTS = PACKAGE / 'scripts'
VENDOR = PACKAGE / 'vendor'
RUNTIME_SPEC = PACKAGE / 'runtime'
EDITION_FILE = PACKAGE / 'edition.json'
ALL_ROUTES = ('browser',)


def _edition():
    """The installed edition declaration. It can only narrow what the package contains."""
    try:
        info = json.loads(EDITION_FILE.read_text(encoding='utf-8-sig'))
        if (info.get('format') != 'sfc-edition/1' or info.get('version') != VERSION
                or not isinstance(info.get('routes'), list) or set(info['routes']) - set(ALL_ROUTES)):
            raise ValueError
    except (OSError, ValueError, AttributeError):
        return {'edition': 'unknown', 'routes': [], 'not_included': {}, 'python_roles': {},
                'requirements': [], 'invalid': True}
    return info


EDITION_INFO = _edition()
EDITION = EDITION_INFO['edition']
ROUTES_INCLUDED = tuple(EDITION_INFO['routes'])


def route_included(route):
    """True only when the route's code ships in this package and the edition declares it."""
    return route in ROUTES_INCLUDED


def extension(name):
    """The module for an edition extension, or None.

    An extension is loaded only when this package's edition.json declares it and its file is in
    this package's scripts folder. This edition declares none and ships none of their files;
    configuration cannot add one.
    """
    spec = (EDITION_INFO.get('extensions') or {}).get(name)
    if not spec or not (SCRIPTS / (spec['module'] + '.py')).is_file():
        return None
    import importlib
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    return importlib.import_module(spec['module']), spec


def not_included_reason(route):
    return (EDITION_INFO.get('not_included') or {}).get(route) or (
        'This route is not part of the %s edition of the package.' % EDITION)

# Tested versions. Python older than MIN cannot run the components.
PYTHON_MIN = (3, 9)
PYTHON_TESTED = ((3, 9), (3, 12))
NODE_MIN = 18


SERVER_NAME = re.compile(r'[a-z0-9][a-z0-9-]*')
ID_TEXT = re.compile(r'[A-Za-z][A-Za-z0-9_-]*')


class SetupError(ValueError):
    """A fixed, nonsecret setup category."""


def platform_name(platform=None):
    platform = platform or sys.platform
    if platform == 'darwin':
        return 'macos'
    if platform.startswith('win'):
        return 'windows'
    if platform.startswith('linux'):
        return 'linux'
    return platform


def _default_home(env, platform):
    name = platform_name(platform)
    home = Path(env.get('HOME') or Path.home())
    if name == 'macos':
        return home / 'Library' / 'Application Support' / APP
    if name == 'windows':
        base = env.get('LOCALAPPDATA') or str(home / 'AppData' / 'Local')
        return Path(base) / APP
    base = env.get('XDG_DATA_HOME') or str(home / '.local' / 'share')
    return Path(base) / APP


def _read_toml(path):
    from toml_reader import tomllib  # no installed package needed: setup reads configuration first
    try:
        return tomllib.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError, UnicodeDecodeError):
        raise SetupError('institutional_configuration_invalid') from None


INSTITUTION_KEYS = {
    'defaults': {'server': str, 'group_id': int, 'id_prefix': str, 'id_pattern': str},
    'paths': {'home': str, 'state_root': str},
}


def institutional(env=None, platform=None):
    """Optional institution-wide defaults.

    Location: SCTO_SFC_INSTITUTION_CONFIG, else ``institution.toml`` in the
    default per-user home. Only documented, nonsecret keys are accepted.
    """
    env = os.environ if env is None else env
    explicit = env.get('SCTO_SFC_INSTITUTION_CONFIG')
    path = Path(explicit).expanduser() if explicit else _default_home(env, platform) / 'institution.toml'
    if not path.is_file():
        if explicit:
            raise SetupError('institutional_configuration_unavailable')
        return {'source': None}
    data = _read_toml(path)
    result = {'source': str(path.absolute())}
    for section, keys in INSTITUTION_KEYS.items():
        values = data.get(section, {})
        if not isinstance(values, dict) or set(values) - set(keys):
            raise SetupError('institutional_configuration_invalid')
        for key, kind in keys.items():
            if key in values:
                value = values[key]
                if type(value) is not kind or (kind is str and not value.strip()):
                    raise SetupError('institutional_configuration_invalid')
                result[section + '.' + key] = value
    if set(data) - set(INSTITUTION_KEYS):
        raise SetupError('institutional_configuration_invalid')
    base = path.parent
    for key in ('paths.home', 'paths.state_root'):
        if key in result:
            result[key] = str((base / Path(result[key]).expanduser()).absolute())
    return result


def user_home(env=None, platform=None):
    """Stable per-user location for runtimes, profiles and shared target state."""
    env = os.environ if env is None else env
    if env.get('SCTO_SFC_HOME'):
        return Path(env['SCTO_SFC_HOME']).expanduser().absolute()
    inst = institutional(env, platform)
    if inst.get('paths.home'):
        return Path(inst['paths.home'])
    return _default_home(env, platform).absolute()


def requirement_locks():
    """The Python lock files this edition installs, in order."""
    return [PACKAGE / rel for rel in EDITION_INFO.get('requirements') or ['runtime/requirements.lock']]


def lock_digest():
    digest = hashlib.sha256()
    names = [str(p.relative_to(RUNTIME_SPEC)) for p in requirement_locks()] + ['node/package-lock.json']
    for name in names:
        digest.update(name.encode() + b'\0' + (RUNTIME_SPEC / name).read_bytes())
    return digest.hexdigest()


def runtime_id(version_info):
    """Runtimes are per version, edition and lock; shared target state is not (see state_root)."""
    return '%s%d.%d-%s' % (runtime_prefix(), version_info[0], version_info[1], lock_digest()[:12])


def runtime_prefix():
    candidate = EDITION_INFO.get('candidate')
    if candidate and not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,63}', candidate):
        raise SetupError('candidate_identity_invalid')
    return 'v%s-%s%s-py' % (VERSION, EDITION, '-' + candidate if candidate else '')


def runtime_root(home=None):
    return Path(home or user_home()) / 'runtimes'


def venv_python(runtime, platform=None):
    if platform_name(platform) == 'windows':
        return Path(runtime) / 'python' / 'Scripts' / 'python.exe'
    return Path(runtime) / 'python' / 'bin' / 'python'


def current_runtime(home=None):
    """The newest runtime record for this exact package version and lock, or None."""
    root = runtime_root(home)
    if not root.is_dir():
        return None
    prefix = runtime_prefix()
    suffix = '-' + lock_digest()[:12]
    found = []
    for child in root.iterdir():
        record = child / 'runtime.json'
        if child.name.startswith(prefix) and child.name.endswith(suffix) and record.is_file():
            try:
                data = json.loads(record.read_text(encoding='utf-8-sig'))
            except (OSError, ValueError):
                continue
            if data.get('status') == 'installed' and data.get('runtime_id') == child.name:
                found.append((data.get('created', ''), child, data))
    if not found:
        return None
    _, child, data = sorted(found, key=lambda item: item[0])[-1]
    return {'path': child, **data}


def normalise_server(value):
    """Canonical DNS label for a short name, SurveyCTO hostname or HTTPS server URL."""
    from urllib.parse import urlsplit
    if not isinstance(value, str) or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise SetupError('target_server_invalid. Pass the SurveyCTO server short name or its HTTPS surveycto.com address without sign-in details.')
    name = value.strip().lower()
    if SERVER_NAME.fullmatch(name):
        return name
    try:
        address = urlsplit(name if '://' in name else 'https://' + name)
        hostname = address.hostname or ''
        if (address.scheme != 'https' or address.username is not None or address.password is not None
                or address.port not in (None,443) or not hostname.endswith('.surveycto.com')):
            raise ValueError
    except ValueError:
        raise SetupError('target_server_invalid. Pass the SurveyCTO server short name or its HTTPS surveycto.com address without sign-in details.') from None
    name = hostname.removesuffix('.surveycto.com')
    check_server(name)
    return name


def check_server(server):
    if not isinstance(server, str) or not SERVER_NAME.fullmatch(server):
        raise SetupError('target_server_invalid. Pass the SurveyCTO server short name or its HTTPS surveycto.com address without sign-in details.')


def check_target(server, group_id):
    check_server(server)
    if type(group_id) is not int or group_id < 1:
        raise SetupError('target_group_invalid')


def state_root(server, group_id, *, home=None, override=None, env=None):
    """Shared target state used by every project on this machine (or an institution).

    The access window keeps its durable access markers here, so a marker
    written from one project blocks a conflicting launch from another. The location does not
    depend on the edition or version: markers written by either edition (or by v0.4.4) block
    both editions.
    """
    check_target(server, group_id)
    env = os.environ if env is None else env
    if override:
        base = Path(override)
    else:
        inst = institutional(env)
        base = Path(inst['paths.state_root']) if inst.get('paths.state_root') else Path(home or user_home(env)) / 'state'
    return base / server / ('group-%d' % group_id)


def profile_path(server, group_id, home=None):
    check_target(server, group_id)
    return Path(home or user_home()) / 'profiles' / ('%s-group-%d.toml' % (server, group_id))


def server_profile_path(server, home=None):
    """Account profile for a server before any group is chosen (no group in the file)."""
    check_server(server)
    return Path(home or user_home()) / 'profiles' / ('%s.toml' % server)


def account_profile(server, group_id=None, home=None):
    """The saved profile to use: a group-specific one if present, else the server profile.

    Returns (path, exists). With no group, only the server profile applies.
    """
    candidates = []
    if group_id is not None:
        candidates.append(profile_path(server, group_id, home))
    candidates.append(server_profile_path(server, home))
    for path in candidates:
        if path.is_file():
            return path, True
    return candidates[-1], False
