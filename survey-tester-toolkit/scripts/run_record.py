"""Keep one small record of which run this is and how long each stage took.

  run_record.py start --run RUN [--host TEXT --host-from SOURCE] [--model TEXT --model-from SOURCE]
                      [--effort TEXT --effort-from SOURCE] [--continued] [--repeats TEXT] [--stage STAGE]
  run_record.py details --run RUN [the same --host, --model and --effort options]   (fills what is missing)
  run_record.py stage --run RUN STAGE        (the stage before it ends here; END ends the last one)
  run_record.py wait --run RUN REASON        (waiting for the tester starts)
  run_record.py resume --run RUN             (the tester answered)
  run_record.py show --run RUN
  run_record.py insert --run RUN --report report.md
  run_record.py approve-cases --run RUN --approval RUN_RELATIVE_FILE [--case-inputs TABLE]
  run_record.py without-browser --run RUN --reason TEXT [--case-inputs cases/case-inputs.csv]
  run_record.py readiness --run RUN [--usable ROUTE ...] [--assistant NAME]      (before the plan)
  run_record.py stop --run RUN --cause CAUSE [--route ROUTE] [--usable ROUTE ...] [--detail TEXT] [--assistant NAME]
  run_record.py choice --run RUN CHOICE      (what the tester chose after readiness or a stop)
  run_record.py retry --run RUN --route ROUTE      (only when the tester asks; once for each route)

start and details also take --location testers_computer|cloud_or_remote with --location-from, only for what the host
reports or the tester has said. readiness and stop print the message to give the tester and the choices to offer; they name the assistant as
--assistant gives it, or as it was recorded earlier in this run, and say "the assistant" when no name is recorded.

SOURCE is reported_by_host, stated_by_tester or stated_by_model. Leave a value out when it is not known: it is
written as "not recorded". Every time is the computer's clock when the command runs; no command takes a time, and
a missing stamp stays "not recorded". Nothing here stops a run: a problem is printed and the command still exits 0.
Files in RUN: run-identity.json, stage-stamps.jsonl, finished-without-browser.json, browser-stage-stops.jsonl.
"""
import sys

sys.dont_write_bytecode = True
import argparse
import csv
import datetime
import getpass
import hashlib
import json
import os
from pathlib import Path
import platform
import re

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402
from iso_time import iso_datetime  # noqa: E402

UNKNOWN = 'not recorded'
SOURCES = ('reported_by_host', 'stated_by_tester', 'stated_by_model')
DETAILS = {'host': 'host_application', 'model': 'model', 'effort': 'model_effort'}
LOCATIONS = {'testers_computer': "on the tester's computer", 'cloud_or_remote': 'in a cloud or remote environment'}
LOCATION_SOURCES = ('reported_by_host', 'stated_by_tester')
IDENTITY, STAMPS, NO_BROWSER = 'run-identity.json', 'stage-stamps.jsonl', 'finished-without-browser.json'
HALTS = 'browser-stage-stops.jsonl'
STAGES = {'setup': 'Setup', 'planning': 'Reading the form and planning', 'browser': 'Browser entry',
          'comparison': 'Comparing saved records', 'report': 'Writing the report',
          'return_pack': 'Preparing the return pack', 'write_generator': 'Writing the generator',
          'generate': 'Generating', 'check_file': 'Checking the file'}
WAITS = {'plan_approval': 'plan approval', 'sign_in': 'sign-in', 'export': 'supplying an export',
         'entry_by_hand': 'entering a case by hand', 'other': 'another answer',
         'stop_choice': 'choosing how to go on'}
BEGIN, FINISH = '<!-- run-details -->', '<!-- end run-details -->'

PRIVACY_FILE = 'sfc-browser-privacy.json'


def now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def package_fingerprint():
    try:
        return hashlib.sha256((paths.PACKAGE / 'PACKAGE-FILES.json').read_bytes()).hexdigest()
    except OSError:
        return UNKNOWN


def operating_system():
    name, version = platform.system(), ''
    if name == 'Darwin':
        name, version = 'macOS', platform.mac_ver()[0]
    elif name == 'Windows':
        version = platform.version()
    else:
        version = platform.release()
    return (name + ' ' + version).strip() or UNKNOWN


def scrub(text):
    """No user name or home-folder path is written: this record travels in the return pack."""
    text = str(text or '').replace(str(Path.home()), '[home folder]')
    text = re.sub(r'(?i)(?:[a-z]:)?[\\/](?:users|home)[\\/][^\\/\s]+', '[home folder]', text)
    try:
        user = getpass.getuser()
    except Exception:  # no account name is available to look for
        user = ''
    if len(user) > 2 and user.lower() not in ('root', 'test', 'user', 'admin', 'runner', 'run', 'model'):
        text = re.sub(r'(?i)(?<![a-z0-9])' + re.escape(user) + r'(?![a-z0-9])', '[user]', text)
    return text.strip()


def stated(value, source):
    value = scrub(value)
    if not value:
        return {'value': UNKNOWN, 'source': UNKNOWN}
    return {'value': value, 'source': source or UNKNOWN}


def read_json(path):
    try:
        value = json.loads(Path(path).read_text(encoding='utf-8-sig'))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def write_json(path, value):
    path = Path(path)
    temp = path.with_name('.' + path.name + '.tmp')
    temp.write_text(json.dumps(value, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
    temp.replace(path)


def located(value, source):
    """Where the session runs, only as the host reported it or the tester said it. Anything else is not recorded."""
    if value not in LOCATIONS or source not in LOCATION_SOURCES:
        return {'value': UNKNOWN, 'source': UNKNOWN}
    return {'value': value, 'source': source}


def start(run, *, host=None, host_from=None, model=None, model_from=None, effort=None, effort_from=None,
          continued=False, repeats=None, location=None, location_from=None):
    """Record this session. An earlier session in the same run is kept beside it."""
    run = Path(run)
    run.mkdir(parents=True, exist_ok=True)
    record = read_json(run / IDENTITY)
    sessions = record.get('sessions') if isinstance(record.get('sessions'), list) else []
    sessions = [*sessions, {
        'started_at': now(), 'run_is': 'continued' if continued or sessions else 'fresh',
        'package_version': paths.VERSION, 'edition': paths.EDITION, 'package_fingerprint': package_fingerprint(),
        'operating_system': operating_system(), 'python_version': platform.python_version() or UNKNOWN,
        'host_application': stated(host, host_from), 'model': stated(model, model_from),
        'model_effort': stated(effort, effort_from), 'session_location': located(location, location_from)}]
    write_json(run / IDENTITY, {'format': 'sfc-run-identity/1', 'run_folder': scrub(run.resolve().name),
                                'repeats_earlier_run': scrub(repeats) or record.get('repeats_earlier_run') or UNKNOWN,
                                'sessions': sessions})
    return sessions[-1]


def details(run, **given):
    """Fill details this session has not recorded. A recorded one is kept."""
    record = read_json(Path(run) / IDENTITY)
    sessions = record.get('sessions') or []
    if not sessions:
        raise ValueError('no session started')
    for option, key in DETAILS.items():
        if (sessions[-1].get(key) or {}).get('value') in (None, UNKNOWN):
            sessions[-1][key] = stated(given.get(option), given.get(option + '_from'))
    if (sessions[-1].get('session_location') or {}).get('value') in (None, UNKNOWN):
        sessions[-1]['session_location'] = located(given.get('location'), given.get('location_from'))
    write_json(Path(run) / IDENTITY, record)
    return sessions[-1]


NOT_ON_TESTERS_COMPUTER = (
    "This session is not running on your own computer, so it may not be able to open the form's website; a new session "
    'started on your own computer avoids that. If it cannot open it, the test can still be completed without the web form '
    'step, and you choose how to go on.')


def with_gaps(session):
    where = (session.get('session_location') or {}).get('value', UNKNOWN)
    if where == 'cloud_or_remote':
        session = {**session, 'tell_the_tester_before_the_plan': NOT_ON_TESTERS_COMPUTER,
                   'then': 'This is a notice, not a block: carry on with what the tester chooses.'}
    elif where == UNKNOWN:
        session = {**session, 'where_this_session_runs': 'Not recorded. If what the host reported to this session says whether it '
                   "runs on the tester's computer or in a cloud or remote environment, run run_record.py details with --location "
                   'and --location-from reported_by_host. Do not guess from the operating system or a folder name, and do not '
                   'ask the tester.'}
    missing = [option for option, key in DETAILS.items() if session[key]['value'] == UNKNOWN]
    if not missing:
        return session
    return {**session, 'next': 'Not recorded yet: %s. If what this session was told about itself already gives one, run '
                               'run_record.py details with it and its source now. Do not ask the tester and do not guess.'
                               % ', '.join(missing)}


def add_stamp(run, event, name=None):
    stamp = {'at': now(), 'event': event, **({'name': name} if name else {})}
    sessions = read_json(Path(run) / IDENTITY).get('sessions') or []
    stamp['session'] = max(len(sessions), 1)
    Path(run).mkdir(parents=True, exist_ok=True)
    fd = os.open(Path(run) / STAMPS, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    with os.fdopen(fd, 'a', encoding='utf-8') as stream:
        stream.write(json.dumps(stamp, sort_keys=True) + '\n')
    return stamp


def stamps(run):
    try:
        lines = (Path(run) / STAMPS).read_text(encoding='utf-8-sig').splitlines()
    except (OSError, UnicodeError):
        return []
    found = []
    for line in lines:
        try:
            item = json.loads(line)
            iso_datetime(item['at'])
            found.append(item)
        except (ValueError, KeyError, TypeError):
            continue
    return found


def minutes(begin, end):
    if not begin or not end:
        return None
    return round((iso_datetime(end) - iso_datetime(begin)).total_seconds() / 60, 1)


def stage_rows(run):
    """One row for each time a stage ran. Nothing is inferred from a neighbouring stamp in another session."""
    rows, current, waiting = [], None, None

    def close_wait(at):
        nonlocal waiting
        if waiting:
            current['waits'].append({**waiting, 'ended': at})
            waiting = None

    for item in stamps(run):
        event, name, session = item['event'], item.get('name'), item.get('session', 1)
        if current and current['session'] != session:
            close_wait(None)
            rows.append(current)
            current = None
        if event == 'stage':
            if current:
                # The tester's answer was not stamped, so when the wait ended is unknown.
                close_wait(None)
                current['ended'] = item['at']
                rows.append(current)
            current = None if name == 'end' else {'stage': name, 'session': session, 'started': item['at'],
                                                   'ended': None, 'waits': []}
        elif event == 'wait' and current:
            close_wait(None)
            waiting = {'reason': name, 'started': item['at']}
        elif event == 'resume' and current and waiting:
            close_wait(item['at'])
    if current:
        close_wait(None)
        rows.append(current)
    for row in rows:
        row['minutes'] = minutes(row['started'], row['ended'])
        known = [minutes(w['started'], w['ended']) for w in row['waits']]
        row['minutes_waiting'] = None if None in known else round(sum(known), 1)
        row['minutes_working'] = (None if row['minutes'] is None or row['minutes_waiting'] is None
                                  else round(row['minutes'] - row['minutes_waiting'], 1))
    return rows


def times(run):
    """The figures saved in the return pack. Unknown values are written as "not recorded"."""
    rows = stage_rows(run)
    present = {row['stage'] for row in rows}
    generating = bool(present & {'write_generator', 'generate', 'check_file'})
    testing = not generating or bool(present - {'write_generator', 'generate', 'check_file'})
    expected = [s for s in STAGES if (testing and s not in ('write_generator', 'generate', 'check_file'))
                or (generating and s in ('write_generator', 'generate', 'check_file'))]
    text = lambda value: UNKNOWN if value is None else value
    out = [{'stage': row['stage'], 'session': row['session'], 'continued': row['session'] > 1,
            **{k: text(row[k]) for k in ('started', 'ended', 'minutes', 'minutes_waiting', 'minutes_working')},
            'waits': [{'reason': w['reason'], 'started': w['started'], 'ended': text(w['ended'])} for w in row['waits']]}
           for row in rows]
    out += [{'stage': s, 'session': UNKNOWN, 'continued': False, **{k: UNKNOWN for k in (
             'started', 'ended', 'minutes', 'minutes_waiting', 'minutes_working')}, 'waits': []}
            for s in expected if s not in present]
    total = lambda key: (round(sum(r[key] for r in rows), 1) if rows and all(r[key] is not None for r in rows) else UNKNOWN)
    return {'format': 'sfc-stage-times/1', 'source': "this computer's clock, one stamp at each stage boundary",
            'stages': out, 'total_minutes_in_recorded_stages': total('minutes'),
            'total_minutes_waiting': total('minutes_waiting'), 'total_minutes_working': total('minutes_working')}


def folder_record(run):
    """(folder, record): what the packaged window found about its folder. The run folder is usually inside the project."""
    run = Path(run).resolve()
    for folder in (run, *list(run.parents)[:3]):
        record = read_json(folder / PRIVACY_FILE)
        if record.get('checks'):
            return folder, record
    return None, {}


# The packaged window's own signed answer, so that a crashed window, or another program at its port, is not taken for it.
WINDOW_WAIT = 3


def trusted_record(state, peer):
    """The host client's own test of its connection record: a real folder and file, not links, that only this account can read
    or change. On Windows the packaged window checks the folder itself (windows_privacy_check.ps1), and the signed answer
    below is what is trusted."""
    import stat
    try:
        folder, record = os.lstat(state), os.lstat(peer)
    except OSError:
        return False
    if not stat.S_ISDIR(folder.st_mode) or not stat.S_ISREG(record.st_mode):
        return False
    if os.name == 'nt':
        return True
    return all(s.st_uid == os.getuid() and not s.st_mode & 0o077 for s in (folder, record))


def window_is_open(folder, record):
    """True when the window the record names answers. It looks and changes nothing: no folder check is made."""
    import hashlib
    import hmac
    import http.client
    import secrets
    import time
    state = folder / '.sfc-browser-host'
    if not trusted_record(state, state / 'connection.json'):
        return False
    peer = read_json(state / 'connection.json')
    token, port = peer.get('token'), peer.get('port')
    if not isinstance(token, str) or not re.fullmatch(r'[a-f0-9]{64}', token) or type(port) is not int or not 1024 <= port <= 65535:
        return False
    if hashlib.sha256(('session:' + token).encode()).hexdigest()[:16] != record.get('browser_session'):
        return False
    sign = lambda purpose, nonce, text: hmac.new(token.encode(), (purpose + ':' + nonce + ':').encode() + text, hashlib.sha256).hexdigest()
    body, until = b'{"command":"status"}', time.monotonic() + WINDOW_WAIT
    while time.monotonic() < until:
        nonce = secrets.token_hex(16)
        link = http.client.HTTPConnection('127.0.0.1', port, timeout=max(0.1, until - time.monotonic()))  # no proxy is used
        try:
            link.request('POST', '/act', body, {'Content-Type': 'application/json', 'X-SFC-Nonce': nonce,
                                                'X-SFC-Proof': sign('request', nonce, body)})
            reply = link.getresponse()
            proof, text = reply.getheader('X-SFC-Proof') or '', reply.read(8192)
        except (OSError, ValueError, http.client.HTTPException):
            return False
        finally:
            link.close()
        if reply.status != 409:  # 409: busy with another command
            return hmac.compare_digest(proof.encode(), sign('response', nonce, text).encode())
        time.sleep(0.1)
    return False


def open_window_check(run):
    """For an attempt: the folder result and choice while the packaged window is open, if not private."""
    found = latest_finding(run)
    return {key: found[key] for key in ('result', 'reason', 'choice', 'latest_check') if key in found} if found else None


def latest_finding(run):
    """The same, with ``state``: ``current``, ``past`` (a later check found the folder otherwise), ``undetermined`` (a later
    check could not tell) or ``unconfirmed`` (no window answered)."""
    folder, record = folder_record(run)
    if not record.get('browser_open'):
        return None
    # A folder that was open or unchecked at any point in this opening is the one that matters.
    begin = max([i for i, c in enumerate(record['checks']) if c.get('stage') == 'start'] or [0])
    checks = record['checks'][begin:]
    found = [c for c in checks if c.get('result') in ('open', 'unchecked')]
    if not found:
        return None
    found = ([c for c in found if c['result'] == 'open'] or found)[-1:]
    # A private profile folder says nothing about the project folder around it.
    now = [c for c in checks if c.get('stage') != 'state_folder' or c.get('result') != 'private'][-1]
    same = all(now.get(key) == found[0].get(key) for key in ('result', 'reason'))
    session = record.get('browser_session')
    state = 'unconfirmed' if not session or not window_is_open(folder, record) else 'current' if same else (
        'undetermined' if now.get('result') == 'unchecked' else 'past')
    # As the packaged window decides: only the latest answer in this opening counts, and only for what it was about.
    latest = ([c for c in record.get('choices') or [] if session and c.get('session') == session] or [{}])[-1]
    answered = state == 'current' and latest.get('reason') == found[0].get('reason')
    return {'state': state, 'result': {'open': 'open_to_other_accounts', 'unchecked': 'could_not_be_checked'}[found[0]['result']],
            'reason': found[0].get('reason') or UNKNOWN,
            'choice': (answered and latest.get('choice') or UNKNOWN)
            if found[0]['result'] == 'open' else 'not applicable',
            **({'latest_check': {'undetermined': 'could_not_be_checked', 'past': 'private' if now.get('result') == 'private'
                                 else 'another_finding'}[state]} if state in ('undetermined', 'past') else {})}


def folder_lines(run):
    _, record = folder_record(run)
    lines = []
    results = {c.get('result') for c in record.get('checks', [])}
    if 'unchecked' in results:
        lines.append('The folder that holds the packaged window\'s temporary browser profile could not be checked on this '
                     'computer at one or more checks, so whether other accounts could open it is unknown.')
    if 'open' in results:
        words = {'continue': 'continue in that folder', 'move_project': 'move the project to a private folder',
                 'other_route': 'use another route'}
        choices = [words.get(c.get('choice'), UNKNOWN) for c in record.get('choices', [])]
        lines.append('The check found the packaged window\'s folder open to other accounts or owned by another one. The tester chose to: '
                     + ('; then '.join(choices) if choices else UNKNOWN) + '.')
        current = latest_finding(run)
        if current and current['state'] == 'unconfirmed':
            lines.append('The record was left showing a window open, and that could not be confirmed, so no answer is '
                         'counted as the current one.')
        elif current and current['state'] == 'undetermined' and current['result'] == 'open_to_other_accounts':
            lines.append('A window is open now, and the latest check could not determine access, so whether other accounts '
                         'can still open the folder is unknown and no answer is counted as the current one.')
        elif current and current['state'] == 'past' and current['result'] == 'open_to_other_accounts':
            lines.append('A window is open now, and the latest check no longer found that%s, so no answer is counted as the '
                         'current one.' % (': it found the folder private' if current['latest_check'] == 'private' else ''))
        elif current and current['result'] == 'open_to_other_accounts':
            lines.append('The latest such finding in the window that is open now (%s): the tester\'s answer is %s.' % (
                {'access': 'open to other accounts', 'owner': 'owned by another account'}.get(current['reason'], current['reason']),
                words.get(current['choice'], current['choice'])))
    return lines


def prepared_cases(run, case_inputs=None):
    source = Path(case_inputs) if case_inputs else Path(run) / 'cases' / 'case-inputs.csv'
    cases = []
    try:
        with source.open(encoding='utf-8-sig', newline='') as stream:
            for row in csv.DictReader(stream):
                case = (row.get('case_id') or '').strip()
                if case and case not in cases:
                    cases.append(case)
    except (OSError, UnicodeError, csv.Error):
        pass
    return cases


def approve_cases(run, approval, case_inputs=None):
    """Record the tester's approval of the complete table, independently of any setup route."""
    from setup_handoff import record_approved_table
    run = Path(run).resolve()
    record = (run / approval).resolve()
    if Path(approval).is_absolute() or not record.is_relative_to(run):
        raise ValueError('Use a run-relative approval record.')
    record.read_bytes()  # A missing approval is an ordinary unrecorded result, never an invented approval.
    source = Path(case_inputs) if case_inputs else run / 'cases' / 'case-inputs.csv'
    source.read_bytes()
    receipt = {'authorization': approval, 'scope': {'cases': prepared_cases(run, source)}}
    record_approved_table(receipt, run, source)
    records = json.loads((run / 'setup' / 'case-table-approvals.json').read_text(encoding='utf-8'))
    captured = next(item for item in records if item['authorization'] == approval)
    return {'status': 'recorded', **captured}


def without_browser(run, reason, case_inputs=None):
    run = Path(run)
    cases = prepared_cases(run, case_inputs)
    record = {'format': 'sfc-finished-without-browser/1', 'at': now(), 'reason': scrub(reason), 'cases_still_to_run': cases}
    # v0.4.17 (I-030): the table these cases were listed from, so the return pack can tell whether it packs the same one.
    try:
        record['case_inputs_sha256'] = hashlib.sha256(
            (Path(case_inputs) if case_inputs else run / 'cases' / 'case-inputs.csv').read_bytes()).hexdigest()
    except OSError:
        pass
    write_json(run / NO_BROWSER, record)
    return record


# ---- Stops in the browser stage: what the tester is told, what is offered and what they chose ----

ROUTE_WORDS = {'connected_browser': 'a browser already connected to the assistant', 'packaged_window': 'the packaged browser window',
               'by_hand': 'entry by hand by the tester'}
CAUSES = {'no_browser': ('no browser was available to the session',
                         'No browser is available to this session, so the cases cannot be entered in the web form from here'),
          'network_refused': ("the form's website was not allowed from the session",
                              "The web form could not be opened from this session, because the form's website is not allowed "
                              'from here'),
          'link_not_accepted': ("the form's link did not pass the check made before anything is opened",
                                "The form's link did not pass the check that is made before anything is opened, so the web form "
                                'was not opened'),
          'form_did_not_load': ('the web form did not load', 'The web form did not load'),
          'sign_in_not_completed': ('sign-in to the form was not completed', 'Sign-in to the form was not completed'),
          'window_did_not_start': ('the packaged browser window did not start',
                                   'The separate browser window that comes with this skill did not start'),
          'browser_stopped_responding': ('the browser stopped responding', 'The browser stopped responding'),
          'other': ('the browser step could not continue', 'The browser step could not continue')}
CHOICES = ('finish', 'correct_link', 'connected_browser', 'packaged_window', 'by_hand', 'pause', 'fix_browser')
SET_BY_OTHERS = 'Which websites a session may open is set by the application or by your organisation, not by the form.'
AFTER_MESSAGE = ('Give the tester this message in the chat, in these words or plainer ones, and offer the choices with the '
                 "host's own way of offering choices when it has one. Add no status code, address or tool name. Then wait: do "
                 "not choose for the tester, and do not try the form's address again from here, from a shell, from another "
                 'tool or from another environment. When they answer, run run_record.py choice --run RUN with the key of '
                 'their choice.')


def halts(run):
    try:
        lines = (Path(run) / HALTS).read_text(encoding='utf-8-sig').splitlines()
    except (OSError, UnicodeError):
        return []
    found = []
    for line in lines:
        try:
            item = json.loads(line)
            iso_datetime(item['at'])
            if isinstance(item, dict) and item.get('event') in ('readiness', 'stop', 'choice', 'retry'):
                found.append(item)
        except (ValueError, KeyError, TypeError):
            continue
    return found


def add_halt(run, event):
    event = {'at': now(), **event}
    Path(run).mkdir(parents=True, exist_ok=True)
    fd = os.open(Path(run) / HALTS, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    with os.fdopen(fd, 'a', encoding='utf-8') as stream:
        stream.write(json.dumps(event, sort_keys=True) + '\n')
    return event


def progress(run, case_inputs=None):
    """How far the browser stage got, counted in cases from the attempt ledger. Reads only; nothing is inferred from time.

    Entry, save and attempt states are read apart: a save the site reported counts as entered and submitted even before
    the case summary is attached, and a rehearsal that stopped part-way with no save is listed on its own, as still to run.
    That is a rehearsal still open (no outcome yet, or an unclear opening) or one recorded as failed after the form was
    reached: it was opened and did not reach its end, whether or not its attempt was recorded first.
    """
    run = Path(run)
    cases = prepared_cases(run, case_inputs)
    entered, submitted, unsure, unsettled, interrupted, readable = [], [], [], [], [], True
    still_open = []
    ledger = run / 'attempts.jsonl'
    if ledger.exists():
        from attempts import AttemptLedger
        add = lambda found, case: found.append(case) if case not in found else None
        try:
            for attempt in AttemptLedger(ledger, {}).attempts().values():
                case, outcome, saved = str(attempt['case_id']), attempt['outcome'], attempt.get('submission', 'none')
                if saved in ('confirmed', 'reported', 'arrived'):
                    add(submitted, case)
                    add(entered, case)
                elif saved in ('requested_unconfirmed', 'uncertain') or outcome == 'uncertain_submission':
                    add(unsure, case)
                no_save = saved == 'none' and not attempt.get('submission_started_at')
                if attempt.get('mode') == 'rehearsal' and no_save and outcome in ('unknown', 'uncertain_opening'):
                    add(interrupted, case)
                    add(still_open, case)
                elif (attempt.get('mode') == 'rehearsal' and no_save and outcome == 'failed'
                      and attempt.get('reached_form') is not False):
                    add(interrupted, case)
                elif outcome == 'unknown':
                    add(unsettled, case)
                elif outcome != 'failed_before_form' and saved not in ('confirmed', 'reported', 'arrived'):
                    add(entered, case)
        except (OSError, ValueError, KeyError, TypeError):
            readable = False
    settled = set(entered) | set(unsure) | set(unsettled)
    rehearsals = [c for c in interrupted if c not in settled]
    started = settled | set(interrupted)
    return {'prepared': cases, 'entered': entered, 'submitted': submitted, 'possibly_submitted': [c for c in unsure if c not in submitted],
            'not_yet_recorded': [c for c in unsettled if c not in entered and c not in submitted],
            'interrupted_rehearsals': rehearsals,
            'remaining': [c for c in cases if c not in started or c in rehearsals] + [c for c in rehearsals if c not in cases],
            'attempt_record_read': readable, 'rehearsals_still_open': [c for c in rehearsals if c in still_open]}


def nothing_left(state):
    """Every prepared case is entered, submitted or being checked: no case remains to be entered."""
    return bool(state.get('prepared')) and 'remaining' in state and not state['remaining']


def plan_files(run):
    """The plan files the session kept, found by name: each Markdown file in plan/ or the run folder itself whose name has
    the word "plan" (plan.md, live-plan.md, plan_v2.md, test plan.md; not explanation.md or planets.md), or else each JSON
    file there whose name starts with that word (plan-data.json; not approved-plan.json or other approvals). The file
    named just plan comes first and the assistant's working files (plan-data.md, plan-data.json) last. Other folders are
    not searched, and a link is never followed. The return pack packs the first one and names the others."""
    run = Path(run)
    found = {'.md': [], '.json': []}
    for folder in (run / 'plan', run):
        try:
            entries = sorted(folder.iterdir()) if folder.is_dir() and not folder.is_symlink() else []
        except OSError:
            entries = []
        for path in entries:
            words, suffix = re.split(r'[^a-z]+', path.stem.casefold()), path.suffix.casefold()
            try:
                inside = path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(run.resolve())
            except (OSError, ValueError):
                inside = False
            if (suffix == '.md' and 'plan' in words or suffix == '.json' and words[0] == 'plan') and inside:
                found[suffix].append(path)
    for files in found.values():
        files.sort(key=lambda path: (path.stem.casefold() != 'plan', 'data' in re.split(r'[^a-z]+', path.stem.casefold())))
    return found['.md'] or found['.json']


def plan_exists(run, state=None):
    """A plan exists once cases are prepared, a plan file is in the run folder (found as the return pack finds it), or the
    browser stage has been stamped."""
    run = Path(run)
    if (state or progress(run))['prepared'] or any(item.get('name') == 'browser' for item in stamps(run)):
        return True
    return bool(plan_files(run))


def session_location(run):
    sessions = read_json(Path(run) / IDENTITY).get('sessions') or [{}]
    item = sessions[-1].get('session_location') if isinstance(sessions[-1], dict) else None
    return item.get('value', UNKNOWN) if isinstance(item, dict) and item.get('value') in LOCATIONS else UNKNOWN


def count_words(number, total=None):
    words = {0: 'No', 1: 'One', 2: 'Two', 3: 'Three', 4: 'Four', 5: 'Five', 6: 'Six', 7: 'Seven', 8: 'Eight', 9: 'Nine'}
    return (words.get(number, str(number)) + (' of the %d prepared cases' % total if total else ' case' + ('' if number == 1 else 's')))


def assistant_name(run, given=None):
    """The name the tester knows the assistant by: as given now, else as recorded at readiness or an earlier stop."""
    if scrub(given):
        return scrub(given)
    named = [e['assistant'] for e in halts(run) if isinstance(e.get('assistant'), str) and e['assistant'].strip()]
    return named[-1] if named else None


def choice_list(keys, *, state, has_plan, location, cause, assistant):
    """The choices in the order they are offered, each with the label and the description the tester reads."""
    name = scrub(assistant) or 'the assistant'
    Name = name[0].upper() + name[1:]
    done = len(state['entered'])
    after = 'You then give your feedback and prepare the return pack as normal.'
    if done and nothing_left(state):
        finish = ('Finish', '%s writes the report with the results of the %s entered. Nothing more is entered or submitted. %s' % (
            Name, 'case' if done == 1 else '%d cases' % done, after))
    elif done:
        finish = ('Finish without the remaining cases', '%s writes the report with the results of the %s already entered, and marks '
                  'every finding about the other cases as not tested in the web form. Nothing more is entered or submitted. %s' % (
                      Name, 'case' if done == 1 else '%d cases' % done, after))
    else:
        finish = ('Finish without the web form', "%s writes the report from the plan and the form's rules, with every finding marked "
                  'as not tested in the web form. %s' % (Name, after))
    kept = ('the plan, the profiles and the prepared cases' if has_plan else 'the files and the notes so far') + (
        ', and the results of the %s already entered' % ('case' if done == 1 else '%d cases' % done) if done else '')
    later = ('in a session that runs on your own computer' if location == 'cloud_or_remote' else
             'later' if nothing_left(state) else
             "in a session that can open the form's website" if cause == 'network_refused' else 'when a browser is available')
    elsewhere = (' If this folder is not on your own computer, prepare the return pack now: the test can be continued from it.'
                 if location == 'cloud_or_remote' else '')
    rest = 'the remaining cases' if done else 'the cases'
    texts = {
        'finish': finish,
        'correct_link': ("Send the form's exact link", 'You paste the link exactly as the server gives it, in case it was mistyped or '
                         'shortened. %s checks it again and, if it passes, goes on under the approval already given. A different '
                         'server or form needs approval again.' % Name),
        'connected_browser': ('Use the connected browser', '%s enters %s through the browser that is connected to this session.' % (Name, rest)),
        'packaged_window': ('Use the packaged browser window', '%s opens the separate browser window that comes with this skill and '
                            'enters %s there.' % (Name, rest)),
        'by_hand': ('Enter the cases by hand, if the form opens in another browser',
                    'If your own browser can open the form, you enter %s in it from an entry sheet. Nothing so far shows that it '
                    "can, so try the form's link there first. You tell %s what the screen showed, and %s checks any record that "
                    'was saved.' % (rest, name, name)),
        'pause': ('Pause', 'Everything is kept in the run folder: %s. To continue, ask %s to continue this test in the same folder %s.%s '
                  'You can also give your feedback and prepare a return pack now, from what exists.' % (kept, name, later, elsewhere)),
        'fix_browser': ('Set up a browser first', 'You switch on or connect a browser before the plan is written, and %s explains what '
                        'this application offers. The cases can then be run in the web form.' % name)}
    return [{'key': key, 'label': texts[key][0], 'description': texts[key][1]} for key in keys]


def as_text(paragraphs, choices):
    return '\n\n'.join(paragraphs) + '\n\n' + '\n'.join('- %s: %s' % (c['label'], c['description']) for c in choices)


def readiness(run, usable=(), assistant=None, case_inputs=None):
    """Before the plan: record which routes are usable, and say what to tell the tester when none can be driven from here."""
    usable = [r for r in ROUTE_WORDS if r in (usable or ())]
    location, assistant = session_location(run), assistant_name(run, assistant)
    driven = [r for r in usable if r != 'by_hand']
    out = {'status': 'recorded', 'usable_routes': usable or ['none'], 'session_location': location,
           'browser_route_for_the_plan': (driven or ['none'])[0]}
    event = {'event': 'readiness', 'usable': usable, 'session_location': location}
    if assistant:
        event['assistant'] = assistant
    if location == 'cloud_or_remote':
        out['tell_the_tester_before_the_plan'] = NOT_ON_TESTERS_COMPUTER
    if not driven:
        state = progress(run, case_inputs)
        choices = choice_list(['finish', 'by_hand', 'fix_browser'], state=state, has_plan=plan_exists(run, state),
                              location=location, cause='no_browser', assistant=assistant)
        paragraphs = ['No browser is available to this session, so it cannot enter the cases in the web form as things stand. '
                      'Nothing has been entered or submitted.',
                      'This does not stop the test. Reading the form and preparing the profiles and the cases need no browser, '
                      'and the test can be completed without the web form step.']
        out.update(message=as_text(paragraphs, choices), choices=choices,
                   next='Explain first, in plain words, what the tester can switch on in this application. ' + AFTER_MESSAGE
                        + ' If they carry on with no browser, set browser_route to none in CAPABILITIES.json.')
        event.update(offered=[c['key'] for c in choices])
        add_stamp(run, 'wait', 'stop_choice')
    add_halt(run, event)
    return out


def stop(run, cause, *, route=None, usable=(), detail=None, assistant=None, case_inputs=None):
    """Record a stop in the browser stage and return the three-part message with the choices usable now."""
    cause = cause if cause in CAUSES else 'other'
    state, location, earlier = progress(run, case_inputs), session_location(run), halts(run)
    assistant = assistant_name(run, assistant)
    has_plan = plan_exists(run, state)
    refused = {e.get('route') for e in earlier if e['event'] == 'stop' and e.get('cause') == 'network_refused'}
    routes = [r for r in ROUTE_WORDS if r in (usable or ()) and r != route and r not in refused]
    if cause == 'link_not_accepted':  # the link is at fault, not the route: nothing else can open it either
        routes = ['correct_link']
    if nothing_left(state):  # no case remains to be entered, so no way to enter one is offered
        routes = []
    keys =(['finish'] if has_plan or not state['entered'] else []) + routes + ['pause']
    choices = choice_list(keys, state=state, has_plan=has_plan, location=location, cause=cause, assistant=assistant)
    done, total = len(state['entered']), len(state['prepared'])
    what = CAUSES[cause][1]
    rehearsals = state.get('interrupted_rehearsals', [])
    if not any(state[key] for key in ('entered', 'submitted', 'possibly_submitted', 'not_yet_recorded')) and not rehearsals:
        first = what + ', so no case was run. Nothing was entered or submitted.' if state['attempt_record_read'] else (
            what + '. The record of earlier cases could not be read, so what was entered before this is checked first.')
    else:
        saved = len(state['submitted'])
        first = what + '. ' + (
            '%s %s entered before this, and %s submitted. Their results are kept, and nothing is entered or submitted again for them.' % (
                count_words(done, total if total >= done else None), 'was' if done == 1 else 'were',
                'none was' if not saved else 'one was' if saved == 1 else '%d were' % saved)
            if done else 'No case was finished before this.')
        if state['possibly_submitted']:
            first += ' %s may have been saved: that is checked first, and the save is never repeated.' % ', '.join(state['possibly_submitted'])
        if state['not_yet_recorded']:
            first += ' %s was open when this happened: what it left behind is checked before anything else.' % ', '.join(state['not_yet_recorded'])
        still_open = [c for c in rehearsals if c in state.get('rehearsals_still_open', rehearsals)]
        if still_open:
            first += (' %s %s a rehearsal that stopped part-way, and nothing shows it was saved. %s can be run again as a rehearsal '
                      'if the number of rehearsals you approved allows one more, once what it left open is checked. '
                      'If it does not, you are asked whether to approve one.' % (
                          ', '.join(still_open), 'was' if len(still_open) == 1 else 'were each',
                          'It' if len(still_open) == 1 else 'Each'))
        stopped = [c for c in rehearsals if c not in still_open]
        if stopped:
            one = len(stopped) == 1
            first += (' %s %s opened as a rehearsal and stopped before %s end; %s, and nothing shows %s saved. %s can be run '
                      'again as a rehearsal if the number of rehearsals you approved allows one more. If it does not, you are '
                      'asked whether to approve one.' % (
                          ', '.join(stopped), 'was' if one else 'were each', 'its', 'it was not completed' if one else
                          'none of them was completed', 'it was' if one else 'any of them was', 'It' if one else 'Each'))
        if not state['attempt_record_read']:
            first += ' Part of the record of earlier cases could not be read, so what was entered before this is checked first.'
    if cause == 'network_refused':
        first += ' ' + SET_BY_OTHERS
    second = ('The plan, the profiles and the prepared cases are saved, and the test can still be completed.' if has_plan else
              'Nothing is lost: reading the form and planning need no browser, and the test can still be completed.')
    if nothing_left(state):
        second += ' No case remains to be entered, so the only choices are to finish or to pause.'
    elif done:
        second += ' The choices below are for the remaining cases only%s.' % (
            ': ' + ', '.join(state['remaining']) if state['remaining'] else '')
    second += ' The technical detail is kept in the run folder, in the attempt record.'
    number = sum(e['event'] == 'stop' for e in earlier) + 1
    add_halt(run, {'event': 'stop', 'number': number, 'cause': cause, 'cause_detail': scrub(detail) or UNKNOWN,
                   'route': route if route in ROUTE_WORDS else UNKNOWN, 'session_location': location,
                   'record_as': 'setup stop, not a form finding',
                   'cases': {key: state[key] for key in ('prepared', 'entered', 'submitted', 'possibly_submitted',
                                                         'not_yet_recorded', 'interrupted_rehearsals', 'remaining')},
                   'offered': [c['key'] for c in choices], **({'assistant': assistant} if assistant else {})})
    add_stamp(run, 'wait', 'stop_choice')
    return {'status': 'recorded', 'stop': number, 'record_as': 'setup stop, not a form finding',
            'message': as_text([first, second], choices), 'choices': choices, 'next': AFTER_MESSAGE}


CHOICE_NEXT = {
    'finish': 'If no case was entered: follow "Finish a profile test without the browser" in references/reporting.md (run_record.py '
              'without-browser). If some were: write the ordinary report with their results, list the other cases as not run in the '
              'web form, and enter or submit nothing more. Then the feedback and the return pack as normal.',
    'pause': 'Tell the tester where the run folder is and that asking to continue this test in that folder goes on from here. '
             'Feedback and a return pack can be made now, from what exists. Enter and submit nothing.',
    'by_hand': 'Give the entry sheet for each remaining case (references/browser-execution.md, cases the tester enters). If the '
               "tester's own browser cannot open the form either, run stop again with --route by_hand.",
    'correct_link': 'Check the link the tester sends with the same check. Never alter a link, and never relabel a run to make a link '
                    'pass. If it does not pass, run stop again. Nothing is entered or submitted until it passes; a different '
                    'server or form needs approval again.',
    'fix_browser': 'Explain what this application offers, wait for the tester, then check the routes again and run readiness again.',
    'connected_browser': 'Go on with the remaining cases by this route, within the approved plan. A case that was entered or '
                         'submitted is never entered again.',
    'packaged_window': 'Go on with the remaining cases by this route, within the approved plan. A case that was entered or '
                       'submitted is never entered again.'}


def choice(run, key):
    """Record what the tester chose. It is recorded even when it was not among the choices offered, and says so."""
    earlier = halts(run)
    asked = [e for e in earlier if e['event'] in ('stop', 'readiness') and e.get('offered')]
    offered = asked[-1]['offered'] if asked else []
    add_halt(run, {'event': 'choice', 'choice': key, 'among_the_choices_offered': key in offered})
    add_stamp(run, 'resume')
    out = {'status': 'recorded', 'choice': key, 'next': CHOICE_NEXT[key]}
    if key not in offered:
        out['note'] = 'This was not among the choices last offered. Check that it is usable here and supported before going on.'
    return out


def retry(run, route):
    """One more try by the same route, only because the tester asked. A second request for the same route is refused."""
    used = [e for e in halts(run) if e['event'] == 'retry' and e.get('route') == route and e.get('status') == 'allowed_once']
    if used:
        add_halt(run, {'event': 'retry', 'route': route, 'status': 'not_allowed', 'requested_by': 'tester'})
        return {'status': 'not_allowed', 'route': route,
                'tell_the_tester': 'This route was already tried again once at your request, and it is not tried a third time in '
                                   'this run. The other choices are still open.'}
    add_halt(run, {'event': 'retry', 'route': route, 'status': 'allowed_once', 'requested_by': 'tester'})
    return {'status': 'allowed_once', 'route': route,
            'next': 'Try once more, by this route only and from the same place. If it stops again, run stop again and give its '
                    'message. Do not try from a shell, another tool or another environment.'}


def halt_summary(run, case_inputs=None):
    """For the run details and the return pack: each stop with its cause, the choices offered and the choice made."""
    events = halts(run)
    if not any(e['event'] in ('stop', 'readiness') and (e['event'] == 'stop' or e.get('offered')) for e in events):
        return {}
    labels = lambda keys, state, plan, where, cause: [c['label'] for c in choice_list(
        [k for k in keys if k in CHOICES], state=state, has_plan=plan, location=where, cause=cause, assistant=None)]
    found, current = [], None
    state = progress(run, case_inputs)
    for e in events:
        if e['event'] == 'stop' or e['event'] == 'readiness' and e.get('offered'):
            cases = e.get('cases') or {'prepared': [], 'entered': [], 'submitted': []}
            cause = e.get('cause', 'no_browser')
            at_setup = e['event'] == 'readiness'
            # The labels are those the tester saw: the short "Finish" only when that line itself offered no way to enter.
            told = {key: cases[key] for key in ('entered', 'prepared', 'remaining') if isinstance(cases.get(key), list)}
            told.setdefault('entered', [])
            if set(e.get('offered') or []) - {'finish', 'pause'}:
                told.pop('remaining', None)
            # Counts follow the attempt record as read now, the same source as the statement below: a case that record
            # shows as a rehearsal stopped before its end was not entered, even where an older line counted it.
            entered_before = [c for c in cases.get('entered') or [] if c not in state['interrupted_rehearsals']]
            current = {'at': e['at'], 'when': 'before the plan' if at_setup else 'in the browser stage',
                       'cause': CAUSES.get(cause, CAUSES['other'])[0], 'cause_detail': e.get('cause_detail', UNKNOWN),
                       'route': ROUTE_WORDS.get(e.get('route'), UNKNOWN), 'cases_entered_before': len(entered_before),
                       'cases_submitted_before': len(cases.get('submitted') or []), 'cases_prepared': len(cases.get('prepared') or []),
                       'choices_offered': labels(e.get('offered') or [], told,
                                                 not at_setup or bool(cases.get('prepared')), e.get('session_location'), cause),
                       'tester_chose': UNKNOWN, 'chosen_at': UNKNOWN, 'retries_at_tester_request': 0,
                       '_state': (told, not at_setup or bool(cases.get('prepared')),
                                  e.get('session_location'), cause)}
            found.append(current)
        elif e['event'] == 'choice' and current and current['tester_chose'] == UNKNOWN:
            words = labels([e.get('choice')], *current['_state'])
            current.update(tester_chose=words[0] if words else UNKNOWN, chosen_at=e['at'])
        elif e['event'] == 'retry' and current and e.get('status') == 'allowed_once':
            current['retries_at_tester_request'] += 1
    for item in found:
        del item['_state']
    done, total = len(state['entered']), len(state['prepared'])
    status = 'not_run' if not done else 'partly_run' if state['remaining'] or state['not_yet_recorded'] or not total else 'run_after_a_stop'
    last = found[-1]
    why = 'It stopped %s because %s. The tester chose: %s.' % (last['when'], last['cause'], last['tester_chose'])
    statement = {'not_run': 'No case was run in SurveyCTO: the browser stage was not run.',
                 'partly_run': 'The browser stage was partly run: %d of %s prepared cases were entered, %d submitted.' % (
                     done, total or UNKNOWN, len(state['submitted'])),
                 'run_after_a_stop': 'The browser stage was run after a stop: all %d prepared cases were entered, %d submitted.' % (
                     total, len(state['submitted']))}[status]
    return {'status': status, 'statement': statement, 'why': why, 'stops': found, 'cases_entered': state['entered'],
            'cases_submitted': state['submitted'], 'cases_not_run': state['remaining']}


def halt_lines(run):
    summary = halt_summary(run)
    lines = []
    for item in summary.get('stops', []):
        line = '%s, %s: %s' % (item['at'], item['when'], item['cause'])
        if item['route'] != UNKNOWN:
            line += ' (route: %s)' % item['route']
        if item['cause_detail'] != UNKNOWN:
            line += '. Recorded detail: %s' % item['cause_detail'].rstrip('.')
        line += '. Recorded as a setup stop, not a form finding.'
        if item['when'] != 'before the plan':
            line += ' Entered before it: %d of %d prepared cases, %d submitted.' % (
                item['cases_entered_before'], item['cases_prepared'], item['cases_submitted_before'])
        line += ' Choices offered: %s. The tester chose: %s%s.' % (
            '; '.join(item['choices_offered']) or UNKNOWN, item['tester_chose'],
            ' (at %s)' % item['chosen_at'] if item['chosen_at'] != UNKNOWN else '')
        if item['retries_at_tester_request']:
            line += ' Tried again at the tester\'s request: %d time%s.' % (
                item['retries_at_tester_request'], '' if item['retries_at_tester_request'] == 1 else 's')
        lines.append(line)
    if lines:
        lines.append(summary['statement'])
    return lines


def not_run(run):
    """The record of a run that finished without the browser; None once any case has been attempted."""
    run = Path(run)
    record = read_json(run / NO_BROWSER)
    if not record:
        return None
    ledger = run / 'attempts.jsonl'
    if ledger.exists():
        from attempts import AttemptLedger
        try:
            if any(a['outcome'] != 'failed_before_form' for a in AttemptLedger(ledger, {}).attempts().values()):
                return None
        except (OSError, ValueError, KeyError):
            return None
    return record


def record_folder(report, run=None):
    """The run this report belongs to: the one given, or the report's folder or the folder above it."""
    if run:
        return Path(run)
    folder = Path(report).resolve().parent
    return next((f for f in (folder, folder.parent) if (f / IDENTITY).is_file() or (f / NO_BROWSER).is_file()), folder)


def pack_details(run, dest, sanitize):
    """The record and the times for a return pack. Returns the manifest entry and the note's text, or empty."""
    run, folder = Path(run), Path(dest) / 'run-details'
    if not (run / IDENTITY).is_file() and not stamps(run):
        return {}, ''
    folder.mkdir(parents=True, exist_ok=True)
    note, data, identity = markdown(run), times(run), read_json(run / IDENTITY)
    (folder / 'run-details.md').write_text('# Run details\n\n' + note, encoding='utf-8')
    write_json(folder / 'stage-times.json', data)
    write_json(folder / 'run-identity.json', identity or {'format': 'sfc-run-identity/1', 'status': UNKNOWN})
    for path in folder.iterdir():
        sanitize(path)
    return {'run_identity': read_json(folder / 'run-identity.json'), 'stage_times': read_json(folder / 'stage-times.json')}, \
        (folder / 'run-details.md').read_text(encoding='utf-8')


def markdown(run):
    """Identity and times for the report's run details and the return pack note."""
    record = read_json(Path(run) / IDENTITY)
    sessions = record.get('sessions') or [{}]
    lines = ['### Run identity', '', '| Detail | Recorded |', '| --- | --- |']
    cell = lambda v: str(v).replace('|', '\\|').replace('\n', ' ')
    for number, s in enumerate(sessions, 1):
        where = ' (session %d)' % number if len(sessions) > 1 else ''

        def known(key):
            item = s.get(key) or {}
            if not isinstance(item, dict) or item.get('value', UNKNOWN) == UNKNOWN:
                return UNKNOWN
            return '%s (%s)' % (item['value'], str(item.get('source', UNKNOWN)).replace('_', ' '))

        def ran(session):
            item = session.get('session_location') or {}
            if not isinstance(item, dict) or item.get('value') not in LOCATIONS:
                return UNKNOWN
            return '%s (%s)' % (LOCATIONS[item['value']], str(item.get('source', UNKNOWN)).replace('_', ' '))
        # The edition is shown by its name; a session another edition recorded is shown by its id.
        shown = paths.EDITION_INFO['title'] if s.get('edition') == paths.EDITION else '%s edition' % s.get('edition', UNKNOWN)
        rows = [('Package', '%s, %s' % (s.get('package_version', UNKNOWN), shown)),
                ('Package fingerprint (PACKAGE-FILES.json)', s.get('package_fingerprint', UNKNOWN)),
                ('Operating system', s.get('operating_system', UNKNOWN)), ('Python', s.get('python_version', UNKNOWN)),
                ('Host application', known('host_application')), ('Model', known('model')),
                ('Model effort', known('model_effort')), ('Where the session ran', ran(s)),
                ('Started', s.get('started_at', UNKNOWN)),
                ('Fresh or continued', s.get('run_is', UNKNOWN))]
        lines += ['| %s%s | %s |' % (name, where, cell(value)) for name, value in rows]
    lines += ['| Run folder | %s |' % cell(record.get('run_folder', UNKNOWN)),
              '| Repeats an earlier run | %s |' % cell(record.get('repeats_earlier_run', UNKNOWN)), '']
    data = times(run)
    lines += ['### Stage times', '', '| Stage | Started | Ended | Minutes | Minutes waiting |', '| --- | --- | --- | --- | --- |']
    for row in data['stages']:
        name = STAGES.get(row['stage'], row['stage']) + (' (continued)' if row['continued'] else '')
        lines.append('| %s | %s | %s | %s | %s |' % tuple(cell(v) for v in (
            name, row['started'], row['ended'], row['minutes'], row['minutes_waiting'])))
    lines += ['', 'Total in the recorded stages: %s minutes, of which %s waiting for the tester and %s working. '
              'Times come from this computer\'s clock; nothing is estimated.' % (
                  data['total_minutes_in_recorded_stages'], data['total_minutes_waiting'], data['total_minutes_working']), '']
    checks = folder_lines(run)
    if checks:
        lines += ['### Browser folder check', '', *['- ' + line for line in checks], '']
    halted = halt_lines(run)
    if halted:
        lines += ['### Browser stage stops', '', *['- ' + line for line in halted], '']
    return '\n'.join(lines)


def insert(run, report):
    """Put the details in the report's Run details section, or replace what an earlier call put there."""
    report = Path(report)
    text = report.read_text(encoding='utf-8-sig')
    block = (BEGIN + '\n' + markdown(run) + '\nThe return pack is made after this report; its README gives that stage.\n' + FINISH)
    if BEGIN in text and FINISH in text:
        head, rest = text.split(BEGIN, 1)
        text = head + block + rest.split(FINISH, 1)[1]
    else:
        text = text.rstrip() + '\n\n## Run details {#run-details}\n\n' + block + '\n'
    temp = report.with_name('.' + report.name + '.tmp')
    temp.write_text(text, encoding='utf-8')
    temp.replace(report)
    return {'status': 'inserted', 'report': report.name}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    for name in ('start', 'details', 'stage', 'wait', 'resume', 'show', 'insert', 'without-browser', 'readiness', 'stop',
                 'choice', 'retry', 'approve-cases'):
        p = sub.add_parser(name)
        p.add_argument('--run', required=True, type=Path)
        if name in ('start', 'details'):
            for key in ('host', 'model', 'effort'):
                p.add_argument('--' + key)
                p.add_argument('--' + key + '-from', choices=SOURCES)
            p.add_argument('--location', choices=list(LOCATIONS), help='only what the host reports or the tester has said')
            p.add_argument('--location-from', choices=LOCATION_SOURCES)
        if name == 'start':
            p.add_argument('--continued', action='store_true')
            p.add_argument('--repeats', help='the earlier run this one repeats, when the tester says so')
            p.add_argument('--stage', choices=STAGES, default='setup', help='the stage this session starts in')
        elif name == 'stage':
            p.add_argument('name', choices=[*STAGES, 'end'])
        elif name == 'wait':
            p.add_argument('name', choices=list(WAITS))
        elif name == 'insert':
            p.add_argument('--report', required=True, type=Path)
        elif name == 'approve-cases':
            p.add_argument('--approval', required=True, help='Run-relative record approving the complete case table')
            p.add_argument('--case-inputs', type=Path)
        elif name == 'without-browser':
            p.add_argument('--reason', required=True)
            p.add_argument('--case-inputs', type=Path)
        elif name in ('readiness', 'stop'):
            p.add_argument('--usable', nargs='*', default=[], choices=list(ROUTE_WORDS),
                           help='the routes that can be used here now')
            p.add_argument('--assistant', help='the name the tester knows the assistant by; kept for later stops in this run')
            p.add_argument('--case-inputs', type=Path)
            if name == 'stop':
                p.add_argument('--cause', required=True, choices=list(CAUSES))
                p.add_argument('--route', choices=list(ROUTE_WORDS), help='the route that stopped')
                p.add_argument('--detail', help='the technical detail, kept in the record and out of the chat')
        elif name == 'choice':
            p.add_argument('name', choices=list(CHOICES))
        elif name == 'retry':
            p.add_argument('--route', required=True, choices=list(ROUTE_WORDS))
    args = parser.parse_args(argv)
    try:
        if args.command == 'start':
            result = start(args.run, host=args.host, host_from=args.host_from, model=args.model, model_from=args.model_from,
                           effort=args.effort, effort_from=args.effort_from, continued=args.continued, repeats=args.repeats,
                           location=args.location, location_from=args.location_from)
            add_stamp(args.run, 'stage', args.stage)
            result = with_gaps(result)
        elif args.command == 'details':
            result = with_gaps(details(args.run, **{k: getattr(args, k) for k in (
                'host', 'host_from', 'model', 'model_from', 'effort', 'effort_from', 'location', 'location_from')}))
        elif args.command in ('stage', 'wait'):
            result = add_stamp(args.run, args.command, args.name)
        elif args.command == 'resume':
            result = add_stamp(args.run, 'resume')
        elif args.command == 'insert':
            result = insert(args.run, args.report)
        elif args.command == 'approve-cases':
            result = approve_cases(args.run, args.approval, args.case_inputs)
        elif args.command == 'without-browser':
            result = without_browser(args.run, args.reason, args.case_inputs)
        elif args.command == 'readiness':
            result = readiness(args.run, args.usable, args.assistant, args.case_inputs)
        elif args.command == 'stop':
            result = stop(args.run, args.cause, route=args.route, usable=args.usable, detail=args.detail,
                          assistant=args.assistant, case_inputs=args.case_inputs)
        elif args.command == 'choice':
            result = choice(args.run, args.name)
        elif args.command == 'retry':
            result = retry(args.run, args.route)
        else:
            sys.stdout.write(markdown(args.run))
            return 0
    except (OSError, ValueError) as error:
        result = {'status': 'not_recorded', 'reason': type(error).__name__,
                  'note': 'Continue the run. This part of the record is written as not recorded.'}
    sys.stdout.write(json.dumps(result, indent=1) + '\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
