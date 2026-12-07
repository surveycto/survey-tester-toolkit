"""Validate session-generated inputs and scripts locally before any live use (v0.4.4).

  <runtime python> check_inputs.py PATH... [--json OUT]

Checks, without executing anything:

* ``case-inputs.csv``: required columns, one value per case/field/instance, known intents, a
  repeat instance on every answer of a field answered more than once, deliberate blanks empty;
* ``*.json``: parses; ``brief.json``/``*brief*.json`` also pass ``browser_session.check_brief``;
* ``*.py``: compiles (syntax only, never run);
* ``*.yaml``/``*.yml``: parses when PyYAML is installed (otherwise reported as unchecked);
* every text file: no credential-like content (via ``privacy_scan``), and no absolute paths to a
  developer's skill installation or historical run folder.

Problems found here are operator or preparation issues, never form findings.
"""
import argparse
import csv
import json
import py_compile
import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True  # keep the installed package byte-identical
sys.path.insert(0, str(HERE))

from browser_session import INTENTS, check_brief  # noqa: E402
from privacy_scan import scan_text  # noqa: E402

DEV_PATH = re.compile(r'(/Users|/home)/[^/\s]+/(\.claude|\.codex|\.agents)/skills/|SurveyTester_R4\d')
BLOCK = {'password_assignment', 'token_or_cookie', 'private_key'}
# A set-up request's "authorization" names the tester's approval note (a run-relative file such as
# evidence/tester-approval.md). That pointer is not a credential; an HTTP Authorization value is.
APPROVAL_POINTER = re.compile(
    r'''(?i)(["']?)\bauthorization\b(\1[ \t]*[:=][ \t]*)(["']?)(?!(?:Bearer|Basic|Digest|Token)\b)'''
    r'''((?:[\w.-]+[/\\])*[\w-][\w.-]*\.[A-Za-z]{1,5})\3(?=[\s,}\]]|$)''')


def _without_approval_pointers(text):
    return APPROVAL_POINTER.sub(lambda m: m[1] + 'approval_note' + m[2] + m[3] + m[4] + m[3], text)


def check_case_inputs(path):
    problems = []
    with Path(path).open(newline='', encoding='utf-8-sig') as stream:
        reader = csv.DictReader(stream)
        cols = set(reader.fieldnames or [])
        for need in ('case_id', 'field_path', 'value'):
            if need not in cols:
                problems.append('missing column %s' % need)
        if problems:
            return problems
        if 'relevance' not in cols:
            problems.append('warning: missing relevance column; scenario/routine classification is unknown')
        if 'kind' in cols:
            problems.append('warning: kind is not relevance; use relevance for scenario/routine')
        seen, by_field = set(), {}
        for n, row in enumerate(reader, 2):
            key = (row['case_id'], row['field_path'], (row.get('instance') or '').strip())
            if key in seen:
                problems.append(
                    'line %d: %s/%s instance %r appears twice. The table holds one value per question. '
                    'To enter a second value at the same question, keep the first value here (with intent '
                    'intended_refusal if the form is expected to refuse it), delete this row, and add the '
                    'further value to the brief\'s allowed_navigation list as %s.'
                    % ((n,) + key + (json.dumps({'action': 'change_answer', 'field': key[1],
                                                 **({'instance': key[2]} if key[2] else {}),
                                                 'new_value': row.get('value') or ''}),)))
            seen.add(key)
            by_field.setdefault(key[:2], set()).add(key[2])
            if row.get('relevance') and row['relevance'].strip().lower() not in ('scenario','routine','scenario-relevant','scenario_relevant','not_shown'):
                problems.append('warning: line %d has unknown relevance' % n)
            intent = (row.get('intent') or '').strip()
            relevance = (row.get('relevance') or '').strip().lower()
            if relevance == 'not_shown' and not intent:
                intent = 'not_shown'
            if not intent and not (row.get('value') or '').strip():
                problems.append('warning: line %d has an unspecified_blank. Set intent to deliberate_blank '
                                'for a visible omission, not_shown for a hidden question, or untouched_default '
                                'to leave the current value alone.' % n)
            if relevance and intent and (relevance == 'not_shown') != (intent == 'not_shown'):
                problems.append('line %d: not_shown relevance and intent must agree' % n)
            if intent and intent not in INTENTS:
                problems.append('line %d: unknown intent %r' % (n, intent))
            if intent in ('deliberate_blank', 'untouched_default', 'not_shown', 'unspecified_blank') and (row.get('value') or '').strip():
                problems.append('line %d: %s has a value' % (n, intent.replace('_', ' ')))
        for (case, field), instances in by_field.items():
            if len(instances) > 1 and '' in instances:
                problems.append('%s/%s is prepared for several repeat instances; give every row its instance'
                                % (case, field))
    return problems


def check_file(path):
    path = Path(path)
    problems = []
    suffix = path.suffix.lower()
    try:
        text = path.read_text(encoding='utf-8-sig')
    except (UnicodeDecodeError, OSError):
        return ['not a readable text file'] if suffix not in ('.xlsx', '.png', '.zip') else []
    hits = {k for k in scan_text(_without_approval_pointers(text)) if k in BLOCK}
    if hits:
        problems.append('credential-like content: %s' % ', '.join(sorted(hits)))
    if DEV_PATH.search(text):
        problems.append('refers to a developer skill installation or historical run folder')
    header = next(csv.reader(text.lstrip('\ufeff').splitlines()[:1]), []) if suffix == '.csv' else []
    if suffix == '.csv' and ('case-inputs' in path.name or {'case_id', 'field_path', 'value'} <= set(header)):
        problems += check_case_inputs(path)
    elif suffix == '.json':
        try:
            data = json.loads(text)
        except ValueError as exc:
            problems.append('invalid JSON: %s' % exc.msg)
        else:
            if 'brief' in path.name and isinstance(data, dict):
                problems += check_brief(data)
    elif suffix == '.py':
        with tempfile.TemporaryDirectory() as tmp:
            try:
                py_compile.compile(str(path), cfile=str(Path(tmp) / 'c.pyc'), doraise=True)
            except py_compile.PyCompileError as exc:
                problems.append('Python syntax error: %s' % str(exc.exc_value).splitlines()[0])
    elif suffix in ('.yaml', '.yml'):
        try:
            import yaml
        except ImportError:
            return problems + ['warning: unchecked: PyYAML not available (prefer case-inputs.csv and JSON)']
        try:
            yaml.safe_load(text)
        except yaml.YAMLError as exc:
            problems.append('invalid YAML: %s' % str(exc).splitlines()[0])
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description='Validate session-generated inputs and scripts locally.')
    parser.add_argument('paths', nargs='+')
    parser.add_argument('--json')
    args = parser.parse_args(argv)
    files = []
    for p in map(Path, args.paths):
        if p.is_dir():
            text_types = {'.md','.txt','.csv','.json','.jsonl','.py','.yaml','.yml','.xml','.toml','.ini','.js','.mjs','.html','.tsv'}
            files.extend(sorted(x for x in p.rglob('*') if x.is_file() and x.suffix.lower() in text_types))
        else:
            files.append(p)
    report = {str(f): check_file(f) for f in files}
    warnings = {k: [msg for msg in items if msg.startswith('warning:')] for k, items in report.items()}
    warnings = {k: items for k, items in warnings.items() if items}
    bad = {k: [msg for msg in items if not msg.startswith('warning:')] for k, items in report.items()}
    bad = {k: items for k, items in bad.items() if items}
    out = {'checked': len(report), 'with_problems': len(bad), 'problems': bad, 'warnings': warnings,
           'classification': 'operator or preparation issue (not a form finding)' if bad else None}
    text = json.dumps(out, indent=2)
    if args.json:
        Path(args.json).write_text(text + '\n', encoding='utf-8')
    print(text)
    return 1 if bad else 0


if __name__ == '__main__':
    raise SystemExit(main())
