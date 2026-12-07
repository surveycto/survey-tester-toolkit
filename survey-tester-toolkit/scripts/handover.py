"""Finish a run: a START_HERE page naming the files to open, and one folder to send to another person.

  <runtime python> handover.py start-here --run RUN --report RUN/report/report.html \
      --case-inputs RUN/cases/case-inputs.csv [--profiles PATH] [--failures PATH ...]
  <runtime python> handover.py return-pack --run RUN --report RUN/report/report.html \
      --case-inputs RUN/cases/case-inputs.csv [--profiles PATH] [--failures PATH ...] [--feedback FILE ...] \
      [--plan FILE] [--form FORM.xlsx] [--form-attachment FILE ...] \
      [--generated FILE ...] [--generation-manifest JSON] [--generator FILE ...]

``start-here`` writes ``RUN/START_HERE.html`` and ``RUN/START_HERE.md``. They link the HTML
report, the respondent profiles (the report's Profiles section unless a separate page is
given), the table of generated case inputs and the failure and assistance record. A CSV of
case inputs also gets a readable ``case-inputs.html`` beside it. A file that was not produced
is listed as not produced, never linked. Machine files stay where they are.

``return-pack`` copies the report (Markdown and HTML), profiles, case inputs, plan, failure
record, the tester's feedback, and on request the form, its attachments and the generation
files into ``RUN/return/return-pack/``. v0.4.16: without ``--plan`` it packs the plan it finds in the
run folder, it packs the run's ``browser-stage-stops.jsonl`` with a copy written out to read, and the
report's Markdown is the rendered copy holding the findings when one is beside it. v0.4.14: the person sharing is responsible for what they
share. The pack does not judge whether anything is real or private and masks nothing: no names
of any kind, servers, groups, email addresses or record keys. It removes credential-like values
(passwords, tokens, cookies, private keys, a user name or password in a link) from packed text,
and keeps user names and home-folder paths out of the run details and its own README and manifest.
``--known-values``, ``--tester-cleared`` and ``--setup`` are retired: accepted, ignored and named in
the result. Sign-in state files, connection files, browser profiles, cookie jars and HAR captures
are never packed. A file with nothing to remove travels byte for byte, the supplied form always.
The pack's README opens with SHARING_NOTE, and the command's result carries the same sentence
with the list of files in the pack, for the session to give the tester.

The finished ZIP filename, member names and text are checked again for credentials. Only a passed archive with matching SHA-256 is recommended as
``RUN/return/return-pack.zip``; a private adjacent check receipt binds that exact archive.
Originals are never changed and matched text is never printed.

v0.4.3: an existing pack is never overwritten or removed. A repeated ``return-pack`` writes
``<name>-r2`` (then ``-r3`` ...). ``return/RETURN-INDEX.json`` and ``return/SEND-THIS.md`` list
every pack and name the newest shareable one canonical, and the run's START_HERE names that zip.
"""
import argparse
import csv
import datetime
import hashlib
import io
import shutil
from html import escape, unescape
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import zipfile

sys.dont_write_bytecode = True  # keep the installed package byte-identical
sys.path.insert(0, str(Path(__file__).resolve().parent))
from iso_time import iso_datetime  # noqa: E402
import privacy_scan  # noqa: E402

LABEL = 'RETURN PACK FOR SHARING'
SHARING_NOTE = 'This pack is going to another person, so make sure nothing in it is real or private before sending.'
TEXT = {'.md', '.html', '.htm', '.csv', '.json', '.jsonl', '.txt', '.tsv'}
# Files that hold, or are, sign-in state, connection settings or a browser profile: never packed, whatever their part.
PRIVATE_FILENAMES = {'.env', 'auth.json', 'cookies.json', 'cookies.txt', 'credentials.json',
                     'credentials.txt', 'password.txt', 'passwords.txt', 'secret.json', 'secrets.json',
                     'token.txt', 'token.json', 'tokens.json', 'session.json', 'state.json',
                     'profile.json', 'browser-state.json', 'storage_state.json', 'storage-state.json',
                     'storage state.json', 'local state', 'login data', 'keychain.json'}
SIGN_IN_SUFFIX = {'.har', '.sqlite', '.db', '.toml'}
# v0.4.10: source code and plain text a generator may need, scanned like any other text.
CODE = {'.py', '.r', '.do', '.js', '.mjs', '.css', '.sh', '.ps1', '.yaml', '.yml', '.xml', '.svg'}
PLUGIN = '.fieldplugin.zip'
MEDIA = privacy_scan.IMAGE | {'.mp3', '.mp4', '.wav', '.m4a', '.ogg', '.webm', '.mov'}
# Folder inside the pack for each part; the parts added in v0.4.10 keep their own file names.
PART_DIR = {'form-attachments': 'form/attachments'}
OWN_NAMES = {'form-attachments', 'generated', 'generator'}
# v0.4.18: whose file it is decides. The tester's own files are copied byte for byte, whatever their text says, and are
# not read for credentials afterwards. The parts the session writes itself are checked for the session's own sign-in
# material (privacy_scan.sanitize with own=True, privacy_scan.session_text).
TESTER_PARTS = {'form', 'form-attachments', 'case-inputs', 'generated', 'generator', 'feedback'}
TESTER_DIRS = tuple(PART_DIR.get(part, part) + '/' for part in sorted(TESTER_PARTS))
SESSION_PARTS = {'report', 'plan', 'failures', 'stops', 'profiles'}
# Plain names for what the pack removes, for messages and the manifest.
CATEGORY_WORDS = {'known_value': 'name from --known-values', 'private_key': 'private key', 'password_assignment': 'password',
                  'token_or_cookie': 'token or cookie', 'url_userinfo': 'user name or password in a link', 'jwt': 'access token'}


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _rel(target, base):
    return os.path.relpath(Path(target).resolve(), Path(base).resolve()).replace(os.sep, '/')


def case_inputs_html(csv_path, destination=None):
    """Render a CSV of generated case inputs as a standalone, readable HTML table."""
    csv_path = Path(csv_path)
    destination = Path(destination or csv_path.with_suffix('.html'))
    with csv_path.open(newline='', encoding='utf-8') as fh:
        rows = list(csv.reader(fh))
    head, body = (rows[0], rows[1:]) if rows else ([], [])
    cells = lambda tag, row: ''.join('<%s>%s</%s>' % (tag, escape(c), tag) for c in row)
    html = ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<title>Generated case inputs</title><style>body{font-family:system-ui,sans-serif;margin:1rem;'
            'color:#1b1b1b;background:#fff}.wrap{overflow-x:auto}table{border-collapse:collapse;font-size:.9rem}'
            'th,td{border:1px solid #ccc;padding:.3rem .5rem;text-align:left;vertical-align:top}'
            'th{background:#f2f2f2;position:sticky;top:0}</style></head><body>'
            '<h1>Generated case inputs</h1><p>%d rows from <code>%s</code>.</p>'
            '<div class="wrap" role="region" tabindex="0" aria-label="Case inputs table">'
            '<table><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div></body></html>\n'
            % (len(body), escape(csv_path.name), cells('th', head),
               ''.join('<tr>%s</tr>' % cells('td', r) for r in body)))
    destination.write_text(html, encoding='utf-8')
    return destination


def _items(run, report, case_inputs, profiles, failures):
    report = Path(report)
    items = [('The report', 'Findings, owner decisions and what is still to check.', report)]
    if profiles:
        items.append(('Respondent profiles', 'Who each test respondent is, the situation tested and the expected outcome.',
                      Path(profiles)))
    else:
        items.append(('Respondent profiles', 'The Profiles section of the report.', (report, 'profiles')))
    items.append(('Generated case inputs', 'The answers prepared for each case, in one table.',
                  Path(case_inputs) if case_inputs else None))
    for f in failures or ():
        items.append(('Failures and assistance', 'Setup problems, failed attempts and help that was needed.', Path(f)))
    if not failures:
        items.append(('Failures and assistance', 'Setup problems, failed attempts and help that was needed.', None))
    return items


def render_hashes(html_text):
    """The SHA-256 values render_report.py writes in a report page's head, by meta name."""
    from html.parser import HTMLParser

    class RenderHead(HTMLParser):
        def __init__(self):
            super().__init__()
            self.in_head = False
            self.hashes = {}

        def handle_starttag(self, tag, attrs):
            if tag == 'head':
                self.in_head = True
            if tag != 'meta' or not self.in_head:
                return
            meta = dict(attrs)
            value = meta.get('content') or ''
            if re.fullmatch('[0-9a-f]{64}', value):
                self.hashes[meta.get('name')] = value

        def handle_endtag(self, tag):
            if tag == 'head':
                self.in_head = False

    head = RenderHead()
    head.feed(html_text)
    return head.hashes


def report_markdown(report):
    """The Markdown that goes with the report's web page. render_report.py writes the Markdown it rendered, with the
    findings put in, beside the page; when the source of the same name differs it is named REPORT.rendered.md (then
    REPORT.rendered-2.md ...). The page's head names its source and that Markdown by their SHA-256, so the rendered copy
    is found by its bytes, and only for a page rendered from this source: a page made from another Markdown is reported
    as differing, as before."""
    md, page = Path(report).with_suffix('.md'), Path(report).with_suffix('.html')
    try:
        hashes = render_hashes(page.read_text(encoding='utf-8')) if page.is_file() else {}
        rendered = hashes.get('sfc-rendered-markdown-sha256')
        if not rendered or md.is_file() and (_sha(md) == rendered or _sha(md) != hashes.get('sfc-source-markdown-sha256')):
            return md
        import glob
        for candidate in sorted(page.parent.glob(glob.escape(page.stem) + '.rendered*.md')):
            if own_file(page.parent, candidate) and _sha(candidate) == rendered:  # found by itself: never through a link
                return candidate
    except (OSError, UnicodeError):
        pass
    return md


def report_hashes(path):
    return {kind: _sha(member) for kind, member in (('md', report_markdown(path)), ('html', Path(path).with_suffix('.html')))
            if member.is_file()}


def report_pair(files, html_source=None):
    """Describe the inputs to sanitization; the copy hash identifies the checked Markdown."""
    pieces = {Path(f['file']).suffix: f for f in files if f['part'] == 'report'}
    md = pieces.get('.md', {})
    hashes = render_hashes(Path(html_source).read_text(encoding='utf-8')) if '.html' in pieces and html_source else {}
    source = hashes.get('sfc-source-markdown-sha256')
    rendered = hashes.get('sfc-rendered-markdown-sha256')
    match = 'unverified'
    if rendered and md.get('source_sha256'):
        match = 'matches' if rendered == md['source_sha256'] else 'differs'
    return {'checked_markdown': md.get('file'), 'checked_copy_sha256': md.get('copy_sha256'),
            'markdown_source_sha256': md.get('source_sha256'), 'html_source_sha256': pieces.get('.html', {}).get('source_sha256'),
            'renderer_input_sha256': source, 'renderer_markdown_sha256': rendered,
            'html_from_packed_markdown': match}


def instant(value):
    try:
        stamp = iso_datetime(value.replace('Z', '+00:00'))
        return stamp.timestamp() if stamp.tzinfo else None
    except (ValueError, AttributeError, OverflowError):
        return None


def report_revision(run, pair, *, local=False):
    """Identify the latest recorded export revision by bytes, even for an older package."""
    private = Path(run).resolve() / 'browser-private'
    revisions = []
    for path in private.glob('revision-completed-*.json'):
        try:
            receipt = json.loads(path.read_text(encoding='utf-8-sig'))
        except (ValueError, OSError):
            return {'status': 'revision_unverified', 'basis': 'unreadable revision receipt'}
        if not isinstance(receipt, dict):
            return {'status': 'revision_unverified', 'basis': 'unrecognized revision receipt'}
        revisions.append(receipt)
    if not revisions:
        return {'status': 'no_completed_revision_recorded'}
    revision = max(revisions, key=lambda r: instant(r.get('completed_at')) or 0)
    def compare(receipt, path_key, hash_key):
        hashes = receipt.get(hash_key) or {}
        basis = 'recorded revision hashes'
        if not hashes and receipt.get(path_key):
            path = (private.parent / receipt[path_key]).resolve()
            if path.is_relative_to(private.parent) and path.is_file():
                hashes = report_hashes(path)
            basis = 'files currently at the legacy receipt path'
        results = {}
        for ext, key in (('md', 'markdown_source_sha256'), ('html', 'html_source_sha256')):
            if pair.get(key):
                results[ext] = ('unknown' if not hashes.get(ext) else
                                'matches' if pair[key] == hashes[ext] else 'differs')
        return results, basis

    matched, basis = compare(revision, 'report', 'report_sha256')
    current = bool(matched) and set(matched.values()) == {'matches'}
    status = ('matches_latest_revision' if current else 'differs_from_latest_revision'
              if 'differs' in matched.values() else 'revision_unverified')
    identity = {'status': status, 'comparison': matched, 'basis': basis,
                'completed_at': revision.get('completed_at'), 'comparison_sha256': revision.get('comparison_sha256')}
    if local and revision.get('report'):
        target = (private.parent / revision['report']).resolve()
        if target.is_relative_to(private.parent):
            identity['revision_report'] = target.relative_to(private.parent).as_posix()
    if status == 'differs_from_latest_revision':
        for older in revisions:
            older_match, _ = compare(older, 'report', 'report_sha256')
            if older_match and set(older_match.values()) == {'matches'}:
                identity.update(status='matches_earlier_revision', packed_comparison_sha256=older.get('comparison_sha256'))
                break
        else:
            prior_match, _ = compare(revision, 'prior_report', 'prior_report_sha256')
            if prior_match and set(prior_match.values()) == {'matches'}:
                identity['status'] = 'holds_pre_revision_report'
    return identity


def record_report_revision(run, receipt):
    """Keep distinct report revisions even if they incorporate the same comparison."""
    from durable_state import write_json
    digest = receipt['comparison_sha256']
    stem = 'revision-completed-' + digest
    path = Path(run) / 'browser-private' / (stem + '.json')
    try:
        write_json(path, receipt, exclusive=True)
    except FileExistsError:
        existing = json.loads(path.read_text(encoding='utf-8-sig'))
        if existing.get('report_sha256') == receipt['report_sha256']:
            return
        identity = hashlib.sha256(json.dumps(receipt['report_sha256'], sort_keys=True).encode()).hexdigest()
        try:
            write_json(path.with_name(stem + '-' + identity + '.json'), receipt, exclusive=True)
        except FileExistsError:
            pass  # This exact comparison and report pair already has an immutable receipt.


def pending_revision(run, report=None):
    marker = Path(run) / 'browser-private/revision-pending.json'
    if not marker.exists(): return None
    pending = json.loads(marker.read_text(encoding='utf-8-sig'))
    if report and Path(report).with_suffix('.md').is_file():
        text = Path(report).with_suffix('.md').read_text(encoding='utf-8')
        if '<!-- supplied-comparison:' + pending['comparison_sha256'] + ' -->' in text:
            record_report_revision(run, {**pending, 'report': _rel(report, run),
                                         'report_sha256': report_hashes(report), 'completed_at': _now()})
            marker.unlink()
            return None
    return {'recorded_at': pending.get('recorded_at'), 'status': pending['next'], 'evidence': 'browser-private/revision-pending.json'}


def start_here(run, report, case_inputs=None, profiles=None, failures=()):
    """Write START_HERE.html and START_HERE.md in the run folder. Returns a result dict."""
    run = Path(run)
    pending = pending_revision(run, report)
    if (run / 'return').is_dir(): _write_index(run, None)
    if case_inputs and Path(case_inputs).suffix.lower() == '.csv' and Path(case_inputs).is_file():
        case_inputs = case_inputs_html(case_inputs, run / 'case-inputs.html')
    rows, missing = [], []
    for title, why, target in _items(run, report, case_inputs, profiles, failures):
        anchor = ''
        if isinstance(target, tuple):
            target, anchor = target
        if target is None or not Path(target).is_file():
            missing.append(title)
            rows.append((title, why, None))
            continue
        href = _rel(target, run) + ('#' + anchor if anchor else '')
        rows.append((title, why, href))
    md = ['# Start here', '', 'Open these files. Everything else in this folder is working material for the testing team.', '']
    for title, why, href in rows:
        md.append('- **%s**: %s' % (title, ('[%s](%s). %s' % (href, href, why)) if href else 'not produced in this run.'))
    send_md, send_html = _send_back(run)
    if pending and not (_index(run) or {}).get('canonical'):
        message = 'New export evidence awaits incorporation in the owner report. See browser-private/revision-pending.json (private).'
        send_md += '\n\n' + message
        send_html += '<p>' + message + '</p>'
    md += ['', send_md, '']
    (run / 'START_HERE.md').write_text('\n'.join(md), encoding='utf-8')
    lis = ''.join('<li><strong>%s</strong>: %s</li>' % (escape(t), ('<a href="%s">%s</a>. %s' % (escape(h), escape(h), escape(w)))
                                                         if h else 'not produced in this run.') for t, w, h in rows)
    (run / 'START_HERE.html').write_text(
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" '
        'content="width=device-width, initial-scale=1"><title>Start here</title><style>body{font-family:system-ui,'
        'sans-serif;max-width:44rem;margin:1rem auto;padding:0 1rem;line-height:1.5;color:#1b1b1b;background:#fff}'
        'li{margin:.5rem 0}a{color:#0b57d0}</style></head><body><h1>Start here</h1><p>Open these files. Everything '
        'else in this folder is working material for the testing team.</p><ul>%s</ul><p>%s</p></body></html>\n'
        % (lis, send_html), encoding='utf-8')
    return {'status': 'written', 'files': ['START_HERE.html', 'START_HERE.md'],
            'links': [h for _, _, h in rows if h], 'not_produced': missing, 'report_revision_pending': pending}


def refresh_owner_report(run, original, latest):
    """Point report and profile links in the existing generated entry pages to the latest revision."""
    import re
    import tempfile

    old = _rel(original, run)
    new = _rel(latest, run)
    # Only these two report links are revised. Separate profiles and all other handover links stay put.
    family = re.escape(old.removesuffix('.html')) + r'(?:-saved-answers-[0-9a-f]+)?\.html'
    changed = []
    for name in ('START_HERE.md', 'START_HERE.html'):
        path = Path(run) / name
        if not path.is_file() or path.is_symlink():
            continue
        text = path.read_text(encoding='utf-8-sig')
        if name.endswith('.md'):
            pattern = r'(\*\*(?:The report|Respondent profiles)\*\*: )\[(' + family + r')(#profiles|)\]\(\2\3\)'
            revised = re.sub(pattern, lambda m: f'{m[1]}[{new}{m[3]}]({new}{m[3]})', text)
        else:
            html_family = re.escape(escape(old.removesuffix('.html'))) + r'(?:-saved-answers-[0-9a-f]+)?\.html'
            pattern = r'(<strong>(?:The report|Respondent profiles)</strong>: )<a href="(' + html_family + r')(#profiles|)">\2\3</a>'
            revised = re.sub(pattern, lambda m: f'{m[1]}<a href="{escape(new)}{m[3]}">{escape(new)}{m[3]}</a>', text)
        if revised == text:
            continue
        with tempfile.NamedTemporaryFile(dir=path.parent, mode='w', encoding='utf-8', delete=False) as stream:
            temporary = Path(stream.name)
            try:
                stream.write(revised)
                stream.close()
                temporary.replace(path)
            finally:
                temporary.unlink(missing_ok=True)
        changed.append(name)
    return changed


INDEX = 'RETURN-INDEX.json'


def _current_sharing_policy(manifest):
    """A pack made by this version (credentials removed) or by an earlier one (identifiers replaced), checked as a finished archive."""
    policy = manifest.get('replacement_policy', {})
    return bool(manifest.get('sharing_status') == 'requires_finished_archive_check' and policy.get('finished_archive_check')
                and (policy.get('credentials') or policy.get('contextual_identifiers') and policy.get('local_paths')))


def _verified_archive(folder, manifest):
    """Only a finished, checked archive with unchanged bytes can be recommended."""
    archive = folder.with_suffix('.zip')
    try:
        check = json.loads(folder.with_suffix('.archive-check.json').read_text(encoding='utf-8-sig'))
        return (_current_sharing_policy(manifest) and check['status'] == 'passed'
                and check['zip_sha256'] == _sha(archive))
    except UnicodeDecodeError as error:
        raise ValueError('Return-pack verification could not decode UTF-8 in ' + str(folder.with_suffix('.archive-check.json'))) from error
    except (OSError, ValueError, KeyError):
        return False


def masked_categories(original, known):
    """The kinds of text in ORIGINAL that the pack removed or masked (never the text itself)."""
    found = sorted(set(privacy_scan.scan_text(original, known)) & privacy_scan.BLOCKING)
    return found or ['other removed text']


def masked_summary(masked):
    """[{'what': 'password', 'places': 2, 'where': [...], 'text': 'password in 2 places: ...'}] in a stable order."""
    out = []
    for category, where in sorted(masked.items()):
        where = list(dict.fromkeys(where))
        word = CATEGORY_WORDS.get(category, category.replace('_', ' '))
        shown = where[:20] + (['and %d more' % (len(where) - 20)] if len(where) > 20 else [])
        out.append({'what': word, 'places': len(where), 'where': where[:50],
                    'text': '%s in %d place%s: %s' % (word, len(where), '' if len(where) == 1 else 's', ', '.join(shown))})
    return out


def column_names(header, width=0):
    """Each column's name: its heading, or its number where there is none; a number is added wherever two names would be the same."""
    labels = [h if h else 'column %d' % (n + 1) for n, h in enumerate(list(header) + [''] * max(0, width - len(header)))]
    while len(set(labels)) < len(labels):
        labels = [l if labels.count(l) == 1 else '%s (column %d)' % (l, n + 1) for n, l in enumerate(labels)]
    return labels


def column_name(header, index, row):
    """A column by its heading, and by its number where the heading does not tell it apart from every other column's name."""
    if row == 1:
        return 'column %d' % (index + 1)
    return column_names(header, index + 1)[index]


def text_masking(source, target, known, own=False):
    """Where the pack removed or masked text in SOURCE: by cell for CSV/TSV, by line otherwise.
    Built from SOURCE against TARGET, the packed copy: only a cell or line that differs is named, so a value that was kept
    (a number or true or false under a credential's name, for example) is never listed as removed. OWN: a file the
    session wrote, where a bare value under a cookie or session name was removed too."""
    text = Path(source).read_text(encoding='utf-8-sig')
    after = Path(target).read_text(encoding='utf-8-sig')
    suffix = Path(source).suffix.lower()
    masked = {}
    if suffix in ('.csv', '.tsv'):
        delimiter = '\t' if suffix == '.tsv' else ','
        reader = csv.reader(io.StringIO(text, newline=''), delimiter=delimiter, strict=True)
        packed = list(csv.reader(io.StringIO(after, newline=''), delimiter=delimiter, strict=True))
        header, private = None, set()
        for n, row in enumerate(reader, 1):
            if header is None:
                header = row
                private = {i for i, v in enumerate(row) if privacy_scan.SECRET_KEY.fullmatch(v.strip())
                           or own and privacy_scan.SESSION_KEY.fullmatch(v.strip())}
            copy = packed[n - 1] if n <= len(packed) else []
            for index, value in enumerate(row):
                if not value or index < len(copy) and copy[index] == value:
                    continue  # kept as it was
                if n > 1 and index in private and index < len(copy) and copy[index] == privacy_scan.SECRET:
                    masked.setdefault('password_assignment' if 'pass' in header[index].lower() or 'pwd' in header[index].lower()
                                      else 'token_or_cookie', []).append('row %d, %s' % (n, column_name(header, index, n)))
                else:
                    for category in masked_categories(value, known):
                        masked.setdefault(category, []).append('row %d, %s' % (n, column_name(header, index, n)))
        return masked_summary(masked)
    # A JSON copy is written out again, so its lines are not the source's; elsewhere a line that is the same in both was kept.
    before_lines, after_lines = text.splitlines(), after.splitlines()
    by_line = (len(before_lines) == len(after_lines)
               and not {suffix, Path(target).suffix.lower()} & {'.json', '.jsonl'})

    def kept(n):
        return by_line and before_lines[n - 1] == after_lines[n - 1]
    numbered = {}
    for category, lines in privacy_scan.scan_content(text, suffix, known).items():
        if category in privacy_scan.BLOCKING:
            lines = {n for n in lines if not kept(n)}
            if lines:
                numbered[category] = lines
    if not numbered:
        for n, line in enumerate(before_lines, 1):
            if line and not kept(n) and privacy_scan.sanitize_string(line, known) != line:
                for category in masked_categories(line, known):
                    numbered.setdefault(category, set()).add(n)
    if own:  # a bare value under a cookie or session name, which the ordinary rules keep
        for n, line in enumerate(before_lines, 1):
            if line and not kept(n) and privacy_scan.session_text(line) != line:
                numbered.setdefault('token_or_cookie', set()).add(n)
    return masked_summary({category: ['line %d' % n for n in sorted(lines)] for category, lines in numbered.items()})


def loose_text(content):
    """Bytes as text for a look at their shape only, whatever their encoding."""
    if content[:2] in (b'\xff\xfe', b'\xfe\xff'):
        return content.decode('utf-16', 'replace')
    try:
        return content.decode('utf-8-sig')
    except UnicodeError:
        return content.decode('latin-1')


def holds_browser_state(content, suffix):
    """Whether a tester's file is a cookie jar or browser storage, read loosely: it need not be UTF-8 or parse."""
    if content.startswith(b'SQLite format 3\x00'):
        return browser_database(content)
    try:
        return browser_state(loose_text(content), suffix, tester=True)
    except (ValueError, csv.Error):
        return False


def browser_database(content):
    """Recognize browser SQLite schemas, not ordinary lookup databases. Never read stored row values."""
    with tempfile.TemporaryDirectory(prefix='sfc-browser-schema-') as folder:
        path = Path(folder) / 'inspect.sqlite'
        path.write_bytes(content)
        database = sqlite3.connect(path.as_uri() + '?mode=ro&immutable=1', uri=True)
        try:
            tables = {}
            for (name,) in database.execute("SELECT name FROM sqlite_master WHERE type='table'"):
                quoted = '"' + name.replace('"', '""') + '"'
                tables[name.casefold()] = {row[1].casefold() for row in database.execute('PRAGMA table_info(' + quoted + ')')}
            for name in ('cookies', 'moz_cookies'):
                columns = tables.get(name, set())
                if ('name' in columns and columns & {'value', 'encrypted_value'}
                        and columns & {'host', 'host_key', 'domain', 'basedomain'}):
                    return True
            for name in ('logins', 'moz_logins'):
                columns = tables.get(name, set())
                if ({'origin_url', 'username_value', 'password_value'} <= columns
                        or {'hostname', 'encryptedusername', 'encryptedpassword'} <= columns):
                    return True
            return (('visits' in tables and {'url', 'last_visit_time'} <= tables.get('urls', set()))
                    or ('moz_historyvisits' in tables and {'url', 'visit_count'} <= tables.get('moz_places', set()))
                    or {'key', 'value'} <= tables.get('itemtable', set())
                    or ({'key', 'value'} <= tables.get('webappsstore2', set())
                        and bool({'scope', 'originkey'} & tables['webappsstore2']))
                    or {'service', 'encrypted_token'} <= tables.get('token_service', set())
                    or ('meta' in tables and {'name', 'value', 'date_created', 'date_last_used'} <= tables.get('autofill', set())))
        except sqlite3.DatabaseError:
            return False  # an unreadable tester file is not classified from its extension or signature alone
        finally:
            database.close()


def check_archive(archive, known=(), name=None, sources=None):
    """Open actual ZIP bytes; check its name, every member name and every text member for credentials.

    Diagnostics contain categories and neutral item numbers, never matched text. This receipt stays beside
    the ZIP so it can bind the final bytes without a hash cycle. The tester's own files (the form, its attachments
    and plug-in bundles, the prepared case inputs, generated data, generator files and feedback) travel as given:
    they are not read for credentials here, and a word such as "password" in one never fails the pack.
    v0.4.20: each of them is compared with its source instead, by SHA-256: with the file itself when ``sources``
    ({path in the pack: source file}) names it, otherwise with the source hash the pack's manifest recorded. They
    need not be UTF-8 or parse.
    """
    archive = Path(archive)
    issues = []
    checked = same = 0

    def inspect(text, item, suffix=''):
        categories = sorted(set(privacy_scan.scan_content(text, suffix, known)) & privacy_scan.BLOCKING)
        if categories:
            issues.append({'item': item, 'categories': categories})
    inspect(name or archive.name, 'archive_name')
    try:
        with zipfile.ZipFile(archive) as z:
            if z.testzip() is not None: issues.append({'item': 'archive', 'categories': ['crc_error']})
            names = z.namelist()
            if len(names) != len(set(names)): issues.append({'item': 'archive', 'categories': ['duplicate_members']})
            recorded = {}
            for listed in (n for n in names if n.endswith('/RETURN-MANIFEST.json')):
                try:
                    recorded = {f['file']: f.get('source_sha256') for f in json.loads(z.read(listed).decode('utf-8-sig'))['files']}
                except (UnicodeError, ValueError, KeyError, TypeError, AttributeError):
                    pass  # an unreadable manifest is reported below, as a text member
            for n, member in enumerate(z.infolist(), 1):
                rel = member.filename.partition('/')[2]
                testers = rel.startswith(TESTER_DIRS)
                if not testers:
                    inspect(member.filename, 'member_name_%d' % n)
                if member.is_dir(): continue
                suffix = Path(rel).suffix.lower()
                try:
                    content = z.read(member)
                    expected = recorded.get(rel)
                    if rel in (sources or {}):
                        try:
                            expected = _sha(sources[rel])
                        except OSError:
                            pass  # the source has gone since the copy: the hash recorded at the copy stands
                    if testers and expected:  # the tester's file: the same bytes as its source, and not sign-in state
                        checked += 1
                        if hashlib.sha256(content).hexdigest() != expected:
                            issues.append({'item': rel, 'categories': ['differs_from_source']})
                        else:
                            same += 1
                        if holds_browser_state(content, suffix):
                            issues.append({'item': rel, 'categories': ['browser_storage_state']})
                        continue
                    if rel.startswith('form/') and (rel.lower().endswith(PLUGIN) or suffix not in TEXT | CODE):
                        continue  # the supplied workbook, the form's media and plug-in bundles, exactly as supplied
                    text = content.decode('utf-8-sig')
                    if suffix not in TEXT | CODE: raise UnicodeError
                    if browser_state(text, suffix, tester=testers):
                        issues.append({'item': rel, 'categories': ['browser_storage_state']})
                    if not testers:
                        inspect(text, rel, suffix=suffix)
                    if member.filename.endswith('.json'): json.loads(text)
                    if suffix in ('.csv', '.tsv'):
                        list(csv.reader(io.StringIO(text, newline=''), strict=True, delimiter='\t' if suffix == '.tsv' else ','))
                    if member.filename.endswith('.jsonl'):
                        for line in text.splitlines():
                            if line.strip(): json.loads(line)
                except (UnicodeError, ValueError, zipfile.BadZipFile, SyntaxError, csv.Error):
                    issues.append({'item': 'member_%d' % n, 'file': rel, 'categories': ['unreadable_or_invalid_text']})
            manifests = [n for n in names if n.endswith('/RETURN-MANIFEST.json')]
            if len(manifests) != 1:
                issues.append({'item': 'archive', 'categories': ['invalid_manifest']})
    except (OSError, zipfile.BadZipFile):
        issues.append({'item': 'archive', 'categories': ['unreadable_archive']})
    return {'format': 'sfc-finished-archive-check/1', 'status': 'blocked' if issues else 'passed', 'shareable': not issues,
            'zip_sha256': _sha(archive), 'issues': issues, 'tester_files': {'checked': checked, 'same_as_source': same}}


def _index(run):
    path = Path(run) / 'return' / INDEX
    try:
        result = json.loads(path.read_text(encoding='utf-8-sig'))
        canonical = result.get('canonical')
        if canonical:
            folder = canonical.get('folder', '')
            if Path(folder).name != folder:
                result['canonical'] = None
            else:
                path = Path(run) / 'return' / folder / 'RETURN-MANIFEST.json'
                manifest = json.loads(path.read_text(encoding='utf-8-sig'))
                if not _verified_archive(Path(run) / 'return' / folder, manifest): result['canonical'] = None
        return result
    except UnicodeDecodeError as error:
        raise ValueError('Return-pack verification could not decode UTF-8 in ' + str(path)) from error
    except (OSError, json.JSONDecodeError):
        return None


def _send_back(run):
    """The START_HERE sentence about sending results back (v0.4.3: names the one canonical pack)."""
    idx = _index(run)
    canonical = (idx or {}).get('canonical')
    if canonical:
        rel = 'return/%s' % canonical['zip']
        note = canonical.get('report_note', '') + ' Do not send anything else from the run folder because it can hold private evidence.'
        return ('**To send results back:** [' + rel + '](' + rel + '). ' + note,
                '<strong>To send results back:</strong> <a href="' + escape(rel) + '">' +
                escape(rel) + '</a>. ' + escape(note))
    return ('**To send results back:** the return pack has not been made yet. Do not send this folder: '
            'it can hold private evidence.',
            '<strong>To send results back:</strong> the return pack has not been made yet. Do not send this '
            'folder: it can hold private evidence.')


def _free_name(base_dir, name):
    """Never overwrite: the first of NAME, NAME-r2, NAME-r3 ... with neither folder nor zip present."""
    n, candidate = 1, name
    while (base_dir / candidate).exists() or (base_dir / (candidate + '.zip')).exists():
        n += 1
        candidate = '%s-r%d' % (name, n)
    return candidate


def _pack_start_here(dest, copied, attachments=None):
    """Owner-facing START_HERE inside the pack: links to the pack's own files, no team instructions."""
    names = {c['part']: [] for c in copied}
    for c in copied:
        names[c['part']].append(c['file'])
    pick = lambda part, ext: next((f for f in names.get(part, []) if f.endswith(ext)), None)
    rows = [('The report', pick('report', '.html') or pick('report', '.md')),
            ('Respondent profiles', pick('profiles', '.html') or ((pick('report', '.html') or '') + '#profiles'
                                                                  if pick('report', '.html') else None)),
            ('Generated case inputs', pick('case-inputs', '.html') or pick('case-inputs', '.csv')),
            ('Failures and assistance', (names.get('failures') or [None])[0])]
    rows += [('Record of stops', file) for file in names.get('stops', ()) if file.endswith('.md')]
    for label, part in [('Tester feedback', 'feedback'), ('Plan', 'plan'), ('Supplied form', 'form'),
                        ("Form attachments", 'form-attachments'), ('Generated rehearsal data', 'generated'),
                        ('Generator, plan and support files', 'generator')]:
        for file in names.get(part, ()):
            rows.append((label, file))
    for item in (attachments or {}).get('not_in_this_pack', ()):
        rows.append(('Form attachment ' + item['file'], None))
    md = ['# Start here', '', 'This is a copy of a test run, made to send to another person. Open these files:', '']
    md += ['- **%s**: %s' % (t, '[%s](%s)' % (h, h) if h else 'not included.') for t, h in rows]
    md += ['', 'Links to raw evidence in the report may not open here; that evidence stays with the testing team.', '']
    (dest / 'START_HERE.md').write_text('\n'.join(md), encoding='utf-8')
    lis = ''.join('<li><strong>%s</strong>: %s</li>' % (escape(t), '<a href="%s">%s</a>' % (escape(h), escape(h))
                                                        if h else 'not included.') for t, h in rows)
    (dest / 'START_HERE.html').write_text(
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, '
        'initial-scale=1"><title>Start here</title><style>body{font-family:system-ui,sans-serif;max-width:44rem;'
        'margin:1rem auto;padding:0 1rem;line-height:1.5;color:#1b1b1b;background:#fff}a{color:#0b57d0}</style>'
        '</head><body><h1>Start here</h1><p>This is a copy of a test run, made to send to another person. Open these files:</p><ul>%s</ul>'
        '<p>Links to raw evidence in the report may not open here; that evidence stays with the testing team.</p>'
        '</body></html>\n' % lis, encoding='utf-8')


def _write_index(run, made):
    """Rewrite return/RETURN-INDEX.json and SEND-THIS.md: every pack found, the newest shareable one canonical.
    Pack folders and zips themselves are never changed or removed."""
    ret = Path(run) / 'return'
    packs = []
    for d in sorted(p for p in ret.iterdir() if p.is_dir()):
        m = d / 'RETURN-MANIFEST.json'
        try:
            man = json.loads(m.read_text(encoding='utf-8-sig')) if m.is_file() else {}
        except UnicodeDecodeError as error:
            raise ValueError('Return-pack verification could not decode UTF-8 in ' + str(m)) from error
        except ValueError:
            man = {}
        z = d.with_suffix('.zip')
        packs.append({'folder': d.name, 'zip': z.name if z.is_file() else None, 'made': man.get('made'),
                      'shareable': _verified_archive(d, man),
                      'zip_sha256': _sha(z) if z.is_file() else None})
    canonical = next((p for p in packs if p['folder'] == made and p['shareable']), None)
    if canonical is None:
        previous = (_index(run) or {}).get('canonical')
        canonical = next((p for p in packs if previous and p['shareable'] and p['folder'] == previous.get('folder')), None)
    if canonical:
        folder = ret / canonical['folder']
        with zipfile.ZipFile(folder.with_suffix('.zip')) as archive:
            member = next(n for n in archive.namelist() if n.endswith('/RETURN-MANIFEST.json'))
            manifest = json.loads(archive.read(member))
        reports = [f['file'] for f in manifest['files'] if f['part'] == 'report']
        canonical['report_files'] = [{'file': f['file'], 'sha256': f.get('copy_sha256')}
                                     for f in manifest['files'] if f['part'] == 'report']
        note = 'Pack made ' + str(manifest.get('made')) + ' contains ' + (', '.join(reports) or 'no owner report') + '.'
        if manifest.get('owner_language', {}).get('ok') is False or manifest.get('owner_language', {}).get('closing_claim_advice'):
            note += ' Review the language advice in RETURN-MANIFEST.json.'
        pair = manifest.get('report_pair') or report_pair(manifest['files'])
        revision = report_revision(run, pair, local=True)
        canonical.update(report_pair=pair, report_revision=revision)
        note += ' Checked Markdown: ' + (pair['checked_markdown'] or 'unavailable') + '.'
        note += ' HTML relationship to the packed Markdown, before credential values were removed: ' + pair['html_from_packed_markdown'] + '.'
        if revision['status'] == 'matches_latest_revision':
            note += ' This pack matches the latest recorded report revision.'
        elif revision['status'] in ('holds_pre_revision_report', 'matches_earlier_revision'):
            note += ' This pack holds an earlier report. A revised report is available in this run.'
        elif revision['status'] == 'differs_from_latest_revision':
            note += ' This pack differs from the latest recorded report revision.'
        elif revision['status'] == 'revision_unverified':
            note += ' Available records cannot establish which revision this pack holds.'
        else:
            note += ' No completed export revision is recorded.'
        if revision.get('revision_report'):
            note += ' Latest revision file: ' + revision['revision_report'] + '.'
        pending = pending_revision(run)
        if pending:
            stamp = pending.get('recorded_at')
            made_at, recorded = instant(manifest.get('made')), instant(stamp)
            predates = made_at is not None and recorded is not None and made_at < recorded
            note += (' This pack predates export evidence recorded at ' if predates else
                     ' Export evidence awaits incorporation, recorded at ') + (stamp or 'unknown time') + '; the report has not been revised.'
        canonical['report_note'] = note
    for p in packs:
        p['role'] = 'canonical' if canonical and p['folder'] == canonical['folder'] else (
            'superseded' if p['shareable'] else 'not shareable')
    index = {'label': LABEL, 'updated': _now(), 'canonical': canonical, 'packs': packs,
             'note': 'Send only the canonical zip. Earlier packs are kept unchanged for the record.'}
    (ret / INDEX).write_text(json.dumps(index, indent=1) + '\n', encoding='utf-8')
    lines = ['# Send this', '']
    lines.append('Send only **%s**.' % canonical['zip'] if canonical else 'No shareable pack yet.')
    if canonical: lines.append(canonical['report_note'])
    lines += ['', 'This is a static note. Before sending, run `handover.py verify-return --run RUN` with the package runtime, '
              'then use only the newly verified canonical file. Compare its current SHA-256 with the passed archive-check receipt. '
              'Any later alteration invalidates the recommendation. Do not send a .pending.zip or .blocked.zip.']
    lines += ['', '| Pack | Role | Made |', '| --- | --- | --- |']
    lines += ['| %s | %s | %s |' % (p['zip'] or p['folder'], p['role'], p['made'] or 'unknown') for p in packs]
    (ret / 'SEND-THIS.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return index


def _refresh_start_here(run):
    """Point an existing run START_HERE at the canonical pack, without changing its links."""
    send_md, send_html = _send_back(run)
    for fname, new in (('START_HERE.md', send_md), ('START_HERE.html', send_html)):
        f = Path(run) / fname
        if not f.is_file():
            continue
        text = f.read_text(encoding='utf-8-sig')
        import re as _re
        if fname.endswith('.md'):
            text = _re.sub(r'(?m)^(To send results back,.*|\*\*To send results back:\*\*.*)$', lambda m: new, text)
        else:
            text = _re.sub(r'<p>(To send results back,|<strong>To send results back:</strong>).*?</p>',
                           lambda m: '<p>%s</p>' % new, text, flags=_re.S)
        f.write_text(text, encoding='utf-8')


def refused(path, accepted=TEXT):
    """Why PATH does not go in a text part of the pack, or None."""
    path = Path(path)
    if (path.name.casefold() in PRIVATE_FILENAMES or path.name.casefold().startswith('.env.')
            or path.name.casefold().startswith('connections') and path.suffix.lower() == '.toml'):
        return 'name suggests credentials, connection settings or browser state; keep this file private'
    if accepted is not None and path.suffix.lower() in SIGN_IN_SUFFIX:
        return ('browser captures, browser databases and connection files are never packed, because they can hold sign-in '
                'state, cookies or connection settings; keep this file private')
    if accepted is not None and path.suffix.lower() not in accepted:
        return 'not a text file this part can carry (%s); send it separately if it is needed' % ', '.join(sorted(accepted))
    return None


PLUGIN_TEXT = {'.js', '.mjs', '.json', '.html', '.htm', '.css', '.txt', '.md', '.svg', '.xml', '.csv'}


def plugin_members(content):
    """Yield (name, text) for every text file in a field plug-in bundle; its other files (pictures, fonts) are not text."""
    with zipfile.ZipFile(io.BytesIO(content)) as bundle:
        for member in bundle.infolist():
            if member.is_dir() or Path(member.filename).suffix.lower() not in PLUGIN_TEXT:
                continue
            try:
                text = bundle.read(member).decode('utf-8-sig')
            except UnicodeError:
                continue
            yield member.filename, text


def pack_plugin(source, target):
    """Copy a field plug-in bundle exactly, whatever it holds and whether or not it opens. Returns (note, refusal)."""
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    except OSError as error:
        target.unlink(missing_ok=True)
        return None, COPY_FAILED % type(error).__name__
    try:
        with zipfile.ZipFile(source) as archive:
            archive.namelist()
        return {'note': 'Exact supplied plug-in bundle.'}, None
    except (zipfile.BadZipFile, OSError, ValueError):
        return {'as_text': 'does_not_parse', 'note': 'Exact supplied plug-in bundle. It does not open as a zip archive. '
                + AS_SUPPLIED}, None


COPY_FAILED = 'the file could not be copied into the pack (%s). Pack again, or send it separately'
AS_SUPPLIED = 'Nothing was changed or left out; this is for whoever opens the pack.'
KIND_WORDS = {'.csv': 'a CSV table', '.tsv': 'a tab-separated table', '.json': 'JSON', '.jsonl': 'JSON, one entry per line'}


def reading_note(source):
    """What to tell whoever opens the pack about a tester's file that does not read as UTF-8 or does not parse.
    Information only: the file is in the pack either way."""
    try:
        readable(source)
        return {}
    except UnicodeError:
        kind, words = 'not_utf8', ('It does not read as UTF-8 text, so it may be saved in another encoding, as a CSV '
                                   'saved from Excel on Windows often is.')
    except (ValueError, csv.Error):
        kind, words = 'does_not_parse', 'It does not read as %s.' % KIND_WORDS.get(source.suffix.lower(), 'its kind of file')
    except OSError:
        return {}
    return {'as_text': kind, 'note': 'Exact supplied file. %s %s' % (words, AS_SUPPLIED)}


def browser_state(raw, suffix, tester=False):
    """Check common cookie jars and browser storage formats under any name."""
    def cookie(value):
        if tester:
            if not isinstance(value, dict):
                return False
            keys = {key.strip().casefold() for key in value}
            # Playwright/Chromium cookie layouts: ordinary lookup columns alone do not establish a cookie.
            return ({'name', 'value'} <= keys and bool(keys & {'domain', 'host'})
                    and len(keys & {'path', 'expires', 'httponly', 'secure', 'samesite'}) >= 2)
        # Keep the session's existing checks; its files can contain its own sign-in state.
        return (isinstance(value, dict) and {'name', 'value'} <= value.keys()
                and bool({'domain', 'path', 'host', 'httpOnly', 'expires', 'secure'} & value.keys()))

    def state(value):
        if isinstance(value, dict):
            keys = {k.casefold() for k in value}
            capture = value.get('log')
            if (isinstance(capture, dict) and {'version', 'creator', 'entries'} <= capture.keys()
                    and isinstance(capture['entries'], list)):
                return True
            if (cookie(value) or keys & {'cookies', 'localstorage', 'sessionstorage'}
                    or {'origins', 'cookies'} <= keys):
                return True
            return any(state(child) for child in value.values())
        return isinstance(value, list) and any(state(child) for child in value)

    try:
        if state(json.loads(raw)):
            return True
    except ValueError:
        for line in raw.splitlines():
            try:
                if line.strip() and state(json.loads(line)):
                    return True
            except ValueError:
                continue  # a saved state in JSON lines has the same shape under any name
    for delimiter in (',', '\t'):
        reader = csv.DictReader(io.StringIO(raw), delimiter=delimiter)
        if cookie(dict.fromkeys(name.strip() for name in reader.fieldnames or ())):
            return True
    return raw.lstrip().startswith('# Netscape HTTP Cookie File')


def _part_refusal(part, source):
    suffix = source.suffix.lower()
    why = refused(source, None if part in TESTER_PARTS else TEXT | CODE if part in OWN_NAMES else TEXT)
    if not why and part in TESTER_PARTS:
        # The tester's file travels whether or not it reads as UTF-8 or parses; only sign-in state is kept out.
        try:
            if holds_browser_state(source.read_bytes(), source.suffix.casefold()):
                why = 'browser cookie or storage state; keep this file private'
        except OSError:
            pass  # reported when the copy is made
    elif not why:
        try:
            if browser_state(source.read_text(encoding='utf-8-sig'), source.suffix.casefold()):
                why = 'browser cookie or storage state; keep this file private'
        except (ValueError, UnicodeError, OSError, csv.Error):
            why = 'unreadable or invalid text; regenerate it as valid UTF-8'
    if not why and part == 'failures' and suffix != '.md':
        if failure_record_form(source) is None:
            why = ('not an assistance entry list or review (read as one JSON document and as one JSON entry per line); '
                   'keep private and reconcile, or pass the Markdown review instead')
    return why


def failure_record_form(source):
    """'.json' or '.jsonl': how a failure record is written, judged by its content, not its name; None if neither."""
    text = Path(source).read_text(encoding='utf-8-sig')
    try:
        data = json.loads(text)
        entries = data.get('entries', data.get('records')) if isinstance(data, dict) else data
        # As assistance.load_entries: a document's entries need an id and what happened.
        if isinstance(entries, list) and all(isinstance(e, dict) and e.get('id') and e.get('what') for e in entries):
            return '.json'
    except ValueError:
        pass
    try:
        lines = [json.loads(line) for line in text.splitlines() if line.strip()]
    except ValueError:
        return None
    # One entry per line; a legacy line may carry a note instead of what.
    if lines and all(isinstance(e, dict) and e.get('what', e.get('note')) for e in lines):
        return '.jsonl'
    return None


STOP_EVENTS = {'readiness': 'Ready check', 'stop': 'Stop', 'choice': "The tester's choice", 'retry': 'Tried again'}


def stop_record(source):
    """Whether SOURCE is the skill's own record of stops (browser-stage-stops.jsonl), judged by its lines: one JSON entry
    per line, at least one of them a readiness, stop, choice or retry. Lines that are not JSON are passed over here."""
    try:
        text = Path(source).read_text(encoding='utf-8-sig')
    except (OSError, UnicodeError):
        return False
    for line in text.splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict) and item.get('event') in STOP_EVENTS:
            return True
    return False


def own_file(folder, path):
    """A file the pack takes by itself: a regular file, not a link, that lies inside FOLDER."""
    try:
        path = Path(path)
        return path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(Path(folder).resolve())
    except (OSError, ValueError):
        return False


def found_plans(run):
    """The plan the session kept in the run folder, found by name as run_record.plan_files finds it (plan.md first): a
    list of one file, or none. v0.4.17: the other files found that way (working notes such as plan-data.md) stay out of
    the pack, and its README and result name them."""
    import run_record
    return run_record.plan_files(run)[:1]


def stops_markdown(packed, destination):
    """Write the packed record of stops out to read: one section per line, every key and value as recorded."""
    def shown(value):
        if isinstance(value, dict):
            return '; '.join('%s: %s' % (str(k).replace('_', ' '), shown(v)) for k, v in value.items()) or 'none'
        if isinstance(value, list):
            return ', '.join(shown(v) for v in value) or 'none'
        if isinstance(value, bool):
            return 'yes' if value else 'no'
        return 'none' if value is None else str(value)
    cell = lambda text: text.replace('|', '\\|').replace('\r', ' ').replace('\n', ' ')
    out = ['# Record of stops', '', 'Each entry of %s in this pack, in the order recorded, with every value as it is in that '
           'file. A stop is a setup stop, not a form finding.' % packed.name, '']
    entries = [line for line in packed.read_text(encoding='utf-8-sig').splitlines() if line.strip()]
    for n, line in enumerate(entries, 1):
        try:
            item = json.loads(line)
        except ValueError:
            item = line
        if not isinstance(item, dict):
            out += ['## %d. Line %d' % (n, n), '', 'Recorded as: %s' % cell(shown(item)), '']
            continue
        event = str(item.get('event', ''))
        out += ['## %d. %s%s' % (n, STOP_EVENTS.get(event, event or 'Entry'), ', ' + str(item['at']) if item.get('at') else ''),
                '', '| Recorded | Value |', '| --- | --- |']
        out += ['| %s | %s |' % (cell(str(key).replace('_', ' ')), cell(shown(value))) for key, value in item.items()]
        out.append('')
    destination.write_text('\n'.join(out), encoding='utf-8')
    return destination


CODE_SPAN = r'(?<![`\\])(?P<ticks>`+)(?!`)(?:(?!\n[ \t]*\n).)+?(?<!`)(?P=ticks)(?!`)'


def _sharing_links(text, src, target, run, mapping):
    """Resolve at the original location; older reports also use run-relative links."""
    from urllib.parse import unquote, urlsplit
    def link(href):
        url = urlsplit(unquote(href))
        if url.scheme.lower() in ('http', 'https', 'mailto') or url.netloc and not url.scheme:
            return href  # v0.4.14: a web link stays as written; a user name or password in it goes with the other credentials
        if url.scheme:
            return None  # a file on this computer (file:) or a script: not something the pack can carry
        if not url.path: return href
        candidates = [(src.parent / url.path).resolve(), (run / url.path).resolve()]
        for candidate in candidates:
            if candidate in mapping:
                return _rel(mapping[candidate], target.parent) + ('#' + url.fragment if url.fragment else '')
        return None
    def md(m):
        dest = link(m[2])
        return '[%s](%s)' % (m[1], dest) if dest is not None else '%s (private evidence; retained by testing team)' % m[1]

    def picture(m):  # on its own, or inside a link that keeps its own destination
        dest = link(m[2])
        return '![%s](%s)' % (m[1], dest) if dest is not None else '%s (private evidence; retained by testing team)' % m[1]
    def html(m):
        dest = link(m[2])
        if dest == m[2]:
            return m[0]
        return '<a href="%s">%s</a>' % (escape(dest, quote=True), m[3]) if dest is not None else '<span>%s (private evidence; retained by testing team)</span>' % m[3]
    def image(m):  # the same for a page's pictures; one written into the page itself stays
        dest = None if m[2].startswith('data:') else link(m[2])
        if m[2].startswith('data:') or dest is not None:
            return m[0] if dest is None else m[0].replace(m[1] + m[2] + m[1], m[1] + escape(dest, quote=True) + m[1], 1)
        alt = re.search(r'\balt=([\"\'])(.*?)\1', m[0], re.S)
        return '<span>%s (private evidence; retained by testing team)</span>' % (alt[2] if alt and alt[2] else 'picture')
    code = CODE_SPAN if src.suffix.lower() == '.md' else r'<(?P<ticks>code|pre)\b[^>]*>.*?</(?P=ticks)>'  # inline code shows a link's own spelling
    outside = lambda pattern, change, flags=0: lambda text: re.sub('(?P<code>%s)|%s' % (code, pattern), lambda m: (
        m[0] if m['code'] else change((m[0], *m.groups()[2:]))), text, flags=flags | re.S)
    def reference(m):  # a reference definition leads where the same inline link would; one that leads nowhere packed is kept
        dest = link(m[2])
        return m[0] if dest is None else m[1] + dest + m[3]
    if src.suffix.lower() == '.md':
        text = re.sub(r'(?m)^([ ]{0,3}\[[^\]\n]+\]:[ \t]*<?)([^\s>]+)(.*)$', reference, text)
    text = outside(r'(?<!\\)!\[([^\]]*)\]\(([^)]+)\)', picture)(text)
    text = outside(r'(?<![\\!])\[((?:!\[[^\]]*\]\([^)]*\)|[^\]])+)\]\(([^)]+)\)', md)(text)
    text = outside(r'<img\b[^>]*?\bsrc=(?P<quote>[\"\'])(.*?)(?P=quote)[^>]*>', image, re.I)(text)
    return outside(r'<a\s+[^>]*href=(?P<quote>[\"\'])(.*?)(?P=quote)[^>]*>(.*?)</a>', html, re.I)(text)


PART_WORDS = {'report': 'the report', 'profiles': 'respondent profiles', 'plan': 'the plan', 'case-inputs': 'generated case inputs',
              'failures': 'the failure and assistance record', 'stops': 'the record of stops', 'form': 'the supplied form',
              'form-attachments': "the form's attachments", 'generated': 'generated fictional data',
              'generator': 'the generator with its plan and support files', 'feedback': "the tester's feedback"}


def _listify(value):
    if value is None:
        return []
    return [Path(value)] if isinstance(value, (str, Path)) else [Path(v) for v in value]


def _left_out(skipped):
    """A plain top-level statement of every requested part that is not in the pack."""
    if not skipped:
        return {}
    items = ['%s %s (%s)' % (s['part'], s['file'], s['reason']) for s in skipped]
    return {'left_out': skipped, 'partial_pack': True,
            'attention': ('This is a partial pack: %d requested part%s left out of it: %s. The pack holds everything else. Tell the tester '
                          'what was left out and why; fix and pack again if the part should travel.'
                          % (len(skipped), ' was' if len(skipped) == 1 else 's were', '; '.join(items)))}


def _named_by_form(form):
    """Attachments the form names, the survey fields whose answer depends on each, and the fields that feed its
    lookups. Read from the workbook; None when it cannot be read. Disabled rows are left out."""
    from openpyxl import load_workbook
    from routes import attachment_inventory
    from verify_definition import rows
    try:
        book = load_workbook(form, read_only=True, data_only=False)
        try:
            occupied = {sheet.title: {str(n): cells for n, cells in rows(book, sheet.title) if cells} for sheet in book}
        finally:
            book.close()
        for sheet, contents in occupied.items():
            occupied[sheet] = {n: c for n, c in contents.items()
                               if c.get('disabled', '').strip().lower() not in ('yes', 'true', 'true()')}
        # Only these sheets are part of the form. Others hold the team's own notes.
        occupied = {sheet: occupied[sheet] for sheet in ('survey', 'choices', 'settings') if sheet in occupied}
        inventory = {i['name']: list(i['references']) for i in attachment_inventory(occupied, Path(form).parent, ())}
        for sheet, contents in occupied.items():
            for n, cells in contents.items():
                for column, value in cells.items():
                    for tag in re.findall(r'<(?:img|audio|video|source)\b[^>]*', value, re.I):
                        source = re.search(r'''\ssrc\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))''', tag, re.I)
                        name = unescape(next((g for g in source.groups() if g), '')).strip() if source else ''
                        if name and not re.match(r'[a-z][a-z0-9+.-]*:|/', name, re.I):
                            places = inventory.setdefault(name, [])
                            place = '%s!%s (%s)' % (sheet, n, column)
                            if place not in places:
                                places.append(place)
    except Exception:  # an unreadable workbook must not stop the pack; it is reported as not checked
        return None
    survey, above, parents, lists = occupied.get('survey', {}), [], {}, {}
    for n, cells in survey.items():
        kind = cells.get('type', '').strip().lower().replace(' ', '_', 1)
        if kind.startswith('end_') and kind[4:] in ('group', 'repeat'):
            above = above[:-1]
            continue
        parents[n] = list(above)
        if kind in ('begin_group', 'begin_repeat'):
            above = above + [n]
        words = cells.get('type', '').split()
        if len(words) > 1 and words[0] in ('select_one', 'select_multiple'):
            lists.setdefault(words[1], []).append(n)
    refs = lambda text: set(re.findall(r'\$\{\s*([^}\s]+)\s*\}', text))
    found = {}
    for attachment, places in sorted(inventory.items()):
        touched, feeders = set(), set()
        for place in places:
            sheet, n, column = re.fullmatch(r'(.*)!(\d+) \((.*)\)', place, re.S).groups()
            if sheet == 'survey':
                touched.add(n)
                feeders |= refs(survey[n].get(column, ''))
            elif sheet == 'choices':
                touched.update(lists.get(occupied[sheet][n].get('list_name', ''), ()))
        while True:
            names = {survey[n].get('name') for n in touched} - {None}
            more = {n for n in parents if n not in touched and (
                touched & set(parents[n]) or any(refs(v) & names for v in survey[n].values()))}
            if not more:
                break
            touched |= more
        found[attachment] = {'named_at': places, 'fields': names | feeders}
    return found


def _cases_needing(name, fields, case_inputs, plan):
    """(cases whose prepared answers touch fields that use an attachment, cases a plan traced to it).

    An answer alone does not show that the question using the attachment is reached."""
    cases, traced = [], []
    try:
        with Path(case_inputs).open(encoding='utf-8-sig', newline='') as stream:
            for row in csv.DictReader(stream):
                field = re.sub(r'\[[^\]]*\]$', '', (row.get('field_path') or '').rsplit('/', 1)[-1])
                if field in fields and (row.get('value') or '').strip() and row.get('case_id'):
                    cases.append(row['case_id'].strip())
    except (OSError, UnicodeError, TypeError, csv.Error):
        pass
    try:
        for a in json.loads(Path(plan).read_text(encoding='utf-8-sig'))['assessments']:
            used = [d.get('dataset') for d in a.get('dataset_dependencies', ())]
            if a.get('path_status') == 'model_supplied' and (
                    any(u and (u if u.lower().endswith('.csv') else u + '.csv') == name for u in used)
                    or any(p.get('attachment') == name for p in a.get('plugin_dependencies', ()))):
                traced.append(a['case_id'])
            elif any(p.get('attachment') == name for p in a.get('plugin_dependencies', ())):
                cases.append(a['case_id'])
    except (OSError, UnicodeError, ValueError, KeyError, TypeError, AttributeError):
        pass
    traced = list(dict.fromkeys(traced))
    cases = [c for c in dict.fromkeys(cases) if c not in traced]
    return {'cases_traced_to_need_it': traced, 'cases_that_may_need_it': cases or ([] if traced else 'not known')}


def _attachments(form, supplied, copied, skipped, case_inputs, plan):
    """What the form names, what is in the pack and what is not. README, manifest and START_HERE all use this."""
    named = _named_by_form(form) if form else None
    packed = [Path(c['file']).name for c in copied if c['part'] == 'form-attachments']
    reasons = {s['file']: s['reason'] for s in skipped if s['part'] == 'form-attachments'}
    absent = []
    for name in dict.fromkeys([*reasons, *(named or {})]):
        if name in packed:
            continue
        reason = reasons.get(name)
        if not reason:
            similar = [p for p in packed if p.lower() == name.lower()]
            reason = ('the form names it with different capital letters from the packed file ' + similar[0] if similar else
                      'the form works its name out while it runs, so no file could be matched' if '${' in name else
                      'the form names it and no file with this name was given to the pack; it may be a server dataset instead')
        entry = (named or {}).get(name, {'named_at': [], 'fields': set()})
        absent.append({'file': name, 'reason': reason, 'named_at': entry['named_at'],
                       **_cases_needing(name, entry['fields'], case_inputs, plan)})
    return {'checked_against_form': named is not None, 'in_this_pack': packed, 'not_in_this_pack': absent}


def _attachment_note(block):
    lines = ['Attachments in this pack: %s.' % (', '.join(block['in_this_pack']) or 'none')]
    for item in block['not_in_this_pack']:
        traced, may = item['cases_traced_to_need_it'], item['cases_that_may_need_it']
        cases = ('The cases that need it are not known.' if may == 'not known' else
                 ' '.join((['Cases the plan traced to it: %s.' % ', '.join(traced)] if traced else [])
                          + (['Cases that may need it, from their prepared answers: %s.' % ', '.join(may)] if may else [])
                          + ['Others may need it too.']))
        lines.append('Attachment not in this pack: %s. Why: %s. %s' % (item['file'], item['reason'], cases))
    if not block['checked_against_form']:
        lines.append('Whether the form names other attachments was not checked, because no readable form was supplied.')
    return '\n'.join(lines) + '\n'


def readable(src, suffix=None):
    """Read and parse SRC as its kind; an error is the file's own."""
    text = src.read_text(encoding='utf-8-sig')
    privacy_scan.content_pieces(text, suffix or src.suffix.lower())


def _attempted(run):
    """The attempt record's reservations in order, or [] when there is none or it cannot be read."""
    ledger = Path(run) / 'attempts.jsonl'
    if not ledger.exists():
        return []
    from attempts import AttemptLedger
    try:
        return list(AttemptLedger(ledger, {}).attempts().values())
    except (OSError, ValueError, KeyError, TypeError):
        return []


def _cases_without_inputs(run, case_inputs, packed):
    """Cases the attempt record names that have no prepared answers in the packed case-input table (all of them when no table
    is packed). v0.4.17: with no attempt record, the cases a run finished without the browser listed. Returns (cases, source)."""
    import run_record
    attempted = list(dict.fromkeys(str(a['case_id']) for a in _attempted(run) if a.get('case_id') is not None))
    source = 'attempts'
    if not attempted:
        attempted, source = [str(c) for c in ((run_record.not_run(run) or {}).get('cases_still_to_run') or [])], 'run_record'
    if not attempted:
        return [], source
    prepared = run_record.prepared_cases(run, case_inputs) if packed else []
    return [case for case in attempted if case not in prepared], source


def case_table(run, packed_sha256):
    """Compare the packed table with approval-time hashes. Older runs retain their reservation or no-browser basis.
    Information for the tester, never a refusal."""
    import run_record
    if not packed_sha256:
        return {'status': 'not_packed'}
    recorded = {}  # case -> the table's hash when it was reserved; the latest reservation wins
    for attempt in _attempted(run):
        if attempt.get('case_inputs_sha256') and attempt.get('case_id') is not None:
            recorded[str(attempt['case_id'])] = attempt['case_inputs_sha256']
    unrun = run_record.not_run(run) or {}
    if not recorded and unrun.get('case_inputs_sha256'):
        recorded = {str(c): unrun['case_inputs_sha256'] for c in unrun.get('cases_still_to_run') or []}
    approval = Path(run) / 'setup' / 'case-table-approvals.json'
    approved = {}
    if own_file(Path(run), approval):
        for entry in json.loads(approval.read_text(encoding='utf-8')):
            approved.update({str(c): entry['sha256'] for c in entry['cases']})
    recorded.update(approved)  # Approval precedes reservation; later edits cannot replace it.
    if not recorded:
        return {'status': 'not_recorded', 'packed_sha256': packed_sha256}
    cases = [c for c, h in recorded.items() if h != packed_sha256]
    if not cases:
        return {'status': 'matches', 'packed_sha256': packed_sha256,
                'basis': 'approval' if approved else 'reservation_or_without_browser'}
    earlier = list(dict.fromkeys(recorded[c] for c in cases))
    return {'status': 'differs', 'packed_sha256': packed_sha256, 'recorded_sha256': earlier[-1], 'cases': cases,
            'basis': 'approval' if approved else 'reservation_or_without_browser',
            'note': 'The case-input table in this pack (%s) is not the one %s %s %s (%s). A value may have been edited '
                    'under the same case ID; check with the tester which table the report describes.' % (
                        packed_sha256[:12], 'cases' if len(cases) > 1 else 'case', ', '.join(cases),
                        ('were' if len(cases) > 1 else 'was') + (' approved from' if approved else
                                                              ' entered from' if _attempted(run) else ' listed from'),
                        ', '.join(h[:12] for h in earlier))}


def cases_only_in_report(run, text, case_inputs, plans=()):
    """Conservative advisory: whole identifiers in this run's case-ID families only."""
    import owner_language
    import run_record
    prepared = run_record.prepared_cases(run, case_inputs)
    if not prepared:
        return []
    attempts = _attempted(run)
    known = {str(c).casefold() for c in [*prepared,
        *(a['case_id'] for a in attempts if a.get('case_id') is not None),
        *((run_record.not_run(run) or {}).get('cases_still_to_run') or []),
        *(a['attempt_id'] for a in attempts if a.get('attempt_id') is not None)]}
    evidence = list(prepared)
    # Read only the selected plan, not arbitrary report words or data files.
    def plan_ids(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key in ('case_id', 'variant_id') and isinstance(item, str):
                    evidence.append(item)
                elif key == 'cases' and isinstance(item, list):
                    evidence.extend(c for c in item if isinstance(c, str))
                plan_ids(item)
        elif isinstance(value, list):
            for item in value:
                plan_ids(item)
    for path in plans:
        try:
            body = Path(path).read_text(encoding='utf-8-sig')
            if Path(path).suffix.casefold() == '.json':
                plan_ids(json.loads(body))
            else:
                evidence.extend(owner_language.cases_named(body))
                column = None
                for line in body.splitlines():
                    if not line.strip().startswith('|'):
                        column = None
                        continue
                    cells = [c.strip().strip('`') for c in line.strip().strip('|').split('|')]
                    headers = [c.casefold().replace('_', ' ') for c in cells]
                    if any(c in ('case', 'case id', 'variant', 'variant id') for c in headers):
                        column = next(i for i, c in enumerate(headers) if c in ('case', 'case id', 'variant', 'variant id'))
                    elif column is not None and column < len(cells):
                        evidence.append(cells[column])
        except (OSError, ValueError):
            continue
    families = set()
    for cid in evidence:
        match = re.fullmatch(r'([A-Za-z][A-Za-z_-]*)([0-9]+)([A-Za-z]|[-_][A-Za-z]+)?', cid)
        if match:
            prefix, number, suffix = match.groups()
            digits = r'[0-9]{%d}' % len(number) if len(number) > 1 and number.startswith('0') else r'[0-9]+'
            families.add(re.escape(prefix) + digits + re.escape(suffix or ''))
    patterns = [re.compile(pattern, re.I) for pattern in families]
    # A form's answer or field key is not evidence of a missing case, even if it shares the prefix.
    if case_inputs:
        try:
            with Path(case_inputs).open(encoding='utf-8-sig', newline='') as stream:
                for row in csv.DictReader(stream):
                    known.update(str(row.get(k) or '').strip().casefold() for k in ('value', 'field_path'))
        except (OSError, ValueError):
            pass
    numeric = any(re.fullmatch(r'[0-9]+', c) for c in prepared)
    explicit = {c.casefold() for c in owner_language.cases_named(text)} if numeric else set()
    found = []
    # Consume full paths, filenames, UUIDs and attempt IDs before deciding whether a token is a case.
    for match in re.finditer(r'[\w/\\-]+(?:[.][\w/\\-]+)*', text):
        candidate = match.group()
        folded = candidate.casefold()
        if folded in known or not (any(p.fullmatch(candidate) for p in patterns)
                or candidate.isdigit() and folded in explicit):
            continue
        before = text[max(0, match.start() - 50):match.start()]
        if re.search(r'\b(?:model|product|finding|record(?: key| id)?|household(?: key| id)?|data key|file|version)\s*[:=]?\s*[`"\']?$', before, re.I):
            continue
        found.append(candidate)
        known.add(folded)
    return found


def revised_by_hand(run, name, pair):
    """v0.4.17 (I-029): the report in this pack differs from the one in the latest earlier pack and no revision was recorded
    for the change, so it was revised by hand. None when there is no earlier pack or the report is the same."""
    earlier = None
    for folder in sorted((Path(run) / 'return').glob('return-pack*/RETURN-MANIFEST.json'),
                         key=lambda p: (len(p.parent.name), p.parent.name)):
        if folder.parent.name == name:
            continue
        try:
            manifest = json.loads(folder.read_text(encoding='utf-8-sig'))
        except (OSError, ValueError):
            continue
        if isinstance(manifest, dict):
            earlier = (folder.parent.name, manifest)
    if not earlier:
        return None
    before = {Path(f.get('file', '')).suffix.lower(): f.get('source_sha256') for f in earlier[1].get('files') or ()
              if isinstance(f, dict) and f.get('part') == 'report'}
    now = {'.md': pair.get('markdown_source_sha256'), '.html': pair.get('html_source_sha256')}
    if not any(now[k] and before.get(k) and now[k] != before[k] for k in now):
        return None
    return {'earlier_pack': earlier[0], 'made': earlier[1].get('made'),
            'note': 'The report differs from the one in %s and no revision was recorded for the change, so it is recorded here '
                    'as revised by hand.' % earlier[0]}


def _copy_text(part, src, target, run, by_source, known):
    """Copy one of the session's own text files into the pack: credentials removed, links to packed files followed.
    Returns (copy note, (page, renamed ids, held fragments) for Markdown and HTML pages, or None)."""
    suffix, own = src.suffix.lower(), part in SESSION_PARTS
    target.parent.mkdir(parents=True, exist_ok=True)
    if suffix not in ('.md', '.html', '.htm'):
        privacy_scan.sanitize(src, target, known=known, suffix=target.suffix.lower() if part == 'failures' else None, own=own)
        changed, page = target.read_bytes() != src.read_bytes(), None
        unrendered = False
    else:
        linked = _sharing_links(src.read_text(encoding='utf-8-sig'), src, target, run, by_source)
        kind = privacy_scan.prose_kind(suffix)
        sanitized = privacy_scan.sanitize_string(linked, known, prose=kind)
        sanitized = privacy_scan.session_text(sanitized) if own else sanitized
        # A fragment naming a value the tester asked to mask is followed as written to the id its heading ends with.
        kept = privacy_scan.kept_fragments(linked, sanitized, known)
        cleaned, renamed = privacy_scan.renamed_anchors(linked, sanitized, kind or 'html', known)
        target.write_text(cleaned, encoding='utf-8')
        changed = cleaned != linked or bool(kept)  # relink masks a held fragment
        unrendered = changed and suffix == '.md' and privacy_scan.rendered('') is None
        page = (target, renamed, kept)
    masked = text_masking(src, target, known, own) if changed else []
    note = {}
    if masked:
        note = {'note': 'Removed: ' + '; '.join(m['text'] for m in masked) + '.', 'masked': masked}
    if unrendered:
        note['note'] = (note.get('note', '') + ' The Markdown renderer was not available, so every formatting mark beside '
                        'removed text was treated as hidden: literal text such as code or escaped characters may have changed '
                        'in this copy.').strip()
    if part == 'failures' and target.suffix.lower() != suffix:
        note['note'] = (note.get('note', '') + ' Packed as %s because the record is %s.' % (
            target.name, 'one JSON document' if target.suffix.lower() == '.json' else 'one JSON entry per line')).strip()
    return note, page


STAGE_FAILED = ('The pack was not finished: %s failed inside the tool (%s). This does not show a fault in your files. '
                'Send this message to the testing team; nothing here is ready to send.')
ACCESS_STAGE_FAILED = ('The pack was not finished: %s could not read or write a file (%s). Check that the run folder and the '
                       'files named can be opened and written, then pack again; nothing here is ready to send.')
RECORDING_FAILED = ("The ZIP passed its check, and its receipt is beside it, but recording it in the run's index and START_HERE "
                    'failed (%s). The ZIP named here may be sent; pack again later to bring the index up to date.')


def return_pack(run, report, *args, **options):
    """_return_pack, with an unexpected failure reported by its stage and kind, never by its message, which could quote the text.
    What was asked for and cannot be used (a ValueError before the copies are made) is raised, its message saying why."""
    stage = ['preparing the pack', None]
    try:
        return _return_pack(run, report, *args, stage=stage, **options)
    except Exception as error:
        if stage[0] == 'preparing the pack' and isinstance(error, ValueError):
            raise
        dest = stage[1]
        status = {'stage': stage[0], 'error': privacy_scan.failure(error)}
        if dest and stage[0] == 'recording the finished pack':
            final, receipt = dest.with_suffix('.zip'), dest.with_suffix('.archive-check.json')
            try:
                check = json.loads(receipt.read_text(encoding='utf-8'))
                passed = final.is_file() and check.get('status') == 'passed' and check.get('zip_sha256') == _sha(final)
            except (OSError, ValueError):
                passed = False
            if passed:  # the ZIP and its receipt are finished and agree; only the run's index is behind
                return {'status': 'packed', 'path': str(dest), 'zip': str(final), 'zip_sha256': check['zip_sha256'],
                        'archive_check': check, 'recording_failed': status, 'note': RECORDING_FAILED % status['error']}
        words = ACCESS_STAGE_FAILED if privacy_scan.access_failed(error) else STAGE_FAILED
        result = {'status': 'blocked', 'path': str(dest) if dest else None, 'failure': status, 'note': words % (status['stage'], status['error'])}
        if dest:
            for made in (dest.with_suffix('.zip'), dest.with_suffix('.pending.zip')):
                if made.is_file() and stage[0] != 'recording the finished pack':
                    made.rename(dest.with_suffix('.blocked.zip'))
                    check = {'format': 'sfc-finished-archive-check/1', 'status': 'blocked', 'shareable': False, 'zip_sha256': _sha(dest.with_suffix('.blocked.zip')),
                             'issues': [{'item': 'archive', 'categories': ['check_failed'], **status}]}
                    try:
                        dest.with_suffix('.archive-check.json').write_text(json.dumps(check, indent=2) + '\n', encoding='utf-8')
                    except OSError as again:  # the ZIP is named blocked whatever the receipt says
                        status['receipt'] = 'not written (%s)' % privacy_scan.failure(again)
                        result['note'] += ' Its receipt could not be written either; the ZIP is named .blocked.zip and must not be sent.'
        return result


def _return_pack(run, report, case_inputs=None, profiles=None, failures=(), known=(), name=None, *, stage, form=None,
                 generated=None, generation_manifest=None, form_attachments=(), generator=(), plan=None, feedback=()):
    """Build one folder to send (and its zip when no credential remains). Returns a result dict.

    v0.4.10: ``generated`` may name several files; ``form_attachments`` carries the form's lookup files,
    plug-in bundles and media; ``generator`` carries the generator script, its plan and support files
    (the generation manifest joins them). These keep their own file names inside the pack.
    v0.4.14: ``feedback`` is the tester's feedback, with or without findings to rate. ``known`` is kept so that older
    callers still run, and ignored: the pack applies no name mask.
    """
    known = ()
    run = Path(run).resolve()
    import run_record
    if run_record.stamps(run):
        run_record.add_stamp(run, 'stage', 'return_pack')
    # Keep --name compatible, but never copy it into a sharing filename.
    requested = 'return-pack'
    import owner_language
    observed_context = owner_language.closing_context(run, workbook=form)
    (run / 'return').mkdir(parents=True, exist_ok=True)
    # v0.4.3: an existing pack is never overwritten or removed; a new one gets the next free -rN name and
    # becomes canonical in return/RETURN-INDEX.json when it is shareable.
    name = _free_name(run / 'return', requested)
    dest = stage[1] = run / 'return' / name
    report = Path(report)
    generated_files = _listify(generated)
    generator_files = _listify(generator)
    if generation_manifest and Path(generation_manifest).name not in {g.name for g in generator_files}:
        generator_files.append(Path(generation_manifest))
    # v0.4.5: the report's Markdown and HTML go in once each, whichever of the two was named.
    # v0.4.16: the Markdown is the rendered copy beside the page when there is one, so both hold the same findings.
    report_md = report_markdown(report)
    wanted = [('report', report.with_suffix('.html')), ('report', report_md)]
    if profiles:
        wanted.append(('profiles', Path(profiles)))
    if case_inputs:
        wanted.append(('case-inputs', Path(case_inputs)))
    # v0.4.16: with no --plan, the plan the session kept in the run folder; v0.4.17: that one file only.
    plans = [Path(plan)] if plan else found_plans(run)
    other_plans = [] if plan else [_rel(p, run) for p in run_record.plan_files(run)[1:]]
    wanted += [('plan', p) for p in plans]
    # v0.4.16: the skill's own record of stops, from the run folder, and when it is given as a failure record.
    def is_stops(path):
        try:
            return path.suffix.lower() in ('.json', '.jsonl') and failure_record_form(path) is None and stop_record(path)
        except (OSError, UnicodeError):
            return False
    failures = [Path(f) for f in failures or ()]
    stop_files = [f for f in failures if f.is_file() and is_stops(f)]
    failures = [f for f in failures if f not in stop_files]
    own_stops = run / run_record.HALTS
    # Found by itself, so taken only as a regular file inside the run folder; a link is reported, not followed.
    linked_stops = (own_stops.is_symlink() or own_stops.is_file()) and not own_file(run, own_stops)
    if own_file(run, own_stops) and own_stops.resolve() not in {s.resolve() for s in stop_files}:
        stop_files.insert(0, own_stops)
    wanted += [('failures', f) for f in failures]
    wanted += [('stops', f) for f in stop_files]
    wanted += [('feedback', f) for f in _listify(feedback)]
    if form:
        wanted.append(('form', Path(form)))
    wanted += [('form-attachments', Path(a)) for a in form_attachments or ()]
    wanted += [('generated', g) for g in generated_files]
    wanted += [('generator', g) for g in generator_files]
    # v0.4.14: each part is its own copy, so one file given under two options goes in under both (I-023).
    neutral, counts, owners, collided = {}, {}, {}, set()
    for part, src in wanted:
        key = (part, src.resolve())
        if key in neutral: continue
        if part in OWN_NAMES:
            # The form names its attachments and a generator names its files: keep those names.
            neutral[key] = src.name
            if owners.setdefault((part, src.name), key) != key:
                collided.add(key)
            continue
        suffix = src.suffix.lower()
        if part == 'failures' and suffix in ('.json', '.jsonl') and src.is_file():
            try:
                suffix = failure_record_form(src) or suffix  # packed under the name its content needs
            except (OSError, UnicodeError):
                pass
        counts[(part, suffix)] = counts.get((part, suffix), 0) + 1
        n = counts[(part, suffix)]
        stem = {'failures': 'assistance', 'stops': 'browser-stage-stops'}.get(part, part)
        neutral[key] = stem + (str(n) if n > 1 else '') + suffix
    mapping = {(part, src.resolve()): dest / PART_DIR.get(part, part) / neutral[(part, src.resolve())] for part, src in wanted
               if src.is_file() and (part, src.resolve()) not in collided and not _part_refusal(part, src)}
    by_source = {}  # where a link to a supplied file leads in the pack: its first copy
    for (part, source), target in mapping.items():
        by_source.setdefault(source, target)
    copied, skipped, done = [], [], set()
    sources = {}  # each tester's file in the pack and where it came from, for the check on the finished ZIP
    renamed, pages = {}, []  # ids changed in a packed page; links in every page follow them
    stage[0] = 'making the sharing copies'
    for part, src in wanted:
        key = (part, src.resolve())
        if key in done:
            continue
        done.add(key)
        if not src.is_file():
            skipped.append({'part': part, 'file': src.name,
                            'reason': 'not produced: there is no file at the path given; check the path, or make the file, then pack again'})
            continue
        why = _part_refusal(part, src)
        if not why and key in collided:
            why = 'another %s file with the same name is already in the pack; rename one and pack again' % part
        if why:
            skipped.append({'part': part, 'file': src.name, 'reason': why})
            continue
        target = mapping[key]
        copy_note = {}
        if part == 'form-attachments' and src.name.lower().endswith(PLUGIN):
            copy_note, why = pack_plugin(src, target)
            if why:
                skipped.append({'part': part, 'file': src.name, 'reason': why})
                continue
        elif part in TESTER_PARTS:
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, target)  # the tester's file, byte for byte, whether or not it reads as text
            except OSError as error:
                target.unlink(missing_ok=True)
                skipped.append({'part': part, 'file': src.name, 'reason': COPY_FAILED % type(error).__name__})
                continue
            copy_note = {'note': 'Exact supplied workbook.' if part == 'form' else 'Exact supplied file.'}
            if part != 'form' and src.suffix.lower() in TEXT | CODE:
                copy_note.update(reading_note(src))
        else:
            try:
                readable(src, target.suffix.lower() if part == 'failures' else None)
            except (OSError, UnicodeError, ValueError, csv.Error):
                skipped.append({'part': part, 'file': src.name, 'reason': 'unreadable or invalid text; regenerate it as valid UTF-8'})
                continue
            try:
                copy_note, page = _copy_text(part, src, target, run, by_source, known)
            except Exception as error:
                target.unlink(missing_ok=True)
                skipped.append({'part': part, 'file': src.name, 'reason': (
                    'the sharing copy failed inside the tool (%s); this does not show a fault in the file. '
                    'Send this message to the testing team' % privacy_scan.failure(error))})
                continue
            if page:
                renamed[page[0].relative_to(dest).as_posix()] = page[1]
                pages.append((page[0], page[2]))
            if part == 'report' and src == report_md and src != report.with_suffix('.md'):
                copy_note['note'] = ('Packed from the rendered copy of the report, which holds the findings the web page shows. '
                                     + copy_note.get('note', '')).strip()
        copied.append({'part': part, 'file': target.relative_to(dest).as_posix(), 'source_sha256': _sha(src),
                       'copy_sha256': _sha(target), **copy_note})
        if part in TESTER_PARTS:
            sources[copied[-1]['file']] = src
    for page, kept in pages:  # a link may lead to a heading in another packed page
        text = page.read_text(encoding='utf-8')
        linked = privacy_scan.relink(text, page.relative_to(dest).as_posix(), renamed, known, kept)
        if linked != text:
            page.write_text(linked, encoding='utf-8')
            for c in copied:
                if c['file'] == page.relative_to(dest).as_posix():
                    c['copy_sha256'] = _sha(page)
    csv_copy = mapping.get(('case-inputs', Path(case_inputs).resolve())) if case_inputs else None
    # A table that does not read as UTF-8 or as a CSV is in the pack as supplied; nothing is rendered or counted from it.
    table_reads = bool(csv_copy and csv_copy.suffix.lower() == '.csv' and csv_copy.is_file() and not reading_note(csv_copy))
    if table_reads:
        page = case_inputs_html(csv_copy)  # rendered from the packed copy, beside it
        copied.append({'part': 'case-inputs', 'file': page.relative_to(dest).as_posix(), 'source_sha256': None,
                       'copy_sha256': _sha(page), 'note': 'rendered from the packed CSV'})
    for record in [c for c in copied if c['part'] == 'stops']:  # written out to read, from the packed copy
        page = stops_markdown(dest / record['file'], (dest / record['file']).with_suffix('.md'))
        copied.append({'part': 'stops', 'file': page.relative_to(dest).as_posix(), 'source_sha256': None,
                       'copy_sha256': _sha(page), 'note': 'written out to read from the packed record of stops'})
    # The report goes in as Markdown and HTML when both exist; one of the pair alone is not a part left out.
    missing = [s for s in skipped if not (s['part'] == 'report' and s['reason'].startswith('not produced')
                                         and any(c['part'] == 'report' for c in copied))]
    if not copied:
        return {'status': 'nothing_to_pack', 'skipped': skipped, **_left_out(missing)}
    attachments = (_attachments(form, form_attachments, copied, skipped, case_inputs, plans[0] if plans else None)
                   if form or form_attachments else None)
    private_attachments = attachments
    not_supplied = [a for a in attachments['not_in_this_pack']
                    if a['file'] not in {s['file'] for s in skipped if s['part'] == 'form-attachments'}] if attachments else []
    if attachments:  # one spelling of each name for every document in the pack
        shown = lambda text: privacy_scan.sanitize_string(text, known)
        attachments = {**attachments, 'not_in_this_pack': [
            {**a, 'file': shown(a['file']), 'reason': shown(a['reason'])} for a in attachments['not_in_this_pack']]}
    stage[0] = 'writing the pack documents'
    _pack_start_here(dest, copied, attachments)
    # The last boundary that can be stamped before the pack's own files are written.
    if run_record.stamps(run):
        run_record.add_stamp(run, 'stage', 'end')
    # Home-folder paths stay out of the shareable run details.
    details, details_note = run_record.pack_details(
        run, dest, lambda path: privacy_scan.sanitize(path, path, known=known, replace_home=True, own=True))
    unrun = run_record.not_run(run)
    if unrun is not None:
        parts = {c['part'] for c in copied}
        absent = [PART_WORDS[p] for p in ('plan', 'profiles', 'case-inputs', 'form') if p not in parts
                  and not (p == 'profiles' and 'report' in parts)]
        absent += ['the attachment ' + a['file'] for a in (attachments or {}).get('not_in_this_pack', ())]
        unsure = attachments is not None and not attachments['checked_against_form'] and 'form' in parts
        browser_stage = {'status': 'not_run', 'statement': 'No case was run in SurveyCTO.', 'reason': unrun.get('reason'),
                         'cases_still_to_run': unrun.get('cases_still_to_run') or [], 'not_in_this_pack': absent}
        browser_note = ('No case was run in SurveyCTO. Prepared cases still to run: %s.%s\n' % (
            ', '.join(browser_stage['cases_still_to_run']) or 'not recorded',
            ' Someone else needs these to run them, and they are not in this pack: %s.' % ', '.join(absent) if absent else
            ' The plan, the prepared answers and the form are in this pack, but the form could not be read to see which attachments it needs.' if unsure else
            ' The plan, the prepared answers, the form and every attachment found in the form are in this pack, so someone else can run them. '
            'The search may not find every name, for example one the form builds while it runs.'))
    else:
        browser_stage, browser_note = None, ''
    # A stop in the browser stage is stated at the top of the pack, so that it is seen without opening the report.
    halted = run_record.halt_summary(run, case_inputs if case_inputs and str(case_inputs).lower().endswith('.csv') else None)
    if halted:
        if browser_stage is None:
            browser_stage = {'status': halted['status'], 'statement': halted['statement'],
                             'cases_still_to_run': halted['cases_not_run']}
            browser_note = '%s %s%s\n' % (halted['statement'], halted['why'], (
                ' Prepared cases not run: %s.' % ', '.join(halted['cases_not_run']) if halted['cases_not_run'] else ''))
        else:
            browser_note = browser_note.rstrip('\n') + ' ' + halted['why'] + '\n'
        browser_stage.update(why=halted['why'], stops=halted['stops'], cases_entered=halted['cases_entered'],
                             cases_submitted=halted['cases_submitted'])
    # v0.4.14 (I-030): a case the attempt record names whose prepared answers are not in this pack.
    without_inputs, inputs_source = (_cases_without_inputs(run, case_inputs, csv_copy is not None and csv_copy.suffix.lower() == '.csv')
                                     if table_reads or csv_copy is None or csv_copy.suffix.lower() != '.csv' else ([], 'attempts'))
    inputs_note = ('Cases in the %s with no prepared answers in this pack: %s. Their answers may be in another '
                   'table or an earlier version of it; add them to the case-input table and pack again if someone else needs '
                   'them.' % ('attempt record' if inputs_source == 'attempts' else 'run record', ', '.join(without_inputs))
                   ) if without_inputs else ''
    # v0.4.17 (I-030): the packed table against the one the cases were entered or listed from.
    table = case_table(run, next((c['source_sha256'] for c in copied if c['part'] == 'case-inputs' and c['source_sha256']), None))
    packed_report = next((dest / c['file'] for c in copied if c['part'] == 'report' and c['file'].endswith('.md')), None)
    only_in_report = (cases_only_in_report(run, packed_report.read_text(encoding='utf-8'), case_inputs, plans)
                      if packed_report and table_reads else [])
    report_note = ('Cases named in the report but not in the case-input table in this pack or the attempt record: %s. Check '
                   'with the tester where their answers are, and add them to the table and pack again if someone else needs '
                   'them.' % ', '.join(only_in_report)) if only_in_report else ''
    # The tester's files travel as given (and the page rendered from the case inputs with them); the session's
    # own text is checked again.
    special = {c['file'] for c in copied if c['part'] in TESTER_PARTS}
    ordinary = [f for f in dest.rglob('*') if f.is_file() and f.relative_to(dest).as_posix() not in special]
    stage[0] = 'scanning the sharing copies'
    scan = privacy_scan.scan(ordinary, known)
    shareable = not scan['blocking_categories']
    summary = {'files_scanned': scan['files_scanned'], 'blocking_categories': scan['blocking_categories'],
               'blocked_files': [{'file': Path(r['file']).relative_to(dest).as_posix(), 'categories': categories}
                                 for r in scan['results']
                                 if (categories := sorted(set(r['findings']) & privacy_scan.BLOCKING))],
               'note': "Matched text is never printed. Only the session's own files are read, for credential-like values."}
    with_names = lambda part, names: PART_WORDS.get(part, part) + (' (%s)' % ', '.join(sorted(set(names)))
                                                                   if part in OWN_NAMES and names else '')
    included = [with_names(p, [Path(c['file']).name for c in copied if c['part'] == p])
                for p in PART_WORDS if any(c['part'] == p for c in copied)]
    left = _left_out(missing)
    if not_supplied:
        left['attention'] = (left.get('attention', '') + ' The form names %s, not in the pack: %s. Tell the tester, give each '
                             'file with --form-attachment and pack again, or say that it is a server dataset.' % (
                                 'an attachment that is' if len(not_supplied) == 1 else '%d attachments that are' % len(not_supplied),
                                 ', '.join(a['file'] for a in not_supplied))).strip()
    if inputs_note:
        left['attention'] = (left.get('attention', '') + ' ' + inputs_note + ' Tell the tester.').strip()
    if report_note:
        left['attention'] = (left.get('attention', '') + ' ' + report_note + ' Tell the tester.').strip()
    if table.get('note'):
        left['attention'] = (left.get('attention', '') + ' ' + table['note'] + ' Tell the tester.').strip()
    stage[0] = 'writing the pack documents'
    checked_report = next((dest / c['file'] for c in copied if c['part'] == 'report' and c['file'].endswith('.md')), None)
    owner_check = ({**owner_language.check(checked_report.read_text(encoding='utf-8'), context=observed_context), 'report_sha256': _sha(checked_report)} if checked_report else {'status': 'not_checked_no_markdown'})
    setup_checks = []
    for pattern in ('setup/*check*.json', 'evidence/*setup*.json'):
        for path in run.glob(pattern):
            try: data = json.loads(path.read_text(encoding='utf-8-sig'))
            except (OSError, ValueError): continue
            if isinstance(data.get('checks'), dict):
                setup_checks.append({'file': 'private-setup-check-%d' % (len(setup_checks) + 1), 'sha256': _sha(path),
                                     'checks': {k: v.get('status') for k,v in data['checks'].items() if isinstance(v, dict)}})
    worker_status = 'private_record_present' if (run / 'knowledge-private/expectation-worker/materials.json').is_file() else 'not_recorded'
    pending = pending_revision(run, report)
    pair = report_pair(copied, report.with_suffix('.html'))
    revision = report_revision(run, pair)
    # Only where no recorded revision accounts for the report: not when it matches an earlier one or is unverified.
    by_hand = (revised_by_hand(run, name, pair) if revision.get('status') in (
        'no_completed_revision_recorded', 'differs_from_latest_revision') else None)
    if by_hand:
        revision['revised_by_hand'] = by_hand
    # Parts that keep their own names in the pack are named here too; the other parts are named by what they are.
    public_skipped = [{**item, 'file': item['file'] if item['part'] in OWN_NAMES else 'omitted ' + item['part']}
                      for item in skipped]
    removed = ("The tester's files are copied byte for byte, whatever their text says: the form, its attachments and "
               'plug-in bundles, the prepared case inputs, the generated files, the generator files and the feedback. '
               "The session's own files (the report, the plan, the run details and records) are checked for the "
               "session's sign-in material: passwords, tokens and cookies are removed (a number alone after a word such "
               'as "password" is kept), and RETURN-MANIFEST.json says what was removed and where. Saved sign-in state, connection files and browser profiles are never '
               'packed. Links in the report and plan to included files open inside this pack; links to run evidence '
               'that is not packed are labelled.\n')
    # v0.4.16: the plan, the record of stops and how to rebuild the generated files, each said in plain words.
    packed_as = lambda part: [c['file'] for c in copied if c['part'] == part]
    plan_record = {'packed': packed_as('plan'), 'found_in_run_folder': not plan and bool(plans), 'not_packed': other_plans}
    plan_record['note'] = (
        'The plan is in this pack: %s%s.' % (', '.join(plan_record['packed']), ', found in the run folder' if not plan else '')
        if plan_record['packed'] else 'The plan given was not packed; RETURN-MANIFEST.json (refused_or_missing) says why.'
        if plans else 'No plan was found in the run folder (a Markdown file with the word "plan" in its name, in plan/ or in the run '
        'folder itself), so this pack holds no plan.') + (
        ' Other files with "plan" in their name were found and not packed, as working files beside the plan: %s. To pack '
        'one of them as the plan instead, give it with --plan.' % ', '.join(other_plans) if other_plans else '')
    stop_files_packed = packed_as('stops')
    stops_record = {'packed': stop_files_packed, 'note': (
        'The record of stops is in this pack: %s as recorded, and %s written out to read.' % (
            ', '.join(f for f in stop_files_packed if not f.endswith('.md')), ', '.join(f for f in stop_files_packed if f.endswith('.md')))
        if stop_files_packed else 'The record of stops was not packed; RETURN-MANIFEST.json (refused_or_missing) says why.'
        if stop_files else 'The run folder\'s %s is a link or lies outside the run folder, so it was not packed.' % run_record.HALTS
        if linked_stops else 'No record of stops (%s) was found in the run folder, so this pack holds none.' % run_record.HALTS)}
    rebuild = ''
    if any(c['part'] == 'generator' and c['file'].endswith('.py') for c in copied):
        rebuild = ('To rebuild the generated files, run the generator from inside generator/, giving it %s as its options and a '
                   'new folder for its output, then compare its files with generated/.\n' % (
                       'the packed form (../form/form.xlsx) and attachments (../form/attachments/)' if 'form' in {c['part'] for c in copied}
                       else 'the form and its attachments'))
    unread = [Path(c['file']).name for c in copied if c.get('as_text')]
    unread_note = ('In this pack as supplied, although %s not read as UTF-8 text or as %s kind of file: %s. Nothing was '
                   'changed or left out; RETURN-MANIFEST.json has a note on each.' % (
                       *(('it does', 'its') if len(unread) == 1 else ('they do', 'their')), ', '.join(unread))) if unread else ''
    (dest / 'README.txt').write_text(
        '%s\n\n%sMade %s by handover.py return-pack.\nContains: %s.\n%s%s%s%s'
        % (SHARING_NOTE, browser_note, _now(), ', '.join(included),
           'Left out: %s. RETURN-MANIFEST.json (refused_or_missing) gives each reason.\n'
           % ', '.join(sorted({with_names(s['part'], [m['file'] for m in missing if m['part'] == s['part']]) for s in missing})) if missing else '',
           plan_record['note'] + '\n' + stops_record['note'] + '\n' + rebuild,
           ''.join(n + '\n' for n in (unread_note, inputs_note, report_note, table.get('note'), (by_hand or {}).get('note')) if n), removed)
        + (_attachment_note(attachments) if attachments else '')
        + ('\n' + details_note if details_note else ''),
        encoding='utf-8')
    manifest = {'label': LABEL, 'made': _now(), 'run': 'test-run', 'sharing_note': SHARING_NOTE,
                'files': [{**c, 'id': 'file-%d' % n} for n, c in enumerate(copied, 1)], 'refused_or_missing': public_skipped,
                **({'left_out': _left_out([shared for shared, item in zip(public_skipped, skipped) if item in missing])['attention']}
                   if missing else {}),
                **({'cases_without_inputs': without_inputs} if without_inputs else {}),
                **({'cases_only_in_report': only_in_report} if only_in_report else {}),
                'privacy_scan': summary, 'sharing_status': 'requires_finished_archive_check',
                # v0.4.17 (I-029): what a reader of the ZIP sees, in words that do not read as a refusal.
                'archive_check': {'status': 'awaiting_separate_check', 'note': (
                    'This manifest was written before the finished ZIP was checked. That check is separate: its receipt, '
                    '%s.archive-check.json, is kept beside the ZIP and says whether the ZIP may be sent.' % name)},
                'case_table': table,
                'sharing_decision': 'Only a passed adjacent archive-check receipt with the matching ZIP SHA-256 authorizes the canonical recommendation.',
                'owner_language': owner_check,
                'setup_self_checks': setup_checks, 'expectation_worker': {'status': worker_status, 'raw_provenance': 'private; not included'},
                **({'form_attachments': attachments} if attachments else {}),
                **details, **({'browser_stage': browser_stage} if browser_stage else {}),
                'replacement_policy': {'credentials': True, 'finished_archive_check': True,
                                       'owner_language_advisory': True},
                'revision_pending': pending, 'report_pair': pair, 'report_revision': revision,
                'plan': plan_record, 'stop_record': stops_record}
    (dest / 'RETURN-MANIFEST.json').write_text(json.dumps(manifest, indent=1) + '\n', encoding='utf-8')
    # The pack's own documents are sharing content too: home-folder paths stay out of them.
    for document in ('README.txt', 'RETURN-MANIFEST.json'):
        privacy_scan.sanitize(dest / document, dest / document, known=known, replace_home=True, own=True)
    pack_files = sorted(f.relative_to(dest).as_posix() for f in dest.rglob('*') if f.is_file())
    result = {'status': 'packed' if shareable else 'blocked', 'path': str(dest), 'files': len(copied),
              'sharing_note': SHARING_NOTE, 'pack_files': pack_files,
              'refused_or_missing': skipped, 'privacy_scan': summary,
              'owner_report': owner_check, 'revision_pending': pending, 'report_pair': pair, 'report_revision': revision,
              'plan': plan_record, 'stop_record': stops_record, 'case_table': table, **left, **({'cases_without_inputs': without_inputs} if without_inputs else {}),
              **({'cases_only_in_report': only_in_report} if only_in_report else {}),
              **({'form_attachments': private_attachments} if private_attachments else {}),
              **({'browser_stage': browser_stage} if browser_stage else {})}
    if shareable:
        stage[0] = 'making the ZIP'
        archive = dest.with_suffix('.pending.zip')
        with zipfile.ZipFile(archive, 'x', zipfile.ZIP_DEFLATED) as zf:
            for f in sorted(dest.rglob('*')):
                if f.is_file():
                    zf.write(f, '%s/%s' % (name, f.relative_to(dest).as_posix()))
        final = dest.with_suffix('.zip')
        stage[0] = 'checking the finished ZIP'
        try:
            check = check_archive(archive, known, sources=sources)
            if check['status'] == 'passed':  # the same bytes under the final name; until it passes, the ZIP stays pending
                check = check_archive(archive, known, name=final.name, sources=sources)
        except Exception as error:
            check = {'format': 'sfc-finished-archive-check/1', 'status': 'blocked', 'shareable': False, 'zip_sha256': _sha(archive),
                     'issues': [{'item': 'archive', 'categories': ['check_failed'], 'stage': stage[0], 'error': privacy_scan.failure(error)}]}
        dest.with_suffix('.archive-check.json').write_text(json.dumps(check, indent=2) + '\n', encoding='utf-8')
        archive.rename(final if check['status'] == 'passed' else dest.with_suffix('.blocked.zip'))
        result['archive_check'] = check
        if check['status'] == 'passed':
            result['zip'] = str(final)
            result['zip_sha256'] = check['zip_sha256']
        else:
            result['status'] = 'blocked'
            result['note'] = STAGE_FAILED % (stage[0], check['issues'][0]['error']) if check['issues'][0].get('error') else 'Finished archive failed inspection. Review the named file and cause in archive_check before making a new pack.'
    else:
        result['note'] = ('A credential is still in the copies listed under privacy_scan. '
                          'Not zipped. Remove it from the original and make a new pack; the originals stay unchanged.')
    stage[0] = 'recording the finished pack'
    if name != requested:
        result['renamed_from'] = requested
    index = _write_index(run, name)
    result['canonical'] = (index['canonical'] or {}).get('zip')
    result['superseded'] = [p['zip'] or p['folder'] for p in index['packs'] if p['role'] == 'superseded']
    _refresh_start_here(run)
    return result


RETIRED = {'tester_cleared': '--tester-cleared is no longer used: the pack does not mask email addresses, so there is nothing to clear.',
           'setup': '--setup is no longer used: the pack does not mask the form link.',
           'known_values': '--known-values is no longer used: the pack does not mask names, so nothing was masked.'}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = parser.add_subparsers(dest='cmd', required=True)
    verify = sub.add_parser('verify-return')
    verify.add_argument('--run', required=True, type=Path)
    for cmd in ('start-here', 'return-pack'):
        p = sub.add_parser(cmd)
        p.add_argument('--run', required=True, type=Path)
        p.add_argument('--report', required=True, type=Path)
        p.add_argument('--case-inputs', type=Path)
        p.add_argument('--profiles', type=Path)
        # v0.4.10: a repeated --failures adds to the list instead of replacing it.
        p.add_argument('--failures', type=Path, nargs='*', default=[], action='extend')
        if cmd == 'return-pack':
            p.add_argument('--feedback', type=Path, action='append', default=[],
                           help="the tester's feedback, with or without findings to rate; repeat for each file")
            p.add_argument('--name')
            p.add_argument('--plan', type=Path, help='the plan (Markdown or JSON), so that someone else can run the prepared cases')
            p.add_argument('--form', type=Path, help='the supplied XLSForm, packed byte for byte')
            p.add_argument('--form-attachment', type=Path, action='append', default=[],
                           help="one of the form's attachments (lookup CSV, .fieldplugin.zip bundle, media); repeat for each")
            p.add_argument('--generated', type=Path, action='append', default=[],
                           help='a file the generation produced (the data file, profiles, navigation, warnings), packed under '
                                'its own name in generated/; repeat for each')
            p.add_argument('--generator', type=Path, action='append', default=[],
                           help='the generator script, its plan or a support file, packed under its own name in generator/; repeat for each')
            p.add_argument('--generation-manifest', type=Path, help='the generation manifest; it is packed with the generator files')
            # Retired in v0.4.14: accepted, so that an older command still runs, and named in the result.
            p.add_argument('--tester-cleared', type=Path, help=argparse.SUPPRESS)
            p.add_argument('--known-values', type=Path, help=argparse.SUPPRESS)
            p.add_argument('--setup', type=Path, action='append', default=[], help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.cmd == 'verify-return':
        index = _write_index(args.run, None)
        _refresh_start_here(args.run)
        result = {'status':'verified' if index['canonical'] else 'blocked', 'canonical':index['canonical']}
    elif args.cmd == 'start-here':
        result = start_here(args.run, args.report, args.case_inputs, args.profiles, args.failures)
    else:
        try:
            result = return_pack(args.run, args.report, args.case_inputs, args.profiles, args.failures, (), args.name,
                                 form=args.form, generated=args.generated, generation_manifest=args.generation_manifest,
                                 form_attachments=args.form_attachment, generator=args.generator, plan=args.plan,
                                 feedback=args.feedback)
        except ValueError as error:
            parser.exit(2, str(error) + '\n')
        retired = [RETIRED[o] for o in ('tester_cleared', 'setup', 'known_values') if getattr(args, o)]
        if retired:
            result['retired_options'] = retired
    sys.stdout.write(json.dumps(result, indent=1) + '\n')
    return 0 if result['status'] in ('written', 'packed', 'verified') and not result.get('recording_failed') else 1


def index_only(run):
    """v0.4.3: index packs already under return/ (made by earlier versions) without making a new one."""
    return _write_index(run, None)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except ValueError as error:
        sys.exit(str(error))
