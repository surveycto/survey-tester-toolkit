"""Route-explicit counts and link checks for the owner report.

Input is the run's own records: cases, the attempt ledger, observations and findings.
Output is a validation result and a Markdown block. Nothing is inferred: a missing
route, link or saved-value check is reported as missing, and a count the records
cannot settle is shown as "not counted" with the reason.

  "<runtime python>" "<skill>/scripts/report_counts.py" RUN.json [--markdown OUT.md]
  "<runtime python>" "<skill>/scripts/report_counts.py" build --run RUN --out NEW.json

RUN.json is a summary of counts the session writes from its own notes; it needs nothing
from the step recorder. Give what the table should show; everything else may be left out.
  {"cases": [{"id": "P1"}, ...], "attempts": [...]}
- cases: every planned case (the "Planned" row). A short variant names its main case:
  {"id": "P1V", "variant_of": "P1"}; the row then gives main cases and short variants.
- attempt, one per time a case was tried: "case_id" and "route" ("browser"); then, as far
  as the notes say: "mode" ("rehearsal" or "submission"), "reached_form" (true or false;
  left out, it shows as not counted), "ended" (where the interview ended, in a few words,
  e.g. "end screen" or "refused at age"), "submission" (none, confirmed, reported, arrived,
  uncertain or refused), "instance_id" (the record key of a confirmed save), "discard"
  ("start_over_used" or "not_requested"), "summary" (path of the case summary note),
  "attempt_id" (defaults to the case id and a number).
- observations, findings: optional, as below.
- outside_comparisons (optional): [{"description": "..."}] for a saved-value comparison made
  outside the package; it is shown as done outside the package and not counted.
The build form reads attempts.jsonl (written by the journal commands), the case inputs,
any step records and saved-value comparisons. With no attempt in attempts.jsonl it says
that it has nothing to count instead of showing zeros. The planned cases are the case IDs in
the case inputs together with the cases in the approved setup scope, including cases added
by a later revise. --cases CASES.json replaces that list: give every planned case, later
variants included, as [{"id": "P1"}, {"id": "P1V"}]. A saved-value comparison made outside
the package (for example by a session's own script) is not read; name it with
--outside-comparison "..." so the counts say "done outside the package, not counted"
instead of 0. --out must be a new file name.

Full shape of RUN.json: {"cases": [...], "attempts": [...], "observations": [...], "findings": [...]}
- case: {"id", "profile_id"?, "variant_of"?}
- attempt: {"attempt_id", "case_id", "route", "mode", "outcome", "reached_form", "submission",
  "instance_id"?, "ended"?, "summary"?, "stage"?}
- observation: {"id", "attempt_id", "route", "field", "stage", "value"?, "assessment"?, "instance_id"?}
  stage: prepared | delivered | observed | assessed | record_retrieved | saved_value_verified
  record_retrieved and saved_value_verified need "instance_id": the record key of the attempt's
  confirmed save (the attempt has "submission": "confirmed" and the same "instance_id").
- finding: {"id", "observation_ids": [...], "status"}; a static finding may instead cite
  "source_reference": {"file": "form.xlsx", "location": "survey!D24"}.
- sessions (optional): sessions.reconcile(...) output
- retrieval (optional): retrieval.match(...) output for submitted records

A saved-value check, with the record key on the attempt and on both stages:
  {"cases": [{"id": "P1"}], "attempts": [{"attempt_id": "P1-1", "case_id": "P1", "route": "browser",
   "submission": "confirmed", "instance_id": "uuid:example-p1"}], "observations": [
   {"id": "O1", "attempt_id": "P1-1", "route": "browser", "field": null, "stage": "record_retrieved",
    "instance_id": "uuid:example-p1"},
   {"id": "O2", "attempt_id": "P1-1", "route": "browser", "field": "age", "stage": "saved_value_verified",
    "instance_id": "uuid:example-p1", "assessment": "match"}]}
"""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path

import sys
sys.dont_write_bytecode = True  # keep the installed package byte-identical
sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling modules, also under python -I
from attempts import doubtful_match, own_key, role, withdrawn_keys
from routes import ROUTES

OUTSIDE = 'done outside the package, not counted'
STAGES = ('prepared', 'delivered', 'observed', 'assessed', 'record_retrieved', 'saved_value_verified')


def reached(attempt):
    """True, False, or None when nothing recorded settles whether the form was reached."""
    if attempt.get('reached_form') is not None:
        return bool(attempt['reached_form'])
    if attempt.get('submission', 'none') not in (None, 'none'):
        return True  # Save is pressed inside the form, so any recorded save state means it was reached.
    if attempt.get('outcome') == 'failed_before_form':
        return False
    return None


def analyse(run):
    errors = []
    cases = {c['id']: c for c in run.get('cases', [])}
    attempts = {}
    for n, a in enumerate(run.get('attempts', []), 1):
        a = a if 'attempt_id' in a else {**a, 'attempt_id': '%s-%d' % (a.get('case_id'), n)}
        attempts[a['attempt_id']] = a
    if run.get('nothing_to_count'):
        errors.append({'error': 'nothing_to_count', **run['nothing_to_count']})
    for a in attempts.values():
        if a.get('route') not in ROUTES:
            errors.append({'error': 'attempt_route_missing', 'attempt_id': a['attempt_id']})
        if a.get('case_id') not in cases:
            errors.append({'error': 'attempt_case_unknown', 'attempt_id': a['attempt_id'], 'case_id': a.get('case_id'),
                           'next': 'This case is not among the planned cases. If it was approved, pass --cases with a '
                                   'JSON list of every planned case, later variants included, for example '
                                   '[{"id": "P1"}, {"id": "P1V"}].'})
    observations = {o['id']: o for o in run.get('observations', [])}
    for o in observations.values():
        a = attempts.get(o.get('attempt_id'))
        if o.get('stage') not in STAGES:
            errors.append({'error': 'observation_stage_unknown', 'observation_id': o['id']})
        if a is None:
            errors.append({'error': 'observation_attempt_unknown', 'observation_id': o['id']})
        elif o.get('route') != a.get('route'):
            errors.append({'error': 'observation_route_differs_from_attempt', 'observation_id': o['id']})
        if o.get('stage') in ('record_retrieved', 'saved_value_verified') and (
                a is None or a.get('submission') != 'confirmed' and not (a.get('record_match') and o.get('export_row_binding'))):
            errors.append({'error': 'saved_value_without_confirmed_submission', 'observation_id': o['id']})
        elif o.get('stage') in ('record_retrieved', 'saved_value_verified') and not o.get('instance_id'):
            errors.append({'error': 'saved_value_without_instance_id', 'observation_id': o['id']})
        elif o.get('stage') in ('record_retrieved', 'saved_value_verified') and o.get('instance_id') != (a.get('instance_id') or a.get('record_match', {}).get('instance_id')):
            errors.append({'error': 'saved_value_record_not_matched_to_attempt', 'observation_id': o['id']})
    for f in run.get('findings', []):
        linked = f.get('observation_ids') or []
        # A workbook or study-document finding can be made before any interview exists.
        source = f.get('source_reference') or {}
        located_source = (isinstance(source, dict) and
                          all(isinstance(source.get(key), str) and source[key].strip()
                              for key in ('file', 'location')))
        if not linked and not located_source:
            errors.append({'error': 'finding_without_observation', 'finding_id': f['id']})
        for oid in linked:
            if oid not in observations:
                errors.append({'error': 'finding_observation_missing', 'finding_id': f['id'], 'observation_id': oid})
    routes_by_case = defaultdict(set)
    executions = defaultdict(int)
    by_route = defaultdict(int)
    reach_unknown = defaultdict(int)
    for a in attempts.values():
        if a.get('route') in ROUTES:
            by_route[a['route']] += 1
            if reached(a):
                routes_by_case[a['case_id']].add(a['route'])
                executions[a['route']] += 1
            elif reached(a) is None:
                reach_unknown[a['route']] += 1
    submissions = defaultdict(int)
    for a in attempts.values():
        submissions[a.get('submission', 'none')] += 1
    stages = defaultdict(int)
    for o in observations.values():
        stages[o.get('stage')] += 1
    executed = set(routes_by_case)
    counts = {
        'cases_planned': len(cases),
        'cases_executed_unique': len(executed),
        'cases_browser_only': sum(1 for c in executed if routes_by_case[c] == {'browser'}),
        'cases_unattempted': len([c for c in cases if c not in {a['case_id'] for a in attempts.values()}]),
        'cases_not_attempted': sorted(c for c in cases if c not in {a['case_id'] for a in attempts.values()}),
        # v0.4.3: attempted, but no attempt reached the form (for example a local stop before dispatch).
        'cases_attempted_not_reaching_form': sorted(
            c for c in cases if c in {a['case_id'] for a in attempts.values()} and c not in executed
            and all(reached(a) is False for a in attempts.values() if a['case_id'] == c)),
        'attempts': {ROUTES[r]: by_route.get(r, 0) for r in ROUTES},
        'route_executions_reaching_form': {ROUTES[r]: executions.get(r, 0) for r in ROUTES},
        'submissions': {'confirmed': submissions.get('confirmed', 0),
                        'reported': submissions.get('reported', 0), 'arrived': submissions.get('arrived', 0),
                        'requested_unconfirmed': submissions.get('requested_unconfirmed', 0),
                        'uncertain': submissions.get('uncertain', 0),
                        'refused': submissions.get('refused', 0)},
        'attempts_by_mode': {mode: sum(a.get('mode') == mode for a in attempts.values())
                             for mode in ('probe', 'rehearsal', 'submission')},
        'claims_by_stage': {s: stages.get(s, 0) for s in STAGES},
    }
    variants = sorted(c for c, case in cases.items() if case.get('variant_of'))
    if variants:
        counts['cases_short_variants'] = variants
    session_result = run.get('sessions')
    windows = run.get('windows_detail')
    if windows is None and 'window_logs' in run:
        from window_evidence import windows_summary
        windows = windows_summary(run['window_logs'], authorized=run.get('windows_authorized'))
    if session_result is None and attempts:
        from sessions import reconcile
        window_count = run.get('windows')
        if windows:
            detail = windows['counts']
            window_count = None if detail['access_enable_unknown'] else detail['access_enabled']
        session_result = reconcile(list(attempts.values()), windows=window_count)
    counts['sessions'] = (session_result or {}).get('counts')
    counts['session_statement'] = (session_result or {}).get('statement')
    counts['retrieval'] = (run.get('retrieval') or {}).get('counts')
    counts['windows_detail'] = windows
    counts['package'] = package_line()
    counts['reruns'] = [{'attempt_id': a['attempt_id'], 'supersedes': a['supersedes']} for a in attempts.values() if a.get('supersedes')]
    counts['field_comparisons'] = run.get('field_comparisons')
    if run.get('field_comparisons_by_source'):
        counts['field_comparisons_by_source'] = run['field_comparisons_by_source']
    if run.get('comparisons_not_counted'):
        counts['comparisons_not_counted'] = run['comparisons_not_counted']
    if run.get('outside_comparisons'):
        counts['outside_comparisons'] = run['outside_comparisons']
    counts['generated_sample'] = run.get('generated_sample')
    counts['distinct_saved_fields_compared'] = len({(o.get('attempt_id'),o.get('field')) for o in observations.values() if o.get('stage')=='saved_value_verified'})
    warnings = list(run.get('build_warnings', []))
    if (run.get('comparison_selection') or {}).get('status') == 'ambiguous':
        errors.append({'error':'comparison_selection_ambiguous_choose_one_current_revision'})
    counts['count_sources'] = run.get('count_sources')
    counts['stage_times'] = run.get('stage_times', [])
    # Present only when they apply, so earlier count files keep their shape.
    unsettled = sorted(c for c in cases if c not in executed and any(
        reached(a) is None for a in attempts.values() if a['case_id'] == c))
    if unsettled or any(reach_unknown.values()):
        # Attempted, but no record says whether any attempt reached the form.
        counts['cases_attempted_reach_not_counted'] = unsettled
        counts['attempts_reach_not_counted'] = {ROUTES[r]: reach_unknown.get(r, 0) for r in ROUTES}
    for key in ('not_counted', 'nothing_to_count', 'withdrawn_comparisons'):
        if run.get(key):
            counts[key] = run[key]
    summaries = [
        {'attempt_id': a['attempt_id'], 'case_id': a.get('case_id'), 'mode': a.get('mode'), 'reached_form': reached(a),
         'ended': a.get('ended') or a.get('stage'), 'submission': a.get('submission', 'none'), 'summary': a.get('summary'),
         **({'entered_by': a['entered_by']} if a.get('entered_by') else {})}
        for a in attempts.values() if a.get('summary') or a.get('ended') or a.get('entered_by')]
    if summaries:
        counts['case_summaries'] = summaries
    for key, name in (('tester_entered', 'tester'), ('tester_entered_in_part', 'assistant_and_tester')):
        marked = [a['case_id'] for a in attempts.values() if role(a.get('entered_by')) == name]
        if marked:
            counts[key] = marked
    later = [a['case_id'] for a in attempts.values() if a.get('confirmed_by_export')]
    if later:
        counts['confirmed_by_later_export'] = later
    doubtful = [a['case_id'] for a in attempts.values() if doubtful_match(a)]
    if doubtful:
        warnings.append({'warning': 'save_moment_not_established: ' + ', '.join(doubtful), 'note': 'The tester entered these cases and their saved record was chosen by time without the Save moment. Do not rely on that record until it is attributed another way.'})
    withdrawn = [a['case_id'] for a in attempts.values() if withdrawn_keys(a) and a.get('submission') != 'confirmed']
    if withdrawn:
        warnings.append({'warning': 'saved_record_match_withdrawn: ' + ', '.join(withdrawn), 'note': 'An earlier record for these cases was chosen by time and later withdrawn. Their saved record is not established.'})
    if (stages['observed'] or stages['assessed'] or stages['saved_value_verified']) and (not stages['prepared'] or not stages['delivered']):
        warnings.append({'warning': 'earlier_stage_evidence_missing', 'note': 'Stage counts are separate recorded units; do not infer screen evidence from saved comparisons.'})
    return {'valid': not errors, 'errors': errors, 'counts': counts, 'warnings': warnings}



def ledger_prefix_hashes(path):
    """SHA-256 of the append-only ledger as it stood after each complete line."""
    raw = Path(path).read_bytes() if Path(path).is_file() else b''
    ends = [i + 1 for i, byte in enumerate(raw) if byte == 10]
    return {hashlib.sha256(raw[:end]).hexdigest() for end in ends} | {hashlib.sha256(raw).hexdigest()}


def comparison_checks(path):
    data = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    return data, data if isinstance(data, list) else data.get('saved_value_comparison', data.get('comparisons', data.get('results', [])))


def replaced_record(attempt, checked_key):
    """Whether a result rests on a record the case is no longer bound to. A result without its key cannot be told apart."""
    current = own_key(attempt)
    withdrawn = withdrawn_keys(attempt) - {current}
    if checked_key is None:
        return bool(withdrawn)
    return checked_key in withdrawn or current is not None and checked_key != current


def replaced_checks(data, checks, attempts):
    """{item number: (attempt id, checked key)} for field results whose record match was withdrawn or replaced."""
    bound = {b['attempt_id']: b['instance_id'] for b in (data.get('row_bindings') or [] if isinstance(data, dict) else [])}
    by_case = {}
    for a in attempts.values():
        if a.get('submission', 'none') != 'none':
            by_case.setdefault(a['case_id'], []).append(a['attempt_id'])
    found = {}
    for number, check in enumerate(checks, 1):
        aid = check.get('attempt_id')
        if aid is None and len(by_case.get(check.get('case_id'), ())) == 1:
            aid = by_case[check['case_id']][0]
        key = check.get('instance_id') or bound.get(aid)
        if check.get('field') and aid in attempts and replaced_record(attempts[aid], key):
            found[number] = (aid, key)
    return found


def check_outcome(check):
    status = check.get('assessment', check.get('status'))
    return 'matched' if status in ('match', 'saved_matches') else 'differed' if status in ('difference', 'saved_differs') else 'unverified'


def basis_label(basis):
    return {'study_expectation': 'study expectation', 'coded_prediction': 'coded prediction'}.get(basis, basis or '')


def comparison_files(run, attempts, *, strict=False, without_checks=False):
    """Comparisons with attributable field checks; a placeholder without field checks cannot compete with them."""
    candidates = [p for pattern in ('**/saved-value-comparison.json','**/comparison.json','browser-private/supplied-comparison-*.json')
                  for p in run.glob(pattern) if 'return' not in p.relative_to(run).parts]
    substantive = []
    for candidate in dict.fromkeys(candidates):
        try:
            data, checks = comparison_checks(candidate)
        except (OSError, ValueError, AttributeError):
            if strict:
                raise
            continue  # Not the comparison in use; an unreadable file elsewhere must not stop this report.
        if not strict and not (isinstance(checks, list) and all(isinstance(c, dict) for c in checks)):
            continue
        attributable = without_checks or any(c.get('field') and (c.get('attempt_id') in attempts or c.get('case_id') in {a['case_id'] for a in attempts.values()}) for c in checks)
        meta = data.get('export') if isinstance(data,dict) else None
        if isinstance(meta,dict):
            raw_path = run / meta.get('file','')
            attributable = attributable and raw_path.is_file() and hashlib.sha256(raw_path.read_bytes()).hexdigest()==meta.get('sha256')
            attributable = attributable and set(meta.get('attempt_ids') or ()) <= set(attempts)
            if meta.get('case_history_sha256'):
                # The ledger only grows: a note recorded after the comparison keeps its history as a prefix.
                attributable = attributable and meta['case_history_sha256'] in ledger_prefix_hashes(run/'attempts.jsonl')
        if attributable:substantive.append(candidate)
    unique = {}
    for path in sorted(substantive):unique.setdefault(hashlib.sha256(path.read_bytes()).hexdigest(),path)
    return list(unique.values())


def withdrawn_comparisons(run, attempts, files=None):
    """Field results kept for History only: the record they read is no longer that case's record. No values or keys."""
    items, seen = [], set()
    for path in comparison_files(run, attempts) if files is None else files:
        data, checks = comparison_checks(path)
        for number, (aid, key) in sorted(replaced_checks(data, checks, attempts).items()):
            check = checks[number - 1]
            identity = (aid, check['field'], check.get('basis'), check_outcome(check), key)
            if identity in seen:
                continue
            seen.add(identity)
            items.append({'attempt_id': aid, 'case_id': attempts[aid]['case_id'], 'field': check['field'],
                          'basis': check.get('basis'), 'assessment': check_outcome(check),
                          'source': {'file': Path(path).resolve().relative_to(run).as_posix(),
                                     'sha256': hashlib.sha256(Path(path).read_bytes()).hexdigest(), 'item': number}})
    return items


def recorded_at(path):
    data, _ = comparison_checks(path)
    return str((data.get('export') or {}).get('recorded_at', '')) if isinstance(data, dict) else ''


def comparisons_agree(files, replaced):
    """Whether no two comparisons give one attempt, field and basis different results."""
    seen = {}
    for path in files:
        data, checks = comparison_checks(path)
        for number, check in enumerate(checks, 1):
            if not check.get('field') or number in replaced[path]:
                continue
            if not check.get('attempt_id'):
                return False
            result = json.dumps([check_outcome(check), check.get('expected'), check.get('saved'), check.get('state')], sort_keys=True)
            if seen.setdefault((check['attempt_id'], check['field'], check.get('basis')), result) != result:
                return False
    return True


def different_version(versions):
    expected, actual = versions.get('attempt'), versions.get('export')
    return expected not in (None, '') and actual not in (None, '') and str(expected) != str(actual)


def same_version(expected, actual):
    """Whether both versions are known and equal. An absent or blank version establishes nothing."""
    return expected not in (None, '') and actual not in (None, '') and str(expected) == str(actual)


def review_saved_answers(run, attempts, matched_records, comparisons=(), *, ignore_pending=False, strict=True):
    """Select current checks and outstanding expectations once for the counts and the owner report."""
    import csv

    def reference(path, **details):
        return {'file': path.resolve().relative_to(run).as_posix(),
                'sha256': hashlib.sha256(path.read_bytes()).hexdigest(), **details}

    warnings = []
    selection = {'status':'explicit' if comparisons else 'not_available'}
    discovered = comparison_files(run, attempts, strict=strict and not comparisons)
    chosen = [p if p.is_absolute() else run / p for p in map(Path, comparisons)]
    replaced = {p: replaced_checks(*comparison_checks(p), attempts) for p in dict.fromkeys([*discovered, *chosen])}
    history_files = {hashlib.sha256(p.read_bytes()).hexdigest(): p for p in [*chosen, *discovered]}
    history = withdrawn_comparisons(run, attempts, list(history_files.values()))
    withdrawn_identities = {(h['attempt_id'], h['field'], h['basis']) for h in history}
    carried, combined = [], False
    if not chosen:
        # A comparison whose field results all rest on a replaced record is History; it cannot compete.
        current_files = [p for p in discovered if any(c.get('field') and n not in replaced[p] for n, c in enumerate(comparison_checks(p)[1], 1))]
        marker = run/'browser-private/revision-pending.json'
        wanted = json.loads(marker.read_text(encoding='utf-8-sig')).get('comparison_sha256') if marker.is_file() and not ignore_pending else None
        # The rendering pass compares the same CSV again. Equal results on the same file are one comparison.
        distinct = {}
        for p in sorted(current_files, key=lambda p: hashlib.sha256(p.read_bytes()).hexdigest() != wanted):
            data, checks = comparison_checks(p)
            digest = (data.get('export') or {}).get('sha256') if isinstance(data, dict) else None
            distinct.setdefault((digest, json.dumps(checks, sort_keys=True)) if digest else p, p)
        current_files = list(distinct.values())
        clean = [p for p in current_files if not replaced[p]]
        pending = [p for p in current_files if hashlib.sha256(p.read_bytes()).hexdigest()==wanted]
        if len(current_files)==1:
            chosen=current_files;selection={'status':'unique_field_comparison','source':reference(chosen[0])}
        elif len(current_files)>1:
            # A pending report identifies a file, not the owner's choice between conflicting rechecks.
            conflicting_rechecks = history and len(clean) > 1 and not comparisons_agree(clean, replaced)
            if len(pending)==1 and not conflicting_rechecks:chosen=pending;selection={'status':'pending_revision_identifies_current','source':reference(chosen[0])}
            elif len(clean)==1:chosen=clean;selection={'status':'other_comparisons_rest_on_a_replaced_record','source':reference(chosen[0])}
            elif history and comparisons_agree(current_files, replaced):
                # After a correction, checks can be repeated one at a time. Results that do not conflict need no choice.
                chosen=[max(current_files, key=recorded_at)];combined=True
                selection={'status':'comparisons_do_not_conflict','sources':[reference(p) for p in current_files]}
            else:
                selection={'status':'ambiguous','sources':[reference(p) for p in current_files]}
                warnings.append({'warning':'choose_current_comparison','sources':selection['sources']})
        elif discovered:
            selection={'status':'only_replaced_record_comparisons','sources':[reference(p) for p in discovered]}
        if chosen:
            # A partly replaced comparison still holds the other cases' results.
            # Another current comparison supplies only a withdrawn check that the chosen one did not repeat.
            carried = sorted((p for p in current_files if p not in chosen and (replaced[p] or history)), reverse=True, key=recorded_at)
    reviewed = []
    seen = set()
    checked_fields = set()
    for path in [*chosen,*carried]:
        data,checks=comparison_checks(path)
        earlier_fields=set(checked_fields)
        if isinstance(data,dict):
            bindings = data.get('row_bindings', [])
            meta = data.get('export', {})
            versions_from_csv = {}
            if meta.get('acquisition') == 'tester_supplied_existing_csv' and meta.get('key_column'):
                # Older supplied-export receipts omitted ordinary keyed bindings.
                # Re-establish them only from the preserved CSV and confirmed ledger keys.
                retained = run / meta['file']
                if retained.is_file() and hashlib.sha256(retained.read_bytes()).hexdigest() == meta.get('sha256'):
                    with retained.open(encoding=meta.get('csv_encoding', 'utf-8-sig'), newline='') as stream:
                        rows = list(csv.DictReader(stream, delimiter=meta.get('csv_delimiter', ',')))
                    scoped = [attempts[aid] for aid in meta.get('attempt_ids', []) if aid in attempts]
                    from browser_exchange import match_synthetic
                    keyed = match_synthetic(scoped, rows, meta['key_column'], {})
                    bindings = [*bindings, *keyed['matched']]
                    version_column = meta.get('version_column')
                    versions_from_csv = {m['attempt_id']: {'attempt': attempts[m['attempt_id']].get('deployed_version'),
                                                           'export': m['record'].get(version_column)} for m in keyed['matched']}
                else:
                    bindings = []
            versions = {**data.get('versions_by_matched_attempt', {}), **versions_from_csv}
            for binding in bindings:
                aid=binding['attempt_id']
                if aid in versions and different_version(versions[aid]):
                    continue
                if aid in attempts and not replaced_record(attempts[aid], binding['instance_id']):matched_records[aid]={'instance_id':binding['instance_id'],'source':reference(path),
                                                         'basis':'attributable supplied-export row binding'}
        for line,check in enumerate(checks,1):
            if line in replaced[path]:
                continue  # History: this result read a record the case is no longer bound to.
            aid=check.get('attempt_id');field=check.get('field');basis=check.get('basis')
            if aid is None and check.get('case_id'):
                candidates=[a['attempt_id'] for a in attempts.values() if a['case_id']==check['case_id'] and a['attempt_id'] in matched_records]
                if len(candidates)==1:aid=candidates[0]
            if aid is None:
                warnings.append({'warning':'comparison_attempt_unattributable','file':str(path.relative_to(run)),'item':line})
            if path in carried and (not field or (aid,field,basis) in earlier_fields
                                    or not combined and not replaced[path] and (aid,field,basis) not in withdrawn_identities):
                continue
            checked_fields.add((aid,field,basis))
            identity=(aid or check.get('case_id'),field,basis)
            if identity in seen:
                raise ValueError(f'{path.name}, item {line}: duplicate comparison for {identity}. Pass only the current comparison with --comparison.')
            seen.add(identity)
            state=check_outcome(check)
            if state != 'unverified' and aid not in matched_records:
                state = 'unverified'
                warnings.append({'warning':'comparison_has_no_verified_record_binding','file':str(path.relative_to(run)),'item':line})
            source = reference(path, item=line)
            if isinstance(data, dict) and meta.get('sha256'):
                source['export_sha256'] = meta['sha256']
            reviewed.append((aid, check, state, source))
    open_fields = {(h['attempt_id'], h['field'], h['basis']): h['case_id'] for h in history
                   if (h['attempt_id'], h['field'], h['basis']) not in checked_fields}
    if selection['status'] == 'ambiguous':
        open_fields = {}  # Until there is a current comparison, its omissions are unknown.
    # A choice counts only the chosen comparison. What another current comparison checked is named, not called unchecked.
    outside = {}
    if comparisons and history:
        for path in discovered:
            for line, check in enumerate(comparison_checks(path)[1], 1):
                identity = (check.get('attempt_id'), check.get('field'), check.get('basis'))
                if (line not in replaced[path] and identity[0] in attempts and identity[1]
                        and identity not in checked_fields and check_outcome(check) != 'unverified'):
                    outside[identity] = attempts[identity[0]]['case_id']
    for (_, field, basis), case in outside.items():
        warnings.append({'warning': f'checked_outside_chosen_comparison: {case} {field}' + (f' ({basis_label(basis)})' if basis else ''),
                         'note': 'Another comparison checked this. Its result is not counted because a different comparison was chosen.'})
    for identity, case in open_fields.items():
        if identity in outside:
            continue
        _, field, basis = identity
        warnings.append({'warning': f'withdrawn_comparison_not_rechecked: {case} {field}' + (f' ({basis_label(basis)})' if basis else ''),
                             'note': 'The record this field was compared on is no longer the record of this case. Compare the field on the right record, for this expectation.'})
    def listed(identities):
        return [{'attempt_id': aid, 'case_id': case, 'field': field, 'basis': basis, 'outside_choice': (aid, field, basis) in outside}
                for (aid, field, basis), case in identities.items()]

    uncounted = listed({identity: case for identity, case in outside.items() if identity not in open_fields})
    return selection, history, reviewed, listed(open_fields), uncounted, warnings, [*chosen, *carried]


def apply_late_records(run, attempts, matched_records, chosen, reference, warnings, tested_version):
    """Count a save as confirmed in this report when a verified export holds its attributed row.

    The ledger is not changed. A key the tester or the site gave must be the row's key; a row found
    another way counts only through the comparison in use. `tested_version` holds attempts already matched to a
    record of the version they tested.
    """
    from browser_exchange import csv_document
    rows_by_attempt = {}
    other_versions = {}
    tested_version = set(tested_version)
    for path in dict.fromkeys([*comparison_files(run, attempts, without_checks=True), *chosen]):
        data, _ = comparison_checks(path)
        meta = data.get('export') if isinstance(data, dict) else None
        if not isinstance(meta, dict) or not meta.get('key_column'):
            continue
        retained = run / meta.get('file', '')
        if not retained.is_file() or hashlib.sha256(retained.read_bytes()).hexdigest() != meta.get('sha256'):
            continue
        rows = None
        for binding in data.get('row_bindings') or []:
            aid, key = binding['attempt_id'], binding['instance_id']
            a = attempts.get(aid)
            if (not a or not key or a.get('submission') not in ('reported', 'arrived', 'uncertain', 'confirmed')
                    or replaced_record(a, key) or own_key(a) != key and path not in chosen):
                continue
            if rows is None:
                rows = csv_document(retained.read_bytes(), delimiter=meta.get('csv_delimiter', ','),
                                    encoding=meta.get('csv_encoding', 'utf-8-sig'))[1]
            mine = [row for row in rows if row.get(meta['key_column']) == key]
            version = meta.get('version_column')
            if len(mine) == 1 and different_version({'attempt': a.get('deployed_version'), 'export': mine[0].get(version)}):
                other_versions[aid] = a['case_id']
            if len(mine) == 1 and same_version(a.get('deployed_version'), mine[0].get(version)):
                tested_version.add(aid)
            if a.get('submission') == 'confirmed':
                continue  # Keep the original save evidence; this export only explains the row.
            if len(mine) != 1 or version and a.get('deployed_version') and str(mine[0].get(version)) != str(a['deployed_version']):
                continue
            rows_by_attempt.setdefault(aid, {})[key] = path
    for aid, keys in rows_by_attempt.items():
        if len(keys) != 1:
            continue  # Two exports bind this case to different rows.
        (key, path), = keys.items()
        taken = any(other != aid and (own_key(a) == key or key in rows_by_attempt.get(other, {})) for other, a in attempts.items())
        if taken:
            continue
        attempts[aid].update(ledger_submission=attempts[aid]['submission'], submission='confirmed', instance_id=key,
                             confirmed_by_export=reference(path))
        matched_records.setdefault(aid, {'instance_id': key, 'source': reference(path),
                                         'basis': 'attributable supplied-export row binding'})
    # Once a row of the tested version is matched, another version's row explains nothing that is missing.
    for case in sorted({case for aid, case in other_versions.items() if aid not in matched_records or aid not in tested_version}):
        warnings.append({'warning': f'{case}: key found in another form version',
                         'note': 'That export row does not count as a matched record for the tested version.'})


RECORD_COMPARISON = 'sfc-saved-value-comparison/1'
# A comparison saved before v0.4.20 named a JSON file by the first of these; it is still read.
SOURCE_LABELS = {'filtered API read-back': 'the records JSON file', 'supplied records': 'the records JSON file',
                 'wide CSV export': 'the wide CSV export'}
NO_SOURCE = 'This comparison does not say which export it read, so it is not counted. '
NOT_SEARCHED = {'return', 'browser', 'browser-private', 'setup', 'node_modules'}


def is_record_comparison(path):
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and data.get('format') == RECORD_COMPARISON


def export_label(path):
    """The source of a browser-exchange comparison, in the words the counts use."""
    data, _ = comparison_checks(path)
    meta = data.get('export') if isinstance(data, dict) else None
    if not isinstance(meta, dict):
        return 'the comparison file'
    if meta.get('source') == 'surveycto_desktop':
        return 'the SurveyCTO Desktop export'
    return 'the wide CSV export' if meta.get('layout') == 'wide' else 'the CSV export'


def record_comparisons(run, attempts, chosen=()):
    """Comparisons written by `retrieval.py compare`, one per source. One named with --comparison is read
    wherever it sits inside the run folder; the others are found by a search that leaves out the folders
    of session files (NOT_SEARCHED).

    Returns ({source label: (path, data) or None when two differ and none was chosen}, warnings,
    [{file, reason} for each named file that is not counted]).
    A file of the same shape that does not name its source is not counted."""
    found, warnings, not_counted = {}, [], []
    root = run.resolve()
    chosen = {Path(p).resolve() for p in chosen}
    inside = {p for p in chosen if p.is_relative_to(root)}
    for path in sorted(chosen - inside):
        not_counted.append({'file': path.name, 'reason': 'it is outside the run folder'})
    searched = {path.resolve() for path in run.rglob('*.json')
                if not (NOT_SEARCHED & set(path.relative_to(run).parts)
                        or any(part.startswith('.') for part in path.relative_to(run).parts))}
    for path in sorted(searched | inside):
        parts = path.relative_to(root).parts
        named = path in inside
        try:
            raw = path.read_bytes()
        except OSError:
            if named:
                not_counted.append({'file': '/'.join(parts), 'reason': 'it could not be read'})
            continue
        if not named and (b'records_sha256' not in raw or b'saved_value_comparison' not in raw):
            continue
        try:
            data = json.loads(raw.decode('utf-8-sig'))
        except ValueError:
            data = None
        if not isinstance(data, dict) or not isinstance(data.get('saved_value_comparison'), list):
            if named:
                not_counted.append({'file': '/'.join(parts), 'reason': 'it is not a comparison written by retrieval.py compare'})
            continue
        if data.get('format') != RECORD_COMPARISON or data.get('source') not in SOURCE_LABELS:
            warnings.append({'warning': 'comparison_source_not_recorded: ' + '/'.join(parts),
                             'note': NO_SOURCE + 'Run retrieval.py compare again to count it.'})
            if named:
                not_counted.append({'file': '/'.join(parts), 'reason': 'it does not say which export it read'})
            continue
        found.setdefault(SOURCE_LABELS[data['source']], []).append((path, data))
    for item in not_counted:
        warnings.append({'warning': 'named_comparison_not_counted: ' + item['file'],
                         'note': 'The comparison named with --comparison is not counted: %s.' % item['reason']})
    picked = {}
    for label, candidates in found.items():
        outcomes = {json.dumps(sorted((c.get('attempt_id'), c.get('field'), c.get('basis'), check_outcome(c))
                                      for c in data['saved_value_comparison'] if c.get('field')), default=str)
                    for _, data in candidates}
        named = [item for item in candidates if item[0].resolve() in chosen]
        if len(outcomes) == 1 or len(named) == 1:
            picked[label] = named[0] if named else candidates[0]
        else:
            picked[label] = None
            warnings.append({'warning': 'choose_current_comparison: %d comparisons from %s give different results'
                                        % (len(candidates), label),
                             'files': ['/'.join(p.relative_to(root).parts) for p, _ in candidates],
                             'next': 'Pass the current one with --comparison.'})
    return picked, warnings, not_counted


def approved_case_ids(run):
    """Case IDs in the setup scope this run recorded, with every earlier scope a revise replaced.

    Read from the open journal named in browser-private/setup-journal-home.json, and from the
    snapshots that close writes into browser-private. Only journals owned by this run count."""
    private = run / 'browser-private'
    states = []
    home = private / 'setup-journal-home.json'
    try:
        opened = json.loads(home.read_text(encoding='utf-8-sig')) if home.is_file() else {}
        from setup_exclusivity import no_client_marker
        marker = no_client_marker(opened['root'], opened['form_id']) if opened.get('root') and opened.get('form_id') else None
        if marker is not None and marker.is_file():
            states.append(json.loads(marker.read_text(encoding='utf-8-sig')))
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    for closure in [private / 'setup-closure.json', *sorted((private / 'setup-closures').glob('*.json'))]:
        try:
            states.append(json.loads(closure.read_text(encoding='utf-8-sig')).get('journal'))
        except (OSError, ValueError, AttributeError):
            continue
    found = set()
    for state in states:
        if not isinstance(state, dict) or str(state.get('owner', '')) != str(run):
            continue
        for scope in [state.get('scope'), *(r.get('prior_scope') for r in state.get('revisions', []) if isinstance(r, dict))]:
            if isinstance(scope, dict) and isinstance(scope.get('cases'), list):
                found.update(c for c in scope['cases'] if isinstance(c, str))
    return found


def build_run(run, *, case_inputs=None, cases=None, findings=(), comparisons=(), sample_comparison=None,
              outside_comparisons=()):
    """Construct accounting from preserved input rows, attempt events and attributable evidence."""
    import csv
    import hashlib
    from attempts import AttemptLedger
    from browser_session import reconcile as answer_reconcile
    import sessions
    import retrieval
    run = Path(run).resolve(strict=True)
    attempts = AttemptLedger(run / 'attempts.jsonl', {}).attempts()
    inputs = Path(case_inputs or run / 'cases/case-inputs.csv')
    if not inputs.is_file():
        raise ValueError('Case inputs not found at ' + str(inputs) + '; pass --case-inputs with the existing case table.')
    with inputs.open(newline='', encoding='utf-8-sig') as stream:
        reader = csv.DictReader(stream)
        for column in ('case_id', 'field_path'):
            if column not in (reader.fieldnames or []):
                raise ValueError('Missing case-inputs column '+column+'; pass --case-inputs with a table containing it.')
        prepared = list(enumerate(reader, 2))
    from_inputs = {r['case_id'] for _,r in prepared}
    from_approval = approved_case_ids(run) - from_inputs
    case_records = cases or [{'id': cid} for cid in sorted(from_inputs | from_approval)]
    observations, browser, warnings = [], {}, []
    def add(aid, stage, field, source, **extra):
        if aid not in attempts: return
        observations.append({'id': 'evidence-%06d' % (len(observations)+1), 'attempt_id': aid, 'case_id':attempts[aid]['case_id'],
                             'route': attempts[aid]['route'], 'stage': stage, 'field': field,
                             'source_reference': source, **extra})
    def reference(path, **details):
        return {'file': Path(path).resolve().relative_to(run).as_posix(),
                'sha256': hashlib.sha256(Path(path).read_bytes()).hexdigest(), **details}
    for aid,a in attempts.items():
        for line,row in prepared:
            if row['case_id'] == a['case_id']:
                add(aid,'prepared',row['field_path'],reference(inputs,line=line),value=row['value'])
    for path in run.glob('browser/**/steps.jsonl'):
        folder = path.parent; brief_path = folder/'brief.json'
        if not brief_path.exists(): continue
        brief = json.loads(brief_path.read_text(encoding='utf-8-sig'));aid = brief['attempt_id']
        if aid not in attempts: continue
        steps = sessions.load_jsonl(path)
        browser[aid] = sessions.browser_session(steps)
        disposition = folder/'disposition.jsonl'
        if disposition.exists() and any(e.get('action') == 'start_over' for e in sessions.load_jsonl(disposition)):
            # An after-close disposition can document the same click as a step.
            browser[aid].update(discard='start_over_used', start_over_used=True,
                                start_over_uses=max(1, browser[aid]['start_over_uses']))
        answers,_,_ = answer_reconcile(brief,steps)
        for answer in answers:
            if answer['entry_recorded']:
                history = [h for h in answer['history'] if h['action'] in ('answer','navigate')]
                add(aid,'delivered',answer['identity'],reference(path,step=history[-1]['n']),value=answer['last_entered'])
        for step in steps:
            if step['action'] in ('observe','observe_value','inspect','choice_missing'):
                add(aid,'observed',step.get('field'),reference(path,step=step['n']),value=step.get('value'),
                    screen_stage=step.get('screen_stage') or ('before_save' if not any(s.get('action')=='submit' for s in steps[:steps.index(step)+1]) else 'unknown'))
    matched_records = {}
    tested_version = set()
    for meta_path in run.glob('**/retrieval.json'):
        if 'return' in meta_path.relative_to(run).parts: continue
        meta = json.loads(meta_path.read_text(encoding='utf-8-sig')); path=meta_path.with_name('records.json')
        if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest()!=meta.get('sha256'):
            warnings.append({'warning':'retrieval_bytes_unverified','file':str(meta_path.relative_to(run))});continue
        target=meta.get('target',{});eligible=[a for a in attempts.values() if all(
            a.get('target',{}).get(k, v)==v for k,v in target.items() if k in ('server','group_id','form_id'))
            and (not target.get('version') or a.get('deployed_version')==target['version'])]
        matched = retrieval.match(eligible,json.loads(path.read_text(encoding='utf-8-sig')))
        for item in matched['matched']:matched_records[item['attempt_id']]={'instance_id':item['instance_id'],'source':reference(meta_path)}
        tested_version |= {item['attempt_id'] for item in matched['matched']
                           if same_version(attempts[item['attempt_id']].get('deployed_version'), item['record'].get('formdef_version'))}
    named_records = [p for p in comparisons if is_record_comparison(p if Path(p).is_absolute() else run / p)]
    comparisons = [p for p in comparisons if p not in named_records]
    selection, history, reviewed, outstanding, _, notes, files = review_saved_answers(run, attempts, matched_records, comparisons)
    warnings.extend(notes)
    field_counts = {'matched': 0, 'differed': 0, 'unverified': len(outstanding)}
    by_source = {}
    # One observation per check verified by at least one source; the per-source numbers are kept beside it.
    verified = set()
    for aid, check, state, source in reviewed:
        field_counts[state] += 1
        tally = by_source.setdefault(export_label(run / source['file']), {'matched': 0, 'differed': 0, 'unverified': 0})
        tally[state] += 1
        if state != 'unverified':
            match = matched_records[aid]
            add(aid, 'saved_value_verified', check['field'], source, instance_id=match['instance_id'],
                assessment=state, export_row_binding=match.get('basis'))
            verified.add((aid, check['field'], check.get('basis')))
    # Comparisons made with retrieval.py compare: each source counted on its own, never added to another.
    picked, record_notes, named_not_counted = record_comparisons(run, attempts, [p if Path(p).is_absolute() else run / p for p in named_records])
    warnings.extend(record_notes)
    for label, item in sorted(picked.items(), key=lambda pair: (pair[0] != 'the wide CSV export', pair[0])):
        if label in by_source:
            warnings.append({'warning': 'two_comparisons_from_one_source: ' + label,
                             'note': 'The comparison chosen for the report is counted; the retrieval.py result is not.'})
            continue
        if item is None:
            by_source[label] = None
            continue
        path, data = item
        tally = by_source.setdefault(label, {'matched': 0, 'differed': 0, 'unverified': 0})
        for line, check in enumerate(data['saved_value_comparison'], 1):
            aid, key = check.get('attempt_id'), check.get('instance_id')
            a = attempts.get(aid)
            if not check.get('field') or a is None:
                continue
            state = check_outcome(check)
            if state != 'unverified' and (a.get('submission') != 'confirmed' or not key or own_key(a) != key
                                          or replaced_record(a, key)):
                state = 'unverified'
                warnings.append({'warning': 'comparison_has_no_verified_record_binding',
                                 'file': path.relative_to(run).as_posix(), 'item': line})
            tally[state] += 1
            if state != 'unverified':
                matched_records.setdefault(aid, {'instance_id': key, 'source': reference(path)})
                if (aid, check['field'], check.get('basis')) in verified:
                    continue  # Already counted from another source: sources are never added together.
                verified.add((aid, check['field'], check.get('basis')))
                add(aid, 'saved_value_verified', check['field'], reference(path, item=line), instance_id=key,
                    assessment=state, comparison_source=label)
    apply_late_records(run, attempts, matched_records, files, reference, warnings, tested_version)
    # Generated sample comparisons retain raw differences; those are not field findings.
    sample = None
    if sample_comparison:
        candidate_paths = [run / sample_comparison]
    else:
        candidate_paths = sorted(path for path in run.glob('**/*compar*.json')
                                 if 'return' not in path.relative_to(run).parts)
    sample_sources = {}
    for path in candidate_paths:
        try:
            data = json.loads(path.read_text(encoding='utf-8-sig'))
        except (OSError, ValueError):
            if sample_comparison:
                raise ValueError(f'Invalid sample comparison {path}. Regenerate it or select a valid report with --sample-comparison.') from None
            warnings.append({'warning': 'unreadable_sample_comparison',
                             'file': str(path.relative_to(run)),
                             'next': 'Regenerate this file or select a valid report with --sample-comparison.'})
            continue
        if not isinstance(data, dict) or data.get('format') != 'sfc-generated-sample-comparison/2':
            if sample_comparison:
                raise ValueError(f'sample_comparison_format_unrecognized: {path}. Select a generated sample comparison JSON with --sample-comparison.')
            continue
        source = reference(path)
        sample_sources[source['sha256']] = (data, source)
    if len(sample_sources) > 1:
        # One made on a replaced record cannot compete with one made on the current record.
        kept = {k: v for k, v in sample_sources.items() if not any(
            replaced_record(attempts[aid], item.get('instance_id')) for item in v[0]['records']
            for aid in item.get('confirmed_attempts', []) if aid in attempts)}
        sample_sources = kept if len(kept) == 1 else sample_sources
    if len(sample_sources) > 1:
        warnings.append({'warning': 'choose_current_sample_comparison_with_--sample-comparison'})
    elif sample_sources:
        data, source = next(iter(sample_sources.values()))
        sample = {'selected': len(data['records']), 'confirmed': 0, 'matched': 0,
                  'raw_cell_differences': len(data['differences']), 'source': source}
        sample['unbound_diagnostic_differences'] = sum(diff.get('row_basis') == 'unbound_diagnostic_only'
                                                       for diff in data['differences'] if isinstance(diff, dict))
        sample['keyed_cell_differences'] = sample['raw_cell_differences'] - sample['unbound_diagnostic_differences']
        for item in data['records']:
            aids = item.get('confirmed_attempts', [])
            attempt = attempts.get(aids[0]) if len(aids) == 1 else None
            if not item.get('submission_attributed') or not attempt:
                continue
            if (attempt.get('case_id') != item['case_id'] or attempt.get('submission') != 'confirmed'
                    or not attempt.get('instance_id')):
                warnings.append({'warning': 'sample_confirmation_differs_from_ledger', 'case_id': item['case_id']})
                continue
            sample['confirmed'] += 1
            if replaced_record(attempt, item.get('instance_id')):
                stale = sum(diff.get('case_id') == item['case_id'] for diff in data['differences'])
                sample['raw_cell_differences'] -= stale
                sample['keyed_cell_differences'] -= stale
                warnings.append({'warning': 'sample_comparison_used_a_withdrawn_record: ' + item['case_id'],
                                 'next': 'Compare the sample again on the corrected record.'})
            elif item['record_status'] == 'matched':
                sample['matched'] += 1
                matched_records.setdefault(aids[0], {'instance_id': attempt['instance_id'],
                    'source': {**source, 'export_row': item['export_row']}, 'basis': 'attributed generated sample export row'})
    for aid,match in matched_records.items():
        attempts[aid]['record_match']=match
        add(aid,'record_retrieved',None,match['source'],instance_id=match['instance_id'],export_row_binding=match.get('basis'))
    if history:
        stages = {o['id']: o['stage'] for o in observations}
        rest = [f['id'] for f in findings if any(stages.get(oid) in (None, 'saved_value_verified', 'record_retrieved')
                                                 for oid in f.get('observation_ids') or ())]
        if rest:
            warnings.append({'warning': 'recheck_findings_after_withdrawn_match: ' + ', '.join(rest),
                             'note': 'A saved-record match was withdrawn since an earlier comparison. Confirm that each finding still rests on a current result, and cite its current observation.'})
    counts={'submissions_confirmed':sum(a.get('submission')=='confirmed' for a in attempts.values()),
            'records_matched':None if selection['status']=='ambiguous' and not matched_records else len(matched_records)}
    import window_evidence
    window_logs=[];window_sources=[];log_hashes=set();launch_only=[]
    for path in run.glob('browser/**/*.json'):
        try: data=json.loads(path.read_text(encoding='utf-8-sig'))
        except (OSError, ValueError):
            warnings.append({'warning':'browser_json_not_readable','source':reference(path)});continue
        log=data.get('session') if isinstance(data,dict) and isinstance(data.get('session'),dict) else data
        if not isinstance(log,dict) or not isinstance(log.get('windows'),list) or not isinstance(log.get('stages'),list):
            if isinstance(data,dict) and 'enable_attempted' in data and 'restore_verified' in data:
                launch_only.append(path.relative_to(run).as_posix())
            continue
        key=hashlib.sha256(json.dumps(log,sort_keys=True).encode()).hexdigest()
        if key not in log_hashes:
            log_hashes.add(key);window_logs.append(log);window_sources.append(reference(path))
    window_detail=window_evidence.windows_summary(window_logs) if window_logs else None
    window_count=(window_detail['counts']['access_enabled'] if not window_detail['counts']['access_enable_unknown'] else None) if window_detail else None
    upload_journal=run/'deployment-journal.jsonl'
    upload_events=sessions.load_jsonl(upload_journal) if upload_journal.exists() else []
    stage_file=run/'stage-times.jsonl'
    # Entries and screen observations come only from step records; without one they are not counted.
    unstepped=sorted(aid for aid,a in attempts.items() if a['route']=='browser' and aid not in browser)
    not_counted={'stages':['delivered','observed'],'attempts':unstepped,
                 'reason':"no step record was kept for these attempts; the session's own case summaries describe them"} if unstepped else None
    nothing=None
    if not attempts:
        ledger_path=run/'attempts.jsonl'
        nothing={'looked_for':['attempts.jsonl: '+('no reserved attempt' if ledger_path.is_file() else 'not found'),
                               'browser/**/steps.jsonl: %d found' % len(list(run.glob('browser/**/steps.jsonl')))],
                 'next':'Nothing to count: no attempt was recorded in this run. Write a counts summary from your case notes '
                        '(see report_counts.py --help) and run report_counts.py on it.'}
    stage_times=[{**stamp,'source_reference':reference(stage_file,line=n)} for n,stamp in enumerate(sessions.load_jsonl(stage_file),1)] if stage_file.exists() else []
    return {'cases':case_records,'attempts':list(attempts.values()),'observations':observations,'findings':list(findings),
            'sessions':sessions.reconcile(attempts.values(),browser=browser,windows=window_count),
            'windows_detail':window_detail,'comparison_selection':selection,
            **({'outside_comparisons':[{'description':str(d)} for d in outside_comparisons]} if outside_comparisons else {}),
            'count_sources':{'comparison':selection,
                            'cases':'--cases' if cases else {'case_inputs':len(from_inputs),
                                                             'approved_scope_only':sorted(from_approval)},
                            'upload_journal':reference(upload_journal) if upload_events else None},
            'upload_diagnostics':[{'event':e['event'],'outcome':e.get('outcome'),'diagnostic':e.get('diagnostic')} for e in upload_events if e.get('event')=='outcome'],
            'stage_times':stage_times,'generated_sample':sample,
            'retrieval':{'counts':counts},'field_comparisons':None if selection['status']=='ambiguous' else field_counts,
            **({'field_comparisons_by_source':by_source} if by_source else {}),
            **({'comparisons_not_counted':named_not_counted} if named_not_counted else {}),
            **({'withdrawn_comparisons':history} if history else {}),'build_warnings':warnings,
            'not_counted':not_counted,'nothing_to_count':nothing,
            'source_policy':'Every generated observation carries a file hash and row, step or item where applicable. No saved comparison creates a screen observation.'}


def package_line():
    """The source edition and version every report states (v0.4.5)."""
    import paths
    routes = ' and '.join(ROUTES[r] for r in paths.ROUTES_INCLUDED) or 'none'
    try:
        candidate = json.loads((paths.PACKAGE / 'PACKAGE-FILES.json').read_text(encoding='utf-8-sig')).get('candidate')
    except (OSError, ValueError, AttributeError):
        candidate = None
    candidate_label = f' ({candidate})' if candidate else ''
    return 'Survey Tester Toolkit %s, %s%s (routes in this package: %s)' % (
        paths.VERSION, paths.EDITION_INFO['title'], candidate_label, routes)


def _shown_routes(c):
    """Return the route columns for this edition."""
    import paths
    names = [ROUTES[r] for r in ROUTES if paths.route_included(r)
             or c['attempts'].get(ROUTES[r]) or c['route_executions_reaching_form'].get(ROUTES[r])]
    return names or [ROUTES['browser']]


def source_line(label, tally):
    """One source's completed saved-field comparisons, e.g. 48 (48 matched), from the wide CSV export."""
    if tally is None:
        return 'not determined: comparisons from %s give different results' % label
    done = tally['matched'] + tally['differed']
    parts = ['%d matched' % tally['matched']] + (['%d differed' % tally['differed']] if tally['differed'] else [])
    return '%d%s, from %s%s' % (done, ' (%s)' % ', '.join(parts) if done else '', label,
                                ', and %d left unverified' % tally['unverified'] if tally['unverified'] else '')


def planned_breakdown(c):
    """Main cases and short variants, when any planned case names the main case it varies."""
    variants = len(c.get('cases_short_variants') or ())
    main = c['cases_planned'] - variants
    plural = lambda n: '' if n == 1 else 's'
    return ' (%d main case%s, %d short variant%s)' % (main, plural(main), variants, plural(variants)) if variants else ''


def markdown(result):
    c = result['counts']
    if c.get('nothing_to_count'):
        n = c['nothing_to_count']
        return '\n'.join(['Package: ' + (c.get('package') or package_line()), '',
                          '**Nothing to count.** No attempt was recorded, so this table shows no counts. Looked for: '
                          + '; '.join(n.get('looked_for', [])) + '.', '', n.get('next', '')]) + '\n'
    shown = _shown_routes(c)
    both = len(shown) > 1
    head = '| Count | %s |' % ' | '.join(shown + (['Total'] if both else []))
    rule = '| --- |' + ' --- |' * (len(shown) + (1 if both else 0))

    def row(label, by_route):
        values = [by_route.get(r, 0) for r in shown]
        return '| %s | %s |' % (label, ' | '.join(str(v) for v in values + ([sum(by_route.values())] if both else [])))
    unknown_reach = c.get('attempts_reach_not_counted') or {}
    reach_row = row('Route executions that reached the form', c['route_executions_reaching_form'])
    if any(unknown_reach.values()):
        known = [c['route_executions_reaching_form'].get(r, 0) for r in shown]
        open_ = [unknown_reach.get(r, 0) for r in shown]
        if both:
            known.append(sum(known)); open_.append(sum(open_))
        reach_row = '| Route executions that reached the form | %s |' % ' | '.join(
            '%d, and %d not counted' % (k, u) if u else str(k) for k, u in zip(known, open_))
    lines = [
        'Package: ' + (c.get('package') or package_line()), '', head, rule,
        row('Attempts (including failed starts)', c['attempts']),
        reach_row,
        '', '| Cases | Number |', '| --- | --- |',
        '| Planned | %d%s |' % (c['cases_planned'], planned_breakdown(c)),
        '| Executed (unique cases, counted once) | %d |' % c['cases_executed_unique'],
    ]
    if not result['valid']:
        lines = ['**Report incomplete: resolve the record problems below before using these counts.**',''] + lines
    lines += [
        '| Attempted, but no attempt reached the form | %d%s |' % (
            len(c['cases_attempted_not_reaching_form']),
            (' (%s)' % ', '.join(c['cases_attempted_not_reaching_form'])) if c['cases_attempted_not_reaching_form'] else ''),
        '| Not attempted (no attempt made) | %d%s |' % (c['cases_unattempted'], (' (%s)' % ', '.join(
            c['cases_not_attempted'])) if c.get('cases_not_attempted') else ''),
    ] + [
        '| Interviews the tester entered %s | %d (%s) |' % (how, len(c[key]), ', '.join(c[key]))
        for key, how in (('tester_entered', 'by hand'), ('tester_entered_in_part', 'in part')) if c.get(key)
    ] + ([
        '| Attempted, whether the form was reached not counted | %d (%s): no outcome was recorded for their attempts |' % (
            len(c['cases_attempted_reach_not_counted']), ', '.join(c['cases_attempted_reach_not_counted']))]
        if c.get('cases_attempted_reach_not_counted') else []) + [
        '', '| Submissions | Number |', '| --- | --- |',
        '| Confirmed with a record key | %d |' % c['submissions']['confirmed'],
        *(['| Of the confirmed, by a later export | %d (%s) |' % (len(c['confirmed_by_later_export']), ', '.join(c['confirmed_by_later_export']))]
          if c.get('confirmed_by_later_export') else []),
        '| Record arrival observed, key pending | %d |' % c['submissions']['arrived'],
        '| Site reported success, arrival pending | %d |' % c['submissions']['reported'],
        '| Requested, not confirmed | %d |' % c['submissions']['requested_unconfirmed'],
        '| Uncertain | %d |' % c['submissions']['uncertain'],
        '| Refused with a known outcome | %d |' % c['submissions']['refused'],
        '| Rehearsal attempts | %d |' % c['attempts_by_mode']['rehearsal'],
        '| Submission-mode attempts | %d |' % c['attempts_by_mode']['submission'],
        '', 'These are separate evidence counts, not a cumulative funnel. Field inputs, screen observations, matched records and field comparisons have different units.', '', '| Evidence stage | Recorded units |', '| --- | --- |',
    ]
    labels = {'prepared': 'Prepared field inputs', 'delivered': 'Recorded entries or values sent', 'observed': 'Screen observations', 'assessed': 'Explicit assessments',
              'record_retrieved': 'Matched submitted records', 'saved_value_verified': 'Completed saved-field comparisons'}
    skipped = c.get('not_counted') or {}
    outside = c.get('outside_comparisons') or []
    packaged = ((c.get('count_sources') or {}).get('comparison') or {}).get('status')
    # The wide CSV first: it is the source that can settle a multiple-choice answer.
    by_source = dict(sorted((c.get('field_comparisons_by_source') or {}).items(),
                            key=lambda pair: (pair[0] != 'the wide CSV export', pair[0])))
    for stage in STAGES:
        units = c['claims_by_stage'][stage]
        if stage in skipped.get('stages', ()):
            units = '%s; not counted for %d attempt%s: no step record was kept' % (
                units, len(skipped['attempts']), '' if len(skipped['attempts']) == 1 else 's')
        named_out = '; '.join('not counted: %s (%s)' % (n['file'], n['reason']) for n in c.get('comparisons_not_counted') or ())
        if stage == 'saved_value_verified' and by_source:
            units = '; '.join([source_line(label, tally) for label, tally in by_source.items()] + ([named_out] if named_out else []))
        elif stage == 'saved_value_verified' and not units and named_out:
            units = named_out
        elif stage in ('record_retrieved', 'saved_value_verified') and not units and any(
                e['error'] == 'comparison_selection_ambiguous_choose_one_current_revision' for e in result['errors']):
            units = 'unknown (comparison ambiguous)'
        elif stage == 'saved_value_verified' and not units and outside:
            units = OUTSIDE
        elif stage == 'saved_value_verified' and not units and packaged == 'not_available' and c['submissions']['confirmed']:
            units = 'none made by the package; a comparison made outside it is not counted here'
        lines.append('| %s | %s |' % (labels[stage], units))
    if c.get('stage_times'):
        lines += ['', '| Recorded stage | Time | Basis | Source |','| --- | --- | --- | --- |']
        for stamp in c['stage_times']:
            lines.append('| %s | %s | %s | %s |' % tuple(str(stamp.get(k) or 'not supplied').replace('|','\\|') for k in ('stage','time','basis','source')))
        lines += ['', 'Stage stamps preserve supplied/approximate or recorder-call times; they do not establish browser action pacing.']
    if not sum(c['submissions'].values()):
        if c['attempts']['Browser']:
            lines += ['', 'These browser attempts produced no new submissions.']
        else:
            lines += ['', 'No new submissions were recorded for these attempts.']
    s = c.get('sessions')
    if s:
        lines += ['', '| Interview sessions | Number |', '| --- | --- |']
        lines += ['| Attempts | %d |' % s['attempts'],
                  '| Interview sessions opened (attributable) | %d |' % s['sessions_opened_attributable'],
                  '| Attempts that opened no session | %d |' % s['attempts_without_session'],
                  '| Attempts with unknown opening | %d |' % s['attempts_session_unknown'],
                  '| Warm-up continuations (part of an opening, not extra sessions) | %d |'
                  % s['warmup_continuations_not_counted_as_sessions'],
                  '| Possible extra sessions not recorded (blank form after Start over) | %d |'
                  % s['possible_additional_sessions']]
        lines += ['| Discard requested or Start over used | %d |' % s['discard_or_start_over_requested'],
                  '| Attempts with unknown discard evidence | %s |' % s.get('discard_unknown', 'unknown in earlier counts'),
                  '| Discarded sessions confirmed removed | %d |' % s['disposition_confirmed']]
        if 'browser_start_over_uses' in s:
            lines.append('| Recorded Browser Start over uses | %d%s |' % (s['browser_start_over_uses'],
                         '; from step records only, none kept for %d attempt%s' % (
                             len(skipped['attempts']), '' if len(skipped['attempts']) == 1 else 's') if skipped else ''))
        if c.get('session_statement'):
            lines += ['', c['session_statement']]
    r = c.get('retrieval')
    if r:
        lines += ['', '| Submitted records | Number |', '| --- | --- |'] + [
            '| %s | %s |' % (k.replace('_', ' ').capitalize(), 'not determined: comparison ambiguous' if v is None else v) for k, v in r.items()]
    if c.get('generated_sample'):
        sample = c['generated_sample']
        lines += ['', '| Generated sample | Number |', '| --- | --- |',
                  '| Records selected | %d |' % sample['selected'],
                  '| Attributable confirmed submissions | %d |' % sample['confirmed'],
                  '| Matched sample records | %d |' % sample['matched'],
                  '| Raw cell differences (before interpretation) | %d |' % sample['raw_cell_differences']]
    if by_source:
        labels = list(by_source)
        lines += ['', '| Saved field checks | %s |' % ' | '.join(label[4:5].upper() + label[5:] if label.startswith('the ') else label
                                                         for label in labels),
                  '| --- |' + ' --- |' * len(labels)]
        lines += ['| %s | %s |' % (k, ' | '.join('not determined' if by_source[label] is None else str(by_source[label][k])
                                                for label in labels)) for k in ('matched', 'differed', 'unverified')]
    elif c.get('field_comparisons') and not (outside and not sum(c['field_comparisons'].values())):
        lines += ['', '| Saved field checks | Number |', '| --- | --- |'] + ['| %s | %d |' % (k, v) for k,v in c['field_comparisons'].items()]
    if outside and not c.get('distinct_saved_fields_compared'):
        lines += ['', 'Saved fields compared: %s.' % OUTSIDE]
    else:
        lines += ['', 'Distinct saved fields compared: %d. Multiple expectation bases may produce more than one check per field.' % c.get('distinct_saved_fields_compared', 0)]
    if outside:
        lines += ['', 'Comparison %s: %s' % (OUTSIDE, '; '.join(str(o.get('description', o) if isinstance(o, dict) else o).replace('|', '\\|') for o in outside))]
    if c.get('case_summaries'):
        entry = any(x.get('entered_by') for x in c['case_summaries'])
        lines += ['', '| Attempt | Case | Mode | Reached the form | Where it ended | Save | Case summary |' + (' Entered by |' if entry else ''),
                  '| --- | --- | --- | --- | --- | --- | --- |' + (' --- |' if entry else '')]
        for x in c['case_summaries']:
            lines.append('| %s |' % ' | '.join(str(v).replace('|', '\\|') for v in (
                x['attempt_id'], x['case_id'], x['mode'] or 'not stated',
                {True: 'yes', False: 'no', None: 'not counted'}[x['reached_form']],
                x['ended'] or 'not recorded', x['submission'], x['summary'] or 'none',
                *([{'tester': 'tester', 'assistant_and_tester': 'Assistant and tester'}.get(role(x.get('entered_by')), 'not marked')] if entry else []))))
    if result.get('warnings'):
        lines += ['', 'Evidence gaps: ' + '; '.join(w['warning'] for w in result['warnings'])]
    if c.get('reruns'):
        lines += ['', '| Corrected attempt | Predecessor / finding / change |', '| --- | --- |']
        for link in c['reruns']:
            prior = link['supersedes']
            lines.append('| %s | %s / %s / %s |' % (link['attempt_id'], prior.get('attempt_id', prior.get('deployment_receipt','prior run')), prior['finding_id'], prior['change']))
    if c.get('withdrawn_comparisons'):
        lines += ['', '### History: comparisons withdrawn', '',
                  'Each read a record that is no longer the record of this case. They are not in the counts above.', '',
                  '| Case | Field | Expectation | Earlier result | Comparison |', '| --- | --- | --- | --- | --- |']
        lines += ['| %s |' % ' | '.join(str(v).replace('|', '\\|') for v in (w['case_id'], w['field'], basis_label(w['basis']), w['assessment'], w['source']['file']))
                  for w in c['withdrawn_comparisons']]
    if not result['valid']:
        lines += ['', '**Record problems affecting these claims:** ' +
                  '; '.join(e['error'] for e in result['errors'])]
    return '\n'.join(lines) + '\n'


if __name__ == '__main__':
    if len(sys.argv)>1 and sys.argv[1]=='build':
        p=argparse.ArgumentParser(description='Build report accounting from existing run records')
        p.add_argument('build'); p.add_argument('--run',required=True); p.add_argument('--out',required=True)
        p.add_argument('--sample-comparison'); p.add_argument('--case-inputs'); p.add_argument('--findings'); p.add_argument('--comparison',action='append',default=[])
        p.add_argument('--cases', help='JSON list of every planned case, later variants included: [{"id": "P1"}, {"id": "P1V"}]')
        p.add_argument('--outside-comparison', action='append', default=[],
                       help='a saved-value comparison made outside the package, in a few words; shown as not counted')
        a=p.parse_args(); load=lambda path: json.loads(Path(path).read_text(encoding='utf-8-sig')) if path else None
        def exists_message():
            print(json.dumps({'valid':False,'errors':[{'error':'out_file_exists','file':Path(a.out).name,
                              'next':'%s already exists. Give a new --out name; the earlier counts file is kept.' % Path(a.out).name}]}))
            raise SystemExit(2)
        try:
            data=build_run(a.run,case_inputs=a.case_inputs,cases=load(a.cases),findings=load(a.findings) or (),comparisons=a.comparison,
                           sample_comparison=a.sample_comparison,outside_comparisons=a.outside_comparison)
            from durable_state import write_json
            write_json(a.out,data,exclusive=True)
            result=analyse(data)
        except FileExistsError:
            exists_message()
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print(json.dumps({'valid':False,'errors':[{'error':str(exc),'next':'Check the indicated source and use a fresh --out filename.'}]}))
            raise SystemExit(2)
        print(json.dumps(result,indent=2)); raise SystemExit(0)
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0], epilog=__doc__.split('\n\n', 1)[1],
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('run', type=Path)
    parser.add_argument('--markdown', type=Path)
    args = parser.parse_args()
    result = analyse(json.loads(args.run.read_text(encoding='utf-8-sig')))
    if args.markdown:
        args.markdown.write_text(markdown(result), encoding='utf-8')
    print(json.dumps(result, indent=2))
