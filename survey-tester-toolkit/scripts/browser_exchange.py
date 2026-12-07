"""Record browser submission and console evidence locally. Makes no network requests."""
import argparse
import csv
from datetime import datetime, timedelta, timezone
import hashlib
from html import escape
import io
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
from zoneinfo import ZoneInfoNotFoundError

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from attempts import TESTER_ENTRY, role, AttemptError, AttemptLedger, doubtful_match, inferred_key, own_key, save_moment_known, shown_key, withdrawn_keys
from durable_state import publish, write_json as _durable
from iso_time import iso_datetime
from paths import EDITION_INFO
import retrieval
from record_comparison import export_timezone, wide_column
from setup_exclusivity import SetupBusy, no_client_marker
from setup_handoff import (SetupStop, approval_references, check_stable, evidence, handoff, journal,
                           no_unaccounted_submit, require, state_root, submission_setup_supported)

INSTANCE = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z')
MAX_CSV = 16 * 1024 * 1024
SAVE_CLOCK_TOLERANCE = timedelta(seconds=5)


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def private_write(path, value):
    require(not path.is_symlink(), 'private_evidence_path_required')
    _durable(path, value)


def csv_document(raw, *, delimiter=',', encoding='utf-8-sig', max_bytes=MAX_CSV, detected=None):
    require(isinstance(delimiter, str) and delimiter in (',', ';', '\t', '|'), 'unsupported_csv_delimiter')
    require(encoding in ('utf-8', 'utf-8-sig', 'utf-16', 'cp1252'), 'unsupported_csv_encoding')
    require(len(raw) and (max_bytes is None or len(raw) <= max_bytes),
            'incomplete_or_oversize_csv')
    require(not raw.startswith(b'PK\x03\x04'), 'xlsx_is_a_workbook_export_it_as_csv')
    try:
        text = raw.decode(encoding)
    except UnicodeDecodeError:
        if encoding not in ('utf-8','utf-8-sig'):
            raise
        import warnings
        warnings.warn('The CSV is not UTF-8. Reading as cp1252; verify the export encoding.', stacklevel=2)
        encoding = 'cp1252'
        if detected is not None:
            detected['encoding_fallback'] = encoding
        text = raw.decode(encoding)
    if detected is not None:
        detected['encoding'] = encoding
    require(not text.lstrip().startswith('<') and '\x00' not in text, 'export_is_not_csv')
    reader = csv.DictReader(io.StringIO(text, newline=''), delimiter=delimiter, strict=True)
    columns = reader.fieldnames
    try:
        rows = list(reader)
    except csv.Error:
        raise SetupStop('invalid_export_row') from None
    require(all(None not in row and None not in row.values() for row in rows), 'invalid_export_row')
    if columns and columns[-1] == '' and columns.count('') == 1 and all(row.get('') == '' for row in rows):
        columns = columns[:-1]
        for row in rows:
            del row['']
    require(columns and all(columns) and len(set(columns)) == len(columns), 'invalid_export_header')
    return columns, rows


def export_layout(columns, *, repeat_fields=None, settings=None, repeat_files=()):
    """Header evidence and form structure determine scope; acquisition never determines layout."""
    groups = [name[len('SET-OF-'):] for name in columns if name.startswith('SET-OF-')]
    indexed = [column for field in (repeat_fields or []) for column in columns
               if re.fullmatch(re.escape(field) + r'_\d+(?:_\d+)*', column)]
    if groups and not indexed: layout = 'long_main'
    elif indexed or (settings or {}).get('layout') == 'wide': layout = 'wide'
    else: layout = 'unknown'
    return {'layout': layout, 'repeat_groups': groups, 'indexed_repeat_columns': sorted(set(indexed)),
            'repeat_files_available': list(repeat_files),
            'repeat_evidence_needed': groups if layout == 'long_main' and not repeat_files else [],
            'layout_basis': 'CSV header, supplied repeat structure and recorded export settings'}


class Exchange:
    """Record browser evidence under the existing target lock. Never drive the browser."""

    def __init__(self, plan, current, run, fixture_state, origin):
        self.receipt = handoff(read(plan))
        check_stable(self.receipt, handoff(read(current)))
        self.target = self.receipt['target']
        require(submission_setup_supported(self.receipt) and self.target['origin'] == origin,
                'exchange_setup_not_supported')
        self.scope = self.receipt['scope']
        self.run = Path(run).resolve(strict=True)
        self.fixture = fixture_state
        self.ledger = AttemptLedger(self.run / 'attempts.jsonl', {})
        self.private = self.run / 'browser-private'
        if self.receipt.get('field_map'):
            field_map = read(self.evidence_path(self.receipt['field_map']))
            self.receipt['encrypted'] = bool(self.receipt.get('encrypted') or field_map.get('encrypted') or
                                             field_map.get('workbook', {}).get('encrypted'))


    def evidence_path(self, value):
        require(evidence(value), 'run_relative_evidence_required')
        path = (self.run / value).resolve(strict=True)
        require(path.is_relative_to(self.run) and path.is_file(), 'run_relative_evidence_required')
        return path

    def own_attempt(self, attempt):
        target = attempt.get('target') or {}
        return {name: value for name, value in target.items() if name != 'version'} == self.target

    def run_locked(self, operation, payload):
        return journal(self.receipt, self.run, 'assert-ready', fixture_root=self.fixture,
                       on_ready=lambda state, marker: self.locked(operation, payload, state, marker))

    def locked(self, operation, payload, state, marker):
        rows = self.ledger.attempts()
        if operation == 'phase-export':
            return reconcile_phase(self, payload['export'], payload['spec'], state, marker)
        if operation == 'record-export':
            return self.record_export(payload, rows, state)
        if operation == 'compare':
            result = compare_console(self, payload)
            from report_counts import different_version
            for match in result['row_bindings']:
                aid, iid = match['attempt_id'], match['instance_id']
                if not iid or different_version(result.get('versions_by_matched_attempt', {}).get(aid, {})):
                    continue
                if rows[aid].get('submission') == 'confirmed':
                    state.get('pending_submissions', {}).pop(aid, None)
                    continue
                self.ledger.submission_event(aid, 'confirmed', instance_id=iid, outcome='completed',
                                             submission_stage='matched_export',
                                             evidence=[*rows[aid].get('evidence', []), result['export']['file']],
                                             **statement_basis(rows[aid], iid, result['export']['sha256']))
                state.get('pending_submissions', {}).pop(aid, None)
            if result['row_bindings']:
                private_write(marker, state)
            return result
        require(operation in ('begin', 'observe'), 'unknown_exchange_operation')
        aid = payload['attempt_id']
        attempt = rows.get(aid)
        require(attempt and attempt['route'] == 'browser' and self.own_attempt(attempt)
                and attempt.get('authorization') in approval_references(state)
                and (operation == 'observe' and attempt['mode'] in ('submission', 'rehearsal')
                     or attempt['mode'] == 'submission' and attempt['case_id'] in self.scope.get('submission_cases', [])),
                'submission_attempt_not_authorized')
        # The role is stored; the older spellings claude and claude_and_tester are still accepted.
        entered_by = role(payload.get('entered_by'))
        require(entered_by in (None, *TESTER_ENTRY), 'unknown_entered_by')
        require(payload.get('at_save') in (None, True, False), 'at_save_must_be_true_or_false')
        saved_by = role(payload.get('saved_by'))
        require(saved_by in (None, 'assistant', 'tester'), 'unknown_saved_by')
        require(not (saved_by == 'assistant' and entered_by == 'tester'), 'saved_by_conflicts_with_entered_by')
        pending = state.setdefault('pending_submissions', {})
        if operation == 'begin':
            require(not (entered_by or saved_by == 'tester') or payload.get('at_save') is True, 'tester_save_begins_at_save')
            require(no_unaccounted_submit(self.run, rows), 'submission_reconciliation_required')
            require(attempt['outcome'] == 'unknown' and attempt.get('submission', 'none') == 'none'
                    and (not pending or self.receipt['route'] == 'user_prepared_link'
                         and all(rows.get(prior, {}).get('submission') == 'reported'
                                 and item['case_id'] != attempt['case_id'] for prior, item in pending.items())),
                    'submission_already_started_or_resolved')
            require(not any(row.get('submission') in ('uncertain', 'requested_unconfirmed')
                            or row['outcome'] == 'uncertain_submission'
                            for other,row in rows.items() if other != aid), 'submission_reconciliation_required')
            # One case, one saved record: any other attempt of this case that was saved, in either mode, ends it
            # (v0.4.20: a retry reserved before its first attempt turned out to be saved).
            require(not any(row['case_id'] == attempt['case_id'] and row.get('submission') in ('reported', 'arrived', 'confirmed')
                            for other, row in rows.items() if other != aid),
                    'submission_retry_not_permitted: Case %s already has a saved record in this run, so Save is not '
                    'pressed for it again. Nothing was recorded. Record this attempt as not saved, and carry on with '
                    'the other approved cases.' % attempt['case_id'])
            occupied = sum(row.get('submission') in ('confirmed', 'arrived', 'reported', 'uncertain')
                           for row in rows.values())
            require(occupied < self.scope['submissions'], 'submission_budget_exhausted')
            # On a signed-in account the count in the form's submissions view before the save is what
            # later shows that exactly one record arrived for a save shown without a key.
            require(self.receipt['route'] != 'browser_assisted' or 'before_count' in payload
                    or payload.get('no_submissions_view') is True, 'before_count_required')
            pending[aid] = {'initiated_at': now(), 'case_id': attempt['case_id']}
            if 'before_count' in payload:
                count = payload['before_count']
                require(type(count) is int and count >= 0, 'invalid_observed_count_baseline')
                self.evidence_path(payload['count_evidence'])
                pending[aid].update(before_count=count, count_evidence=payload['count_evidence'])
            # A crash between writes leaves the durable stop in place.
            private_write(marker, state)
            self.ledger.submission_event(aid, 'uncertain', submission_stage='initiated',
                                         submission_started_at=pending[aid]['initiated_at'],
                                         **({'entered_by': entered_by} if entered_by else {}),
                                         **({'saved_by': saved_by} if saved_by else {}),
                                         **({'at_save': True} if payload.get('at_save') else {}))
            return {'attempt_id': aid, 'submission': 'uncertain', 'stage': 'intent_recorded'}

        status = payload['submission']
        iid = payload.get('instance_id')
        require(status in ('confirmed', 'arrived', 'reported', 'uncertain', 'refused'), 'unknown_submission_state')
        require(iid is None or isinstance(iid, str) and INSTANCE.fullmatch(iid), 'invalid_instance_id')
        require(status != 'confirmed' or iid, 'confirmed_submission_needs_instance_id')
        require(status != 'refused' or iid is None, 'refused_submission_cannot_include_id')
        old_id = attempt.get('pending_instance_id')
        require(not old_id or iid == old_id, 'observation_does_not_match_prior_instance_id')
        ref = payload['evidence']
        self.evidence_path(ref)
        submission = attempt.get('submission', 'none')
        recover = submission == 'none' and attempt.get('stage') != 'never_began'
        if recover or submission == 'uncertain' and attempt.get('recorded_after_the_fact'):
            # Record a click that already happened, even if it was outside the approved cap.
            if aid not in pending:
                pending[aid] = {'initiated_at': None, 'case_id': attempt['case_id'],
                                'recorded_after_the_fact': True}
                private_write(marker, state)
            if recover:
                self.ledger.submission_event(aid, 'uncertain', submission_stage='recovered_intent',
                                             recorded_after_the_fact=True,
                                             accidental_rehearsal_save=attempt['mode'] == 'rehearsal')
                attempt = self.ledger.attempts()[aid]
        if attempt.get('submission_stage') == 'match_withdrawn' and aid not in pending:
            pending[aid] = {'initiated_at': attempt.get('submission_started_at'), 'case_id': attempt['case_id']}
            private_write(marker, state)
        require(aid in pending, 'no_unresolved_submission')
        if attempt.get('submission') == status and status in ('confirmed', 'arrived', 'refused'):
            # Recover only a marker left behind after the same observation was committed.
            require(attempt.get('instance_id') == iid and ref in attempt.get('evidence', []),
                    'observation_does_not_match_recorded_outcome')
            del pending[aid]
            private_write(marker, state)
            return {'attempt_id': aid, 'submission': status, 'stage': 'recorded_marker_recovered'}
        require(attempt.get('submission') in ('uncertain', 'reported'), 'no_unresolved_submission')
        if status == 'refused':
            require(attempt.get('submission') == 'uncertain' and not old_id, 'cannot_reverse_a_reported_save')
        if status == 'arrived':
            before = pending[aid].get('before_count')
            after = payload.get('after_count')
            require(before is not None and type(after) is int and after == before + 1,
                    'exactly_one_new_record_required')
            require(iid is None, 'record_arrival_does_not_establish_key')
        record = {'attempt_id': aid, 'submission': status, 'submission_stage': 'observed',
                  'evidence': [*attempt.get('evidence', []), ref]}
        if status == 'arrived':
            record['arrival'] = {'before': before, 'after': after, 'evidence': ref,
                                 'baseline_evidence': pending[aid]['count_evidence']}
        if entered_by:
            record['entered_by'] = entered_by
        if saved_by:
            record['saved_by'] = saved_by
        if status == 'reported':
            record['site_reported_success'] = True
            record['submission_observed_at'] = attempt.get('submission_observed_at') or now()
        if status in ('reported', 'arrived', 'confirmed') and attempt['outcome'] == 'uncertain_submission':
            record['outcome'] = 'completed'
        if status == 'refused':
            record['outcome'] = 'failed'
        if status == 'confirmed':
            record['instance_id'] = iid
        elif status in ('reported', 'uncertain') and iid:
            record['pending_instance_id'] = iid
        self.ledger.submission_event(aid, status,
                                     **{k: v for k, v in record.items() if k not in ('attempt_id', 'submission')})
        if status not in ('uncertain', 'reported'):
            del pending[aid]
            private_write(marker, state)
        return record

    def record_export(self, payload, attempts, state):
        meta = self.export_metadata(payload, attempts, state)
        destination = self.private / 'console-export.json'
        raw = self.evidence_path(payload['file']).read_bytes()
        require(hashlib.sha256(raw).hexdigest() == meta['sha256'], 'export_changed_since_download')
        meta['file'] = 'browser-private/console-' + meta['sha256'] + '.csv'
        preserve_supplied(self, raw, meta)
        private_write(self.private / ('console-' + meta['sha256'] + '.json'), meta)
        private_write(destination, meta)
        return meta

    def export_metadata(self, payload, attempts, state, *, supplied_source=None, raw=None):
        source = payload.get('source', 'surveycto_server_console') if supplied_source is not None else 'surveycto_server_console'
        require(source in ('surveycto_server_console', 'surveycto_desktop'), 'unknown_csv_source')
        allowed = ('console_test_only',) if supplied_source is None else ('console_test_only', 'user_test_only')
        approvals = [(self.receipt['authorization'], self.scope)]
        for ref, scope, carried, label_only in earlier_approvals(state, self.scope):
            if supplied_source is not None:
                approvals.extend((ref, item) for item in (scope, carried) if item)
            elif label_only:
                approvals.append((ref, carried))
        export_scopes = [(ref, scope) for ref, scope in approvals if scope['export'] in allowed]
        require(export_scopes, 'test_export_not_authorized')
        approved = {(ref, case) for ref, scope in export_scopes for case in scope.get('submission_cases', [])}
        rehearsal_cases = {(ref, case) for ref, scope in export_scopes for case in scope['cases']}
        submitted = [row for row in attempts.values() if row.get('submission') in
                     ('confirmed', 'arrived', 'reported', 'uncertain')
                     and row['route'] == 'browser'
                     and (self.own_attempt(row) or 'target' not in row and not state)
                     and ((row.get('authorization'), row['case_id']) in approved
                          or row.get('accidental_rehearsal_save')
                          and (row.get('authorization'), row['case_id']) in rehearsal_cases)]
        ids = {own_key(row) for row in submitted} - {None}
        require(submitted, 'no_scoped_export_records')
        scope_ref = payload['scope_evidence']
        scope_file = self.evidence_path(scope_ref)
        proof = payload.get('run_only_evidence')
        run_only = None
        if proof:
            require(proof['kind'] in ('observed_fresh_test_form', 'observed_run_filter')
                    and isinstance(proof['evidence'], list) and proof['evidence'], 'observed_run_scope_required')
            run_only = {'kind': proof['kind'], 'evidence': {
                ref: hashlib.sha256(self.evidence_path(ref).read_bytes()).hexdigest()
                for ref in proof['evidence']}}
        synthetic = run_only is not None
        if supplied_source is None:
            raw_path = self.evidence_path(payload['file'])
            require(raw_path.is_relative_to(self.private) and raw_path != self.private / 'console-export.json',
                    'private_export_required')
            raw = raw_path.read_bytes()
        else:
            raw_path = self.private / f"supplied-{hashlib.sha256(raw).hexdigest()}.csv"
            observed = dict(payload['observed_export_target'])
            observed.pop('version', None)
            require(observed == self.target, 'export_target_or_version_differs')
            deployment_evidence = {}
            for name, claim in self.receipt['identity'].items():
                if claim.get('source') in ('observed', 'user_confirmed'):
                    evidence_file = self.evidence_path(claim['evidence'])
                    deployment_evidence[name] = {**claim, 'sha256': hashlib.sha256(evidence_file.read_bytes()).hexdigest()}
        digest = hashlib.sha256(raw).hexdigest()
        require(digest == payload['sha256'], 'export_changed_since_download')
        delimiter = payload.get('csv_delimiter', ',')
        encoding = payload.get('csv_encoding', 'utf-8-sig')
        detected = {}
        columns, rows = csv_document(raw, delimiter=delimiter, encoding=encoding, detected=detected)
        encoding = detected['encoding']
        key = payload.get('key_column', 'KEY')
        version = payload.get('version_column', 'formdef_version' if 'formdef_version' in columns else None)
        require((key in columns or key is None) and
                (version in columns or version is None) and (key != version or key is None),
                'unrecognized_export_identity_columns')
        record_ids = [row[key] for row in rows if row[key]] if key else []
        mixed = (len(rows) > len(submitted) or len(set(record_ids) - ids) > len(submitted) - len(ids))
        if mixed:
            # Evidence of other submissions invalidates a run-only selector, but
            # a retained returned key still identifies its own record.
            run_only = None
            synthetic = False
        zone = payload.get('timezone')
        if zone:
            export_timezone(zone)
        route = 'surveycto_desktop_csv' if source == 'surveycto_desktop' else 'browser_console_csv'
        layout = export_layout(columns, repeat_fields=payload.get('repeat_fields'),
                               settings=payload.get('export_settings'), repeat_files=payload.get('repeat_files', ()))
        meta = {'route': route, 'source': source, 'target': self.target, **layout,
                'acquisition': 'browser_download',
                'version': self.receipt['bound_version'], 'version_basis': self.receipt['identity']['deployed_version']['source'],
                'encoding_fallback': detected.get('encoding_fallback'), 'scope_evidence': scope_ref,
                'recorded_at': now(), 'sha256': digest, 'file': raw_path.relative_to(self.run).as_posix(),
                'included_record_ids': record_ids, 'requested_record_ids': sorted(ids),
                'synthetic_only': synthetic, 'run_only_evidence': run_only, 'attempt_ids': [row['attempt_id'] for row in submitted],
                'row_count': len(rows), 'version_column_verified': version is not None,
                'version_check_scope': 'keyed_records' if supplied_source is not None and not run_only else 'export',
                'key_column': key, 'version_column': version,
                'locale': payload.get('locale'), 'timezone': zone, 'csv_delimiter': delimiter,
                'csv_encoding': 'utf-8' if encoding == 'utf-8-sig' and not raw.startswith(b'\xef\xbb\xbf') else encoding}
        if supplied_source is not None:
            meta.update(acquisition='tester_supplied_existing_csv', source_file=str(supplied_source),
                        observed_export_target=payload['observed_export_target'],
                        scope_evidence_sha256=hashlib.sha256(scope_file.read_bytes()).hexdigest(),
                        deployment_evidence=deployment_evidence)
        else:
            meta['downloaded_at'] = meta['recorded_at']
        return meta


def earlier_approvals(state, current):
    """Each earlier approval of this target as (reference, scope, carried, label_only). An amendment that
    changed only the export label leaves the saves made before it in the same test scope, so ``carried``
    is that approval read with the label that replaced it (None when the amendment changed more);
    ``label_only`` says nothing but the label changed from it to the current approval."""
    entries = [entry for entry in (state or {}).get('revisions', []) if isinstance(entry, dict)]
    later, label_only, found = current, True, []
    for entry in reversed(entries):
        scope = entry['prior_scope']
        same = {k: v for k, v in scope.items() if k != 'export'} == {k: v for k, v in later.items() if k != 'export'}
        label_only = label_only and same
        carried = dict(scope, export=later['export']) if same else None
        found.append((entry['authorization'], scope, carried, label_only))
        later = carried or scope
    return found


def statement_basis(attempt, iid, digest):
    stated = attempt.get('stated_record') or {}
    if shown_key(attempt) or stated.get('instance_id') != iid:
        return {}
    return {'phase_export': {'sha256': digest, 'method': 'tester_statement',
                             'evidence': stated['evidence'], 'evidence_sha256': stated['sha256']}}


def match_synthetic(attempts, rows, key, selectors, *, selector_gaps=None):
    # Known keys take precedence. Unkeyed selectors can compete only for unclaimed rows.
    known_ids = {own_key(a) for a in attempts} - {None}
    candidates = {}
    for attempt in attempts:
        aid = attempt['attempt_id']
        iid = own_key(attempt)
        expected = selectors.get(attempt['case_id'], {})
        if iid and key:
            candidates[aid] = [i for i, row in enumerate(rows) if row[key] == iid]
        else:
            candidates[aid] = [
                i for i, row in enumerate(rows)
                if expected and (not key or row[key] not in known_ids)
                and all(column in row and row[column] == value for column, value in expected.items())
            ]

    def assign(excluded=None):
        owners = {}
        def visit(aid, seen):
            for i in candidates[aid]:
                if i in seen or (aid, i) == excluded:
                    continue
                seen.add(i)
                if i not in owners or visit(owners[i], seen):
                    owners[i] = aid
                    return True
            return False
        for aid in candidates:
            visit(aid, set())
        return owners

    # Keep each binding that survives all maximum-cardinality interpretations.
    assignment = assign()
    forced = {aid: i for i, aid in assignment.items() if len(assign((aid, i))) < len(assignment)}
    matched, missing, ambiguous = [], [], []
    for attempt in attempts:
        aid = attempt['attempt_id']
        if aid in forced:
            row = rows[forced[aid]]
            matched.append({'attempt_id': aid, 'case_id': attempt['case_id'],
                            'record': row, 'instance_id': row[key] if key else None})
        elif candidates[aid]:
            ambiguous.append({'attempt_id': aid, 'copies': len(candidates[aid])})
        else:
            gap = ('returned_key_absent' if key and own_key(attempt)
                   else (selector_gaps or {}).get(attempt['case_id'], 'no_row_matches_distinguishing_evidence'))
            missing.append({'attempt_id': aid, 'gap': gap})
    mapping = 'unique' if matched and len(matched) == len(attempts) else 'partial' if matched else 'unresolved'
    candidate_rows = {i for indexes in candidates.values() for i in indexes}
    return {'matched': matched, 'missing': missing, 'duplicates': ambiguous,
            'unassigned_export_rows': [i+1 for i in range(len(rows)) if i not in candidate_rows],
            'group_result': {'exported_rows': len(rows), 'eligible_attempts': len(attempts),
                             'individual_mapping': mapping}}


def check_columns(check):
    path = check.get('repeat_path') or ([{'group':check['repeat'], 'index':check.get('index',1)}] if check.get('repeat') else [])
    indexes = [f"{part['group']}[{part['index']}]" for part in path]
    identity = '/'.join([*indexes, check['field']])
    return identity, check.get('column', wide_column(check['field'], path))


def selector_uses_compared_answer(spec, case, keys):
    columns = set()
    for check in spec['expectations'].get(case, []):
        _, column = check_columns(check)
        columns.add(column)
        columns.update(choice['column'] for choice in check.get('choice_columns', {}).values())
    return bool(columns.intersection(keys))


CHECK_FORMAT = ('"expectations": {"CASE": [{"field": "age", "expected": "20", "basis": "coded_prediction"}]}. '
                'Each check names its field and its basis. Correct the spec and rerun on the same CSV.')


def compare_console(exchange, spec, *, meta=None, raw=None, attempts=None):
    if meta is None:
        meta = read(exchange.private / 'console-export.json')
    if raw is None:
        raw = (exchange.run / meta['file']).read_bytes()
    require(hashlib.sha256(raw).hexdigest() == meta['sha256'], 'export_changed_since_download')
    columns, rows = csv_document(raw, delimiter=meta['csv_delimiter'], encoding=meta['csv_encoding'])
    key = meta.get('key_column', 'KEY')
    if attempts is None:
        attempts = exchange.ledger.attempts().values()
    if 'attempt_ids' in meta:
        attempts = [a for a in attempts if a['attempt_id'] in meta['attempt_ids']]
    attempts = list(attempts)
    by_attempt = {a['attempt_id']: a for a in attempts}
    expectations = spec.get('expectations', spec)
    normalized, not_read = {}, []
    for case, checks in expectations.items():
        if isinstance(checks, dict) and isinstance(checks.get('checks'), list):
            checks = checks['checks']
        if not isinstance(checks,list):
            if 'expectations' in spec:
                not_read.append({'case_id': case, 'checks': 'all', 'expected_format': CHECK_FORMAT})
            continue
        normalized[case] = []
        for number, check in enumerate(checks, 1):
            if not isinstance(check, dict) or 'field' not in check or not (
                    {'basis', 'study_expectation', 'coded_prediction'} & set(check)):
                not_read.append({'case_id': case, 'checks': [number], 'expected_format': CHECK_FORMAT})
            elif 'basis' in check:
                normalized[case].append(check)
            else:
                for basis in ('study_expectation','coded_prediction'):
                    if basis in check:
                        normalized[case].append({**check,'basis':basis,'expected':check[basis]})
    if spec.get('form'):
        # The form workbook gives each check its repeat and its type when the check leaves them out.
        from record_comparison import with_form
        from workbook import form_fields
        form = Path(spec['form'])
        fields = form_fields(form if form.is_absolute() else exchange.run / form)
        normalized = {case: [with_form(check, fields) for check in checks] for case, checks in normalized.items()}
    spec = {**spec, 'expectations':normalized}
    child_tables = {}
    for description in meta.get('repeat_files_available', []):
        if isinstance(description, str):
            description = {'file': description}
        file = Path(description['file'])
        if not file.is_absolute():
            file = exchange.run / file
        raw_child = file.read_bytes()
        if description.get('sha256'):
            require(hashlib.sha256(raw_child).hexdigest() == description['sha256'], 'repeat_file_changed')
        _, children = csv_document(raw_child, delimiter=meta['csv_delimiter'], encoding=meta['csv_encoding'])
        group = description.get('group')
        if not group:
            for child in children:
                name = re.search(r'/([^/]+)\[\d+\]$', child.get('KEY',''))
                if name:
                    child_tables.setdefault(name[1], []).append(child)
        else:
            for child in children:
                parent = child.get(description.get('parent_key','PARENT_KEY'))
                child_key = child.get(description.get('child_key','KEY'),'')
                if description.get('ordinal') and not re.search(r'\[\d+\]$', child_key):
                    ordinal = child.get(description['ordinal'],'')
                    if parent and child_key.startswith(parent + '/') and re.fullmatch('[1-9][0-9]*', ordinal):
                        child_key = f'{parent}/{group}[{ordinal}]'
                child_tables.setdefault(group, []).append({**child, 'PARENT_KEY':parent, 'KEY':child_key})
    selector_evidence = {}
    if 'attempt_ids' in meta:
        selectors, gaps = {}, {}
        for attempt in attempts:
            case = attempt['case_id']
            candidate = spec.get('row_selectors', {}).get(case)
            ref = spec.get('row_selector_evidence', {}).get(case)
            if not meta.get('run_only_evidence'):
                gaps[case] = 'missing_observed_run_scope'
            elif not candidate or not ref:
                gaps[case] = 'missing_independent_row_evidence'
            elif selector_uses_compared_answer(spec, case, candidate):
                gaps[case] = 'row_selector_uses_compared_answer'
            elif not set(candidate) <= set(columns):
                gaps[case] = 'distinguishing_column_absent'
            else:
                try:
                    proof = exchange.evidence_path(ref).read_bytes()
                except (SetupStop, OSError):
                    gaps[case] = 'missing_independent_row_evidence'
                else:
                    selectors[case] = candidate
                    selector_evidence[case] = {'file': ref, 'sha256': hashlib.sha256(proof).hexdigest()}
        matched = match_synthetic(attempts, rows, key, selectors, selector_gaps=gaps)
    else:
        matched = retrieval.match(attempts, rows, key_column=key)
    values = []
    keyed_versions = {item['attempt_id']: {'attempt': by_attempt[item['attempt_id']].get('deployed_version'),
                                          'export': item['record'].get(meta.get('version_column'))}
                      for item in matched['matched']}
    eligible_versions = {str(a['deployed_version']) for a in attempts if a.get('deployed_version')}
    other_version_rows = [i for i,row in enumerate(rows,1) if meta.get('version_column') and eligible_versions
                          and row.get(meta['version_column']) and str(row[meta['version_column']]) not in eligible_versions]
    other_versions = []
    for item in matched['matched']:
        checks = spec['expectations'].get(item['case_id'], [])
        for check in checks:
            identity, column = check_columns(check)
            record = item['record']
            if column not in record and identity in record and 'column' not in check:
                column = identity
            value = record.get(column)
            expected = check.get('expected')
            rule = check.get('kind', 'text')
            missing_repeat = meta.get('layout') == 'long_main' and bool(check.get('repeat_path') or check.get('repeat') or any(group + '[' in identity or group + '/' in identity for group in meta.get('repeat_groups', [])))
            if missing_repeat and child_tables:
                from record_comparison import repeat_record
                path = check.get('repeat_path') or ([{'group': check['repeat'], 'index': check.get('index',1)}] if check.get('repeat') else [])
                child = repeat_record(item['instance_id'], path, child_tables)
                if child is not None:
                    record, column = child, check.get('column', check['field'])
                    value = child.get(column)
                    missing_repeat = False
            expected_version = by_attempt[item['attempt_id']].get('deployed_version')
            version_column = meta.get('version_column')
            saved_version = item['record'].get(version_column)
            if expected_version and saved_version and str(expected_version) != str(saved_version):
                state, value = 'other_version', None
                if item['attempt_id'] not in other_versions:
                    other_versions.append(item['attempt_id'])
            elif check.get('encrypted') or spec.get('encrypted') or meta.get('encrypted') or getattr(exchange, 'receipt', {}).get('encrypted'):
                state, value = 'encrypted', None
            elif missing_repeat:
                state, value = 'not_in_this_file', None
            elif rule == 'select_multiple':
                from record_comparison import check_path, wide_choices
                check = wide_choices(check, record, check_path(check) if record is item['record'] else [])
                state, value = retrieval.multiple_choice(record, column, check)
            elif column not in record:
                state = 'column_absent'
            elif rule == 'not_checked':
                state = 'not_checked'
            else:
                state = 'stored_empty' if value == '' else 'stored_value'
            equal = None
            relation = {}
            if state in ('stored_empty', 'stored_value') and 'expected' in check:
                if rule == 'select_multiple':
                    equal = set(value) == set(expected)
                elif rule == 'month_year':
                    equal = retrieval.month_year_equal(value, expected, check.get('format'))
                elif rule in ('date', 'datetime', 'time'):
                    from record_comparison import calendar_reading
                    equal, relation = calendar_reading(value, expected, rule, check.get('format'),
                                                       saved_zone=meta.get('timezone'), entered_zone=check.get('timezone'))
                else:
                    equal = value == str(expected)
            if equal is False and state == 'stored_value' and rule not in ('select_multiple', 'month_year', 'date', 'datetime', 'time'):
                # Written differently: hand over both values and the plain relation; the session judges.
                from record_comparison import written_relation
                relation = written_relation(str(expected), value)
                equal = None if relation else equal
            from record_comparison import mapping_coverage
            values.append({**(mapping_coverage(check) if rule == 'select_multiple' else {}),
                           **({'mapping_source': check['mapping_source']} if check.get('mapping_source') else {}),
                           'attempt_id': item['attempt_id'], 'instance_id': item.get('instance_id'), 'field': identity, 'column': column,
                           'expected': expected, 'basis': check['basis'], 'saved': value, 'state': state, **relation,
                           'assessment': 'unverified' if equal is None else 'match' if equal else 'difference',
                           'evidence': meta['file'],
                           'repeat_evidence_needed': [part['group'] for part in check.get('repeat_path', [])] if missing_repeat else []})
    for item in matched['missing'] + matched['duplicates']:
        values.append({'attempt_id': item['attempt_id'],
                       'state': 'record_absent' if 'copies' not in item else 'record_ambiguous',
                       'gap': item.get('gap', 'multiple_possible_row_assignments' if 'copies' in item else 'returned_key_absent'),
                       'assessment': 'unverified', 'evidence': meta['file']})
    contract = spec.get('provisional_export_contract')
    format_check = {'status': 'not_checked'}
    if contract is not None:
        expected_columns = contract['headers']
        optional = set(contract.get('variable_repeat_columns', []))
        actual_fixed = [name for name in columns if name not in optional]
        expected_fixed = [name for name in expected_columns if name not in optional]
        actual_format = {'delimiter': meta['csv_delimiter'], 'quoting': 'CSV double quotes',
                         'encoding': meta['csv_encoding'],
                         'timezone': meta['timezone'], 'locale': meta['locale']}
        format_check = {'status': 'compared', 'headers': columns, 'expected_headers': expected_columns,
                        'fixed_header_order_matches': actual_fixed == expected_fixed,
                        'variable_repeat_columns_present': [name for name in columns if name in optional],
                        'context': actual_format,
                        'differences': {key: {'expected': contract[key], 'actual': value}
                                        for key, value in actual_format.items()
                                        if key in contract and contract[key] != value}}
    return {**({'checks_not_read': not_read} if not_read else {}),
            'saved_value_comparison': values, 'export_format_comparison': format_check,
            'matching': {k: v for k, v in matched.items() if k != 'matched'},
            'selector_evidence': selector_evidence, 'export': meta, 'versions_by_matched_attempt': keyed_versions, 'other_version_not_compared': other_versions, 'other_version_export_rows': other_version_rows,
            'row_bindings': [{'attempt_id': row['attempt_id'], 'instance_id': row['instance_id']}
                             for row in matched['matched'] if row.get('instance_id')]}


# Layouts seen in exports so far. They are conveniences, not the set of valid layouts:
# when none of them reads a value, the session reads the export and supplies its layout.
EXAMPLE_TIME_LAYOUTS = ('iso', '%b %d, %Y %I:%M:%S %p', '%d %b %Y, %I:%M:%S %p')
TIME_LAYOUT_HELP = ('Read the values in the export, work out their layout and time zone, and pass them in the '
                    'export input: "submission_time_format" as a Python strptime pattern (for example '
                    '"%d-%b-%Y %H:%M:%S" for 20-Nov-2026 14:40:46) and "timezone" as an IANA zone name or a UTC '
                    'offset (for example "Africa/Lusaka" or "+02:00").')


def export_stamp(value, fmt):
    """Read the wall clock and retain any offset actually present in the export.

    A supplied layout is tried first, then the example layouts seen so far.
    """
    for pattern in (fmt, *EXAMPLE_TIME_LAYOUTS):
        if not pattern:
            continue
        try:
            stamp = (iso_datetime(value.replace('Z', '+00:00')) if pattern == 'iso'
                     else datetime.strptime(value, pattern))
        except ValueError:
            continue
        return stamp, pattern
    return None, None


def as_utc(stamp, zone):
    if stamp is None:
        return None
    if stamp.tzinfo is None:
        if zone is None:
            return None
        stamp = stamp.replace(tzinfo=zone)
        if stamp.utcoffset() != stamp.replace(fold=1).utcoffset():
            return None  # Repeated or skipped civil time.
    return stamp.astimezone(timezone.utc)


def parse_exported_instant(value, fmt, zone):
    stamp, pattern = export_stamp(value, fmt)
    return as_utc(stamp, export_timezone(zone) if zone else None), pattern


def inferred_phase_offset(scoped, rows, stamps, keyed, key, version, claimed_ids):
    """Find a common minute offset from UTC save windows without using form answers."""
    possible = None
    windows = []
    anchored = False
    for aid, attempt in scoped.items():
        if attempt.get('submission') not in ('reported', 'arrived', 'confirmed'):
            continue
        if not (attempt.get('submission_started_at') and attempt.get('submission_observed_at')):
            continue
        if aid not in keyed and not save_moment_known(attempt):
            continue  # A whole interview's interval is not a save window.
        if aid in keyed and not keyed[aid] and not shown_key(attempt):
            continue  # The tester's record is not in this file, so it says nothing about the clock.
        start = iso_datetime(attempt['submission_started_at'])
        end = iso_datetime(attempt['submission_observed_at'])
        if start.utcoffset() is None or end.utcoffset() is None or start > end:
            continue
        start = start.astimezone(timezone.utc) - SAVE_CLOCK_TOLERANCE
        end = end.astimezone(timezone.utc) + SAVE_CLOCK_TOLERANCE
        indexes = keyed.get(aid, range(len(rows)))
        known_row = aid in keyed and len(indexes) == 1
        observed_key = known_row and not inferred_key(attempt)
        if known_row:
            stamp = stamps[indexes[0]][0]
            if stamp is not None and stamp.tzinfo is not None:
                continue  # Already timestamped with an explicit offset.
        offsets = set()
        for index in indexes:
            row, stamp = rows[index], stamps[index][0]
            if (stamp is None or stamp.tzinfo is not None or not row.get(key)
                    or aid not in keyed and row[key] in claimed_ids
                    or version and attempt.get('deployed_version') and row[version] != attempt['deployed_version']):
                continue
            wall = stamp.replace(tzinfo=timezone.utc)  # Compare wall-clock readings on the same scale.
            first = max(-1439, math.ceil((wall - end).total_seconds() / 60))
            last = min(1439, math.floor((wall - start).total_seconds() / 60))
            offsets.update(range(first, last + 1))
        if not offsets:
            return None
        possible = offsets if possible is None else possible & offsets
        if not possible:
            return None
        anchored |= observed_key
        windows.append((start, end))
    # Without an independently known key, require corroboration from separate saves.
    if possible and len(possible) == 1 and (anchored or max(s for s, _ in windows) > min(e for _, e in windows)):
        return timezone(timedelta(minutes=possible.pop()))
    return None


def exported_instant(value, fmt, zone):
    return parse_exported_instant(value, fmt, zone)[0]


def unread_submission_times(rows, stamps, clocks, indexes, fmt, zone_name, *, column='SubmissionDate'):
    """Say plainly which candidate export times could not be placed on an instant, and how to supply the layout."""
    unread = [i for i in sorted(indexes) if clocks[i] is None]
    if not unread:
        return None
    no_layout = [i for i in unread if stamps[i][0] is None]
    index = (no_layout or unread)[0]
    value = rows[index].get(column)
    shown = json.dumps(value if value is not None else '', ensure_ascii=False)
    where = f'{column} in export row {index + 1}'
    if value in (None, ''):
        statement = f'{where} is {"absent" if value is None else "empty"}, so that row has no time to compare with a save.'
    elif no_layout and fmt:
        statement = (f'The supplied submission_time_format {json.dumps(fmt)} did not fit {where}, which holds '
                     f'{shown}, and none of the example layouts the tool tries read it either. '
                     'Check the pattern against the value and supply a corrected one. ' + TIME_LAYOUT_HELP)
    elif no_layout:
        statement = (f'{where} holds {shown}. Its layout was not recognised: the layouts the tool tries are only '
                     'examples seen so far. ' + TIME_LAYOUT_HELP)
    elif zone_name:
        statement = (f'{where} holds {shown}, read with layout {json.dumps(stamps[index][1])}. In time zone '
                     f'{zone_name} that clock reading occurs twice or not at all, so it cannot be placed on one instant.')
    else:
        statement = (f'{where} holds {shown}, read with layout {json.dumps(stamps[index][1])}, but the time zone it is '
                     'written in is not known and could not be worked out from the recorded save times. '
                     'Supply "timezone" in the export input (an IANA zone name or a UTC offset such as "+02:00").')
    statement += ' Rows whose time cannot be placed are not matched to a save by time.'
    return {'column': column, 'rows': [i + 1 for i in unread], 'example': value,
            'supplied_layout': fmt or None, 'timezone': zone_name or None, 'statement': statement}


def reconcile_phase(exchange, payload, spec, state, marker):
    """Bind saved link visits using private, answer-independent evidence under the run lock."""
    chosen_comparison(exchange, payload)
    raw, meta, attempts = read_supplied(exchange, payload, state=state)
    preserve_supplied(exchange, raw, meta)
    _, rows = csv_document(raw, delimiter=meta['csv_delimiter'], encoding=meta['csv_encoding'])
    stamps = [export_stamp(row.get('SubmissionDate', ''), payload.get('submission_time_format')) for row in rows]
    layouts = sorted({layout for _, layout in stamps if layout})
    key = meta['key_column']
    version = meta['version_column']
    pending = state.get('pending_submissions', {})
    scoped = {aid: attempts[aid] for aid in meta['attempt_ids']}
    claims = payload.get('tester_bindings', {})
    require(isinstance(claims, dict) and set(claims) <= {a['case_id'] for a in scoped.values()},
            'tester_binding_must_name_a_scoped_case')
    for statement in claims.values():
        require(isinstance(statement, dict) and isinstance(statement.get('key'), str)
                and INSTANCE.fullmatch(statement['key']) and statement.get('evidence'),
                'tester_binding_needs_key_and_evidence')
        exchange.evidence_path(statement['evidence'])
    # A key chosen by time gives way to the tester's mark and to direct evidence. A shown or stated key does not.
    now_stated = {aid: claims[a['case_id']] for aid, a in scoped.items() if a['case_id'] in claims}
    for aid, statement in now_stated.items():
        require(shown_key(attempts[aid]) in (None, statement['key']), 'tester_binding_conflicts_with_recorded_key')
    # The tester identifies a record once. A row that has not arrived yet is looked for in every later export.
    for aid, statement in now_stated.items():
        if not shown_key(attempts[aid]):
            exchange.ledger.state_key(aid, statement['key'], statement['evidence'],
                                      hashlib.sha256(exchange.evidence_path(statement['evidence']).read_bytes()).hexdigest())
    attempts = exchange.ledger.attempts()
    stated = {aid: a['stated_record']['instance_id'] for aid, a in attempts.items()
              if a.get('stated_record') and not shown_key(a)}
    in_file = {row.get(key) for row in rows} if key else set()
    for aid, attempt in attempts.items():
        if not inferred_key(attempt):
            continue
        mine = attempt['instance_id']
        reason = ('direct_evidence' if aid in stated and (stated[aid] != mine or mine in in_file)
                  else 'claimed_by_direct_evidence' if any(k == mine for other, k in stated.items() if other != aid)
                  else 'save_moment_not_established' if doubtful_match(attempt) else None)
        if reason:
            exchange.ledger.withdraw_inferred(aid, reason)
            pending[aid] = {'initiated_at': attempt.get('submission_started_at'), 'case_id': attempt['case_id']}
    state['pending_submissions'] = pending
    private_write(marker, state)
    attempts = exchange.ledger.attempts()
    scoped = {aid: attempts[aid] for aid in meta['attempt_ids']}
    candidates, bases = {}, {}
    claimed_ids = {own_key(item) for item in attempts.values()} - {None}
    for aid, attempt in scoped.items():
        statement = claims.get(attempt['case_id'])
        iid = own_key(attempt)
        if statement is not None:
            path = exchange.evidence_path(statement['evidence'])
            bases[aid] = {'method': 'tester_statement', 'evidence': statement['evidence'],
                          'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
        elif aid in stated and iid == stated[aid]:
            bases[aid] = {'method': 'tester_statement', **{k: attempt['stated_record'][k] for k in ('evidence', 'sha256')}}
        elif iid:
            bases[aid] = {'method': 'time_inferred_key' if inferred_key(attempt) else 'recorded_key'}
        else:
            bases[aid] = {'method': 'time_window', 'start': attempt.get('submission_started_at'),
                          'end': attempt.get('submission_observed_at'),
                          'clock_tolerance_seconds': SAVE_CLOCK_TOLERANCE.total_seconds()}
        if iid:
            candidates[aid] = [i for i, r in enumerate(rows) if key and r.get(key) == iid]
    zone = export_timezone(meta['timezone']) if meta.get('timezone') else None
    inferred = None
    if meta['source'] == 'surveycto_server_console':
        inferred = inferred_phase_offset(scoped, rows, stamps, candidates, key, version, claimed_ids)
    clock_info = {'timezone': meta.get('timezone'), 'basis': payload.get('timezone_basis', 'stated') if zone else 'unknown'}
    if zone is not None:
        clock_info['offset_cross_check'] = 'not_established'
    if inferred is not None:
        clock_info['inferred_offset'] = inferred.tzname(None)
        if zone is None:
            clock_info['basis'] = 'inferred_from_recorded_saves'
        else:
            dates = [iso_datetime(a['submission_observed_at']) for a in scoped.values()
                     if a.get('submission') in ('reported', 'arrived', 'confirmed') and a.get('submission_observed_at')]
            agrees = all(t.astimezone(zone).utcoffset() == inferred.utcoffset(None) for t in dates)
            clock_info['offset_cross_check'] = 'agrees' if agrees else 'differs'
    clocks = [as_utc(stamp, zone or inferred) for stamp, _ in stamps]
    for aid, attempt in scoped.items():
        if aid in candidates:
            continue
        if attempt.get('submission') == 'reported' and bases[aid]['start'] and bases[aid]['end']:
            start = iso_datetime(bases[aid]['start']) - SAVE_CLOCK_TOLERANCE
            end = iso_datetime(bases[aid]['end']) + SAVE_CLOCK_TOLERANCE
            candidates[aid] = []
            for i, row in enumerate(rows):
                if row.get(key) in claimed_ids or row.get(key) in withdrawn_keys(attempt):
                    continue
                if version and attempt.get('deployed_version') and row[version] != attempt['deployed_version']:
                    continue
                instant = clocks[i]
                # An unreadable clock could belong to any save. It can never prove a match.
                if instant is None or start <= instant <= end:
                    candidates[aid].append(i)
        else:
            candidates[aid] = []

    keyed = {i for aid, indexes in candidates.items() if bases[aid]['method'] != 'time_window'
             for i in indexes}
    for aid, basis in bases.items():
        if basis['method'] == 'time_window':
            candidates[aid] = [i for i in candidates[aid] if i not in keyed]
    from collections import Counter
    # A tester's interval lists rows to ask about. It is no claim on a row that another case's evidence settles.
    open_moment = {aid for aid, basis in bases.items()
                   if basis['method'] == 'time_window' and not save_moment_known(scoped[aid])}
    row_uses = Counter(i for aid, indexes in candidates.items() if aid not in open_moment for i in indexes)
    key_uses = Counter(row.get(key) for row in rows)
    resolved, open_cases = [], []
    for aid, indexes in candidates.items():
        attempt = scoped[aid]
        basis = bases[aid]
        matched = aid not in open_moment and len(indexes) == 1 and row_uses[indexes[0]] == 1
        if matched:
            index = indexes[0]
            row = rows[index]
            iid = row.get(key) or ''
            matched = bool(INSTANCE.fullmatch(iid) and key_uses[iid] == 1 and
                           (not version or not attempt.get('deployed_version') or row[version] == attempt['deployed_version']))
            if basis['method'] == 'time_window':
                matched = matched and clocks[index] is not None
            matched = matched and not any(a.get('instance_id') == iid for other, a in attempts.items() if other != aid)
        if not matched:
            unread_time = basis['method'] == 'time_window' and any(clocks[i] is None for i in indexes)
            open_cases.append({'case_id': attempt['case_id'], 'attempt_id': aid,
                               'candidate_export_rows': [i + 1 for i in indexes],
                               'reason': 'stated_key_not_in_export' if basis['method'] == 'tester_statement' and not indexes
                               else 'save_moment_not_established' if aid in open_moment else 'submission_time_not_read' if unread_time else 'no_unique_attributable_key'})
            continue
        if attempt.get('submission') != 'confirmed':
            exchange.ledger.submission_event(aid, 'confirmed', instance_id=iid, outcome='completed',
                                             submission_stage='matched_export',
                                             evidence=[*attempt.get('evidence', []), meta['file']],
                                             deployed_version=attempt.get('deployed_version') or (row[version] if version else None),
                                             phase_export={'sha256': meta['sha256'], 'row': index + 1, **basis})
        pending.pop(aid, None)
        resolved.append({'case_id': attempt['case_id'], 'attempt_id': aid, 'export_row': index + 1})
    taken = {item['export_row'] for item in resolved}
    for item in open_cases:
        item['candidate_export_rows'] = [n for n in item['candidate_export_rows'] if n not in taken]
    state['phase_export_reviewed'] = sorted(set(state.get('phase_export_reviewed', [])) | set(scoped))
    private_write(marker, state)
    attempts = exchange.ledger.attempts()
    meta['requested_record_ids'] = sorted({attempts[aid]['instance_id'] for aid in scoped
                                          if attempts[aid].get('instance_id')})
    meta['case_history_sha256'] = hashlib.sha256(exchange.ledger.path.read_bytes()).hexdigest()
    # Use established keys only. Comparison of answers can never supply identity here.
    result = supplied_export(exchange, payload, {**spec, 'row_selectors': {}}, retained=(raw, meta, attempts))
    output = {**result, 'confirmed': resolved, 'unresolved': open_cases, 'retained_export': meta['file'],
              'submission_time_formats': layouts, 'submission_clock': clock_info}
    timed = {i for aid, basis in bases.items() if basis['method'] == 'time_window' for i in candidates[aid]}
    zone_name = meta.get('timezone') or clock_info.get('inferred_offset')
    unread = unread_submission_times(rows, stamps, clocks, timed, payload.get('submission_time_format'), zone_name)
    if unread:
        output['submission_time_unread'] = unread
    return output


def read_supplied(exchange, payload, *, state=None):
    source = (exchange.run / payload['file']).resolve(strict=True)
    require(source.is_file() and source.stat().st_size <= MAX_CSV, 'invalid_supplied_csv')
    with source.open('rb') as stream:
        raw = stream.read(MAX_CSV + 1)
    history = exchange.ledger.path.read_bytes()
    attempts = exchange.ledger.attempts()
    if state is None:
        closure = exchange.private / 'setup-closure.json'
        if closure.is_file():
            saved = read(closure).get('journal', {})
            if saved.get('target') == exchange.target and saved.get('route') == exchange.receipt['route']:
                state = saved
    meta = exchange.export_metadata(payload, attempts, state, supplied_source=source, raw=raw)
    require(exchange.ledger.path.read_bytes() == history, 'case_history_changed_during_comparison')
    meta['case_history_sha256'] = hashlib.sha256(history).hexdigest()

    return raw, meta, attempts


def preserve_supplied(exchange, raw, meta):
    require(not exchange.private.is_symlink(), 'private_evidence_path_required')
    exchange.private.mkdir(mode=0o700, exist_ok=True)
    os.chmod(exchange.private, 0o700)
    with tempfile.NamedTemporaryFile(dir=exchange.private, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            publish(temporary, exchange.run / meta['file'])
        finally:
            temporary.unlink(missing_ok=True)

def chosen_comparison(exchange, payload):
    """The kept comparison the owner named as current, or None."""
    value = payload.get('current_comparison')
    if value is None:
        return None
    require(isinstance(value, str), 'current_comparison_must_name_a_kept_comparison')
    try:
        path = exchange.evidence_path(value)
    except (SetupStop, OSError):
        path = None
    from report_counts import comparison_files
    kept = comparison_files(exchange.run, exchange.ledger.attempts()) if path else []
    require(bool(path) and path.read_bytes() in [p.read_bytes() for p in kept],
            'current_comparison_must_name_a_kept_comparison')
    return path


def supplied_export(exchange, payload, spec, *, retained=None):
    """Use an already-generated CSV. This command also works after journal closure."""
    from handover import refresh_owner_report, report_hashes, record_report_revision
    from render_report import build

    choice = chosen_comparison(exchange, payload)
    if retained is None:
        raw, meta, attempts = read_supplied(exchange, payload)
        preserve_supplied(exchange, raw, meta)
    else:
        raw, meta, attempts = retained
    result = compare_console(exchange, spec, meta=meta, raw=raw, attempts=attempts.values())
    comparison_hash = hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()
    comparison = exchange.private / f'supplied-comparison-{comparison_hash}.json'
    private_write(comparison, result)
    output = {'sha256': meta['sha256'], 'comparison_sha256': comparison_hash, 'private_comparison': comparison.relative_to(exchange.run).as_posix(),
              **({'checks_not_read': result['checks_not_read']} if result.get('checks_not_read') else {})}
    pending = exchange.private / 'revision-pending.json'
    prior_report = payload.get('owner_report') or next((str(p.relative_to(exchange.run)) for p in exchange.run.glob('report*.md')), None)
    if not payload.get('revised_report'):
        private_write(pending, {'comparison': comparison.relative_to(exchange.run).as_posix(),
                               'comparison_sha256': comparison_hash, 'recorded_at': now(),
                               'prior_report': prior_report, 'export_sha256': meta['sha256'],
                               'next': 'revise_owner_report' if prior_report else 'write_first_owner_report'})
        return {**output, 'next': 'revise_owner_report' if prior_report else 'write_first_owner_report'}

    base = exchange.evidence_path(payload['owner_report'])
    revised = exchange.evidence_path(payload['revised_report'])
    require(base != revised and base.parent == revised.parent and all(path.suffix == '.md' and not path.is_relative_to(exchange.private)
                                   for path in (base, revised)), 'sharing_safe_owner_markdown_required')
    body = revised.read_text(encoding='utf-8')
    require(body.startswith('# ') and re.search(r'^## Summary(?: \{#summary\})? *$', body, re.MULTILINE),
            'revised_owner_summary_required')
    from urllib.parse import quote
    original = base.with_suffix('.html') if base.with_suffix('.html').is_file() else base
    from report_counts import basis_label, review_saved_answers, withdrawn_comparisons
    past = {(a['case_id'], a['field'], a['basis'], a['assessment']): None for a in withdrawn_comparisons(exchange.run, exchange.ledger.attempts())}
    history_link = f"[Original owner report]({quote(original.name)}) before the supplied export was reviewed."
    labels = {'matched': 'Matches expectation', 'differed': 'Differs from expectation', 'unverified': 'Unverified'}
    history_link += ''.join(f"\n\n- **{escape(case)}** · <code>{escape(field)}</code> · {escape(basis_label(basis))} · {labels[state]}, "
                            'on a record whose match was later withdrawn. Not a current result.' for case, field, basis, state in past)
    history_heading = re.search(r'^## .*\{#history\} *$', body, re.MULTILINE)
    if history_heading:
        i = history_heading.end()
        body = body[:i] + '\n\n' + history_link + '\n' + body[i:]
    else:
        body = body.rstrip() + '\n\n## History {#history}\n\n' + history_link
    prior = read(pending) if pending.exists() else {}
    prior_digest = prior.get('export_sha256')
    if not prior_digest and re.fullmatch('[a-f0-9]{64}', prior.get('comparison_sha256', '')):
        old = exchange.private / ('supplied-comparison-' + prior['comparison_sha256'] + '.json')
        if old.is_file():
            prior_digest = read(old).get('export', {}).get('sha256')
    same_export = prior_digest == meta['sha256'] or prior.get('comparison_sha256') == comparison_hash
    checks = result['saved_value_comparison']
    outstanding, uncounted = [], []
    ambiguous = False
    if past or choice:
        selection, _, reviewed, outstanding, uncounted, _, _ = review_saved_answers(
            exchange.run, attempts, {}, [choice] if choice else (), ignore_pending=same_export, strict=False)
        ambiguous = selection['status'] == 'ambiguous'
        assessment = {'matched': 'match', 'differed': 'difference', 'unverified': 'unverified'}
        checks = [{**item, 'attempt_id': aid, 'assessment': assessment[state],
                   'export_sha256': source.get('export_sha256')}
                  for aid, item, state, source in reviewed if aid in attempts]
        # A row-level diagnostic can be the only result in the current file.
        if not choice:
            listed = {item['attempt_id'] for item in checks}
            checks.extend(item for item in result['saved_value_comparison'] if not item.get('field') and item['attempt_id'] not in listed)
        if ambiguous:
            output.update(next='choose_current_comparison',
                          current_comparison_candidates=[item['file'] for item in selection['sources']])
    text = body.rstrip() + '\n\n' + saved_summary(result, attempts, checks=checks, still_open=outstanding, uncounted=uncounted, ambiguous=ambiguous)
    revision = hashlib.sha256(text.encode()).hexdigest()[:12]
    report = base.with_name(f'{base.stem}-saved-answers-{revision}.html')
    with tempfile.NamedTemporaryFile(dir=exchange.private, mode='w', encoding='utf-8', delete=False) as stream:
        markdown = Path(stream.name)
        try:
            stream.write(text)
            stream.close()
            build(markdown, report)
            markdown.replace(report.with_suffix('.md'))
        finally:
            markdown.unlink(missing_ok=True)
    receipt = dict(prior) if same_export else {'recorded_at': meta['recorded_at']}
    receipt.update(comparison_sha256=comparison_hash, report=report.relative_to(exchange.run).as_posix(),
                   completed_at=datetime.now(timezone.utc).isoformat(), report_sha256=report_hashes(report),
                   prior_report_sha256=report_hashes(base), prior_report=base.relative_to(exchange.run).as_posix(),
                   comparison=comparison.relative_to(exchange.run).as_posix())
    record_report_revision(exchange.run, receipt)
    if same_export:
        pending.unlink()
    updated_entry_pages = refresh_owner_report(exchange.run, base.with_suffix('.html'), report)
    return {**output, 'report': report.relative_to(exchange.run).as_posix(), 'updated_entry_pages': updated_entry_pages,
            'markdown': report.with_suffix('.md').relative_to(exchange.run).as_posix()}


def saved_summary(result, attempts, *, checks=None, still_open=(), uncounted=(), ambiguous=False):
    """Build a sharing-safe update from statuses and labels only."""
    meta = result['export']
    if checks is None:
        checks = result['saved_value_comparison']
    counts = {status: sum(check['assessment'] == status for check in checks)
              for status in ('match', 'difference', 'unverified')}
    counts['unverified'] += len(still_open)
    source = 'SurveyCTO Desktop' if meta['source'] == 'surveycto_desktop' else 'the SurveyCTO server console'
    lines = [
        '## Saved answers from the supplied export {#saved-answers}',
        '',
        'This update supersedes any earlier saved-answer status in this report.',
        '',
        f"Form <code>{escape(meta['target']['form_id'])}</code>, deployed version "
        f"<code>{escape(str(meta['version'] or 'unspecified'))}</code>. The CSV from {source} contained "
        f"{meta['row_count']} records. Its SHA-256 is <code>{meta['sha256']}</code>.",
        '',
        ('Current comparisons disagree. Choose the current comparison before reporting saved-answer totals.'
         if ambiguous else f"{counts['match']} answer checks matched. {counts['difference']} differed. "
                           f"{counts['unverified']} checks or case bindings remain unverified."),
        '',
    ]
    written = sum(bool(check.get('written_differently')) for check in checks)
    if written:
        lines[-1:-1] = [f"{written} of the unverified checks hold a saved value written differently from the "
                        "prepared value. The tool did not judge whether they are the same answer."]
    version_sources = {'user_confirmed':'stated by the tester', 'observed':'observed during setup', 'inferred':'inferred during planning'}
    basis = version_sources.get(meta.get('version_basis'))
    if basis and meta.get('version'):
        lines.append('The deployment version was ' + basis + '.')
    if meta.get('version_column_verified') is False:
        lines.append('The export contained no identified version column. Its rows could not verify the deployment version.')
    if meta.get('encoding_fallback'):
        lines.append('The CSV could not be decoded as UTF-8. The comparison used cp1252. Confirm the encoding in the export settings.')
    from report_counts import different_version
    observed_versions = {str(binding['export']) for binding in result.get('versions_by_matched_attempt', {}).values()
                         if not different_version(binding) and re.fullmatch(r'[0-9]+', str(binding.get('export')))}
    if observed_versions:
        lines.append('Versions recorded for matched cases: '+', '.join(sorted(observed_versions))+'.')
    for aid, versions in result.get('versions_by_matched_attempt', {}).items():
        if different_version(versions):
            lines.append(f"{escape(attempts[aid]['case_id'])}: key found in another form version. "
                         'That row does not count as a matched record for the tested version.')
    if result.get('other_version_export_rows'):
        lines.append(f"{len(result['other_version_export_rows'])} export rows belong to another version and were not compared.")
    extra = result['matching'].get('unassigned_export_rows', [])
    if extra:
        lines.append(f'{len(extra)} export rows were outside the attributable sample and were excluded from answer checks.')
    labels = {
        'other_version': 'Other version, not compared',
        'encrypted': 'Saved value unverifiable on encrypted form',
        'not_in_this_file': 'Repeat values require a separate repeat file or wide export',
        'column_absent': 'Column absent',
        'stored_empty': 'Present and empty',
        'stored_value': 'Value present',
        'unknown_mapping': 'Multiple-choice mapping unverified',
        'representation_disagreement': 'Multiple-choice representations disagree',
        'record_absent': 'No attributable export row',
        'record_ambiguous': 'Export row could not be assigned uniquely',
        'not_checked': 'Not checked',
    }
    outcomes = {'match': 'Matches expectation', 'difference': 'Differs from expectation',
                'unverified': 'Unverified'}
    multiple_exports = any(item.get('export_sha256') not in (None, meta['sha256']) for item in checks)
    for item in checks:
        case = escape(attempts[item['attempt_id']]['case_id'])
        # Labels, never data or the choice-column mapping, enter the owner report.
        field = escape(item.get('field', 'Case record')).replace('\n', ' ').replace('\r', ' ')
        label = labels.get(item.get('state'), 'Field comparison')
        gap = {
            'returned_key_absent': 'The returned key is absent from this export.',
            'missing_observed_run_scope': 'Evidence that the export covers this run is missing.',
            'missing_independent_row_evidence': 'No independent evidence identifies this case’s row.',
            'row_selector_uses_compared_answer': 'The proposed identifier uses the answer being checked.',
            'distinguishing_column_absent': 'The column needed to identify this case is absent.',
            'no_row_matches_distinguishing_evidence': 'No row matches the cited distinguishing evidence.',
            'multiple_possible_row_assignments': 'Several case-to-row assignments remain possible.',
        }.get(item.get('gap'), '')
        outcome = outcomes[item['assessment']]
        if item.get('written_differently'):
            outcome = 'Written differently from the prepared value; not judged by the tool'
        if item.get('basis'):  # the basis recorded with the check, from the first comparison on
            from report_counts import basis_label
            named = basis_label(item['basis'])
            named = escape(named[:1].upper() + named[1:])
            # A value that is present says no more than the outcome does.
            label = named if item.get('state') == 'stored_value' else f"{named} · {label}"
        line = f"- **{case}** · <code>{field}</code> · {label} · {outcome}. {gap}".rstrip()
        digest = item.get('export_sha256')
        if multiple_exports and digest and re.fullmatch(r'[0-9a-f]{64}', digest):
            line += f" Export SHA-256 <code>{digest}</code>."
        lines.append(line)
    for item in still_open:
        from report_counts import basis_label
        lines.append(f"- **{escape(item['case_id'])}** · <code>{escape(item['field'])}</code> · {escape(basis_label(item['basis']).capitalize())} · "
                     + ('Checked in a comparison that was not chosen' if item.get('outside_choice') else 'Not rechecked on the right record')
                     + ' · Unverified.')
    for item in uncounted:
        from report_counts import basis_label
        lines.append(f"- **{escape(item['case_id'])}** · <code>{escape(item['field'])}</code> · {escape(basis_label(item['basis']).capitalize())} · "
                     'Checked in a comparison that was not chosen · Not counted.')
    if not checks and not still_open and not ambiguous:
        lines.append('No saved fields were specified for comparison.')
    lines += ['', '<!-- supplied-comparison:' + hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest() + ' -->']
    return '\n'.join(lines) + '\n'


# What each export label in an approved scope allows (references/setup-handoff.md).
EXPORT_LABEL_ALLOWS = {'none': 'no export command',
                       'console_test_only': 'browser_exchange.py record-export, phase-export and supplied-export',
                       'user_test_only': 'browser_exchange.py phase-export and supplied-export'}


def export_label_refusal(operation, label):
    needed = ['console_test_only'] if operation == 'record-export' else ['console_test_only', 'user_test_only']
    allows = EXPORT_LABEL_ALLOWS.get(label, 'no command in this package')
    return ({'export_label': label, 'labels_this_command_needs': needed},
            'The approved scope has the export label "%s", which allows %s. %s needs %s. Use the command this '
            'label allows, or, if the label is wrong, record the corrected label with the tester as a revision '
            'of the plan (setup_handoff.py revise REQUEST --run RUN) and run %s again.'
            % (label, allows, operation, ' or '.join('"%s"' % item for item in needed), operation))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=('begin', 'observe', 'record-export', 'compare', 'supplied-export', 'phase-export'))
    parser.add_argument('plan')
    parser.add_argument('current')
    parser.add_argument('run')
    parser.add_argument('origin')
    parser.add_argument('--fixture-state')
    parser.add_argument('--spec')
    args = parser.parse_args()
    try:
        exchange = Exchange(args.plan, args.current, args.run, args.fixture_state, args.origin)
        if args.operation in ('compare', 'supplied-export', 'phase-export'):
            require(bool(args.spec), 'comparison_spec_required')
        payload = {} if args.operation == 'compare' else json.load(sys.stdin.buffer)
        if args.operation == 'compare':
            spec = read(args.spec)
            meta = read(exchange.private / 'console-export.json')
            # A mixed download still proves uniquely keyed cases. Persist these bindings while
            # the run is open. A closed run can always read its retained comparison evidence.
            closure = exchange.private / 'setup-closure.json'
            active = not closure.exists() or (
                (exchange.receipt['environment'] != 'invented' or exchange.fixture is not None)
                and no_client_marker(state_root(exchange.receipt, exchange.fixture), exchange.target['form_id']).is_file())
            if active and (meta.get('acquisition') == 'browser_download' or meta.get('synthetic_only')):
                result = exchange.run_locked('compare', spec)
            else:
                result = compare_console(exchange, spec)
        elif args.operation == 'phase-export':
            result = exchange.run_locked('phase-export', {'export': payload, 'spec': read(args.spec)})
        elif args.operation == 'supplied-export':
            result = supplied_export(exchange, payload, read(args.spec))
        else:
            result = exchange.run_locked(args.operation, payload)
        print(json.dumps({'ok': True, **result}))
        return 0
    except (AttemptError, SetupStop, SetupBusy) as exc:
        message = str(exc)
        action = {
            'comparison_spec_required':'Pass --spec with the local comparison file.',
            'before_count_required':('Nothing was recorded; press Save only after begin succeeds. Open the '
                                     "form's submissions view and run begin again with before_count (the number of "
                                     'complete submissions shown) and count_evidence (a run-relative file recording '
                                     'that count and the form). If this account shows no submissions view, run begin '
                                     'with "no_submissions_view": true instead.'),
            'tester_save_begins_at_save':'Reserve now and give the entry sheet. Run begin with at_save true when the tester is on the last page and only Save is left. If they have already saved, use observe without begin.',
            'invalid_export_header':'Export a CSV with distinct, nonblank column names.',
            'current_comparison_must_name_a_kept_comparison':'Set current_comparison to one of the current_comparison_candidates paths, unchanged.',
            'run_relative_evidence_required':'Supply an existing evidence file relative to this run.',
        }.get(message, 'Review the named condition against the plan and retained evidence before retrying this recording step.')
        details = {}
        if message == 'test_export_not_authorized' and EDITION_INFO.get('direct_server', True):
            details, action = export_label_refusal(args.operation, exchange.scope.get('export'))
        print(json.dumps({'ok':False, 'error':message, **details, 'next':action}))
    except FileNotFoundError as exc:
        print(json.dumps({'ok':False,'error':'exchange_file_missing','file':Path(exc.filename).name,
                          'next':'Supply the existing plan, specification, or private evidence file at the indicated path.'}))
    except ZoneInfoNotFoundError:
        print(json.dumps({'ok':False,'error':'unknown_timezone','next':'Supply the observed export timezone or a UTC offset supported on this computer.'}))
    except KeyError as exc:
        print(json.dumps({'ok':False,'error':'missing_exchange_key','key':str(exc.args[0]),
                          'next':'Supply the named property in the operation input or its referenced specification.'}))
    except (TypeError, ValueError, OSError, csv.Error, LookupError) as exc:
        print(json.dumps({'ok':False,'error':type(exc).__name__,'detail':str(exc),
                          'next':'Correct the indicated value or input file and retry the local comparison.'}))
    return 2


if __name__ == '__main__':
    sys.exit(main())
