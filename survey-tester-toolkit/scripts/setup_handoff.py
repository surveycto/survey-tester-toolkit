"""Local setup receipts and write/restoration journal. No browser or server calls."""
import argparse
import hashlib
from glob import escape as glob_escape
import csv
import json
import os
from pathlib import Path
import re
import sys
import unicodedata
from uuid import uuid4
from urllib.parse import urlsplit, parse_qsl, unquote, urldefrag

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from privacy_scan import identifying_names, redact_link_values
import attempts
import browser_session
import deployment_identity
import paths
import retrieval
from durable_state import sync_directory as sync_dir, write_json as _durable
from setup_exclusivity import locked, no_client_marker, old_marker, SetupBusy

ROUTES = ('browser_assisted', 'user_prepared_link') + (('client_assisted',) if paths.EDITION_INFO.get('direct_server', True) else ())
SOURCES = ('observed', 'user_confirmed', 'inferred', 'unknown')
SETTINGS = ('anonymous_access', 'start_over', 'incomplete_finalization')
ACTIONS = ('deploy', 'dataset', 'publishing', 'update', *SETTINGS)
FORM_ID = re.compile(r'[A-Za-z0-9_-]+\Z')
STOP_GUIDANCE = (
    ("link_not_supplied_yet",
     "The request has no form link yet, so its server origin is unknown too. That is expected before the tester sends the link. Keep this draft; once the link arrives, put it in form_url and its origin (https://<server>.surveycto.com) in target.origin, then run check again."),
    ("authorization_record_required",
     "Record the tester’s approval of this plan in a run-relative file and identify it in authorization. Use check to validate a draft."),
    ("unknown_setup_route unknown_access invalid_client_access client_route_not_selected client_route_not_included use_existing_client_guard submission_setup_not_supported",
     "Choose an included route. For browser submissions use browser-assisted setup or the tester’s collect link."),
    ("invalid_link_control_character unexpected_link_whitespace unexpected_url unexpected_origin target_must_be_origin fixture_requires_loopback wrong_form_link form_url_absent wrong_link_origin form_access_changed",
     "Check the stated server origin and the exact approved form link, including its query. Obtain the correct link before opening the interview."),
    ("invalid_group_id invalid_form_id invalid_group_path deployment_identity_needs_resolution identity_changed_during_execution deployment_readback_unavailable deployment_readback_required wrong_target",
     "Compare the requested form and group with current deployment evidence. Record what was observed or owner-confirmed and use the right target."),
    ("invalid_claim_source claim_needs_value_and_evidence_ref",
     "State observed, user_confirmed, inferred or unknown. For a known value give its private run-relative evidence file."),
    ("invalid_browser_mode invalid_submission_cap invalid_attempt_budget invalid_case_cap invalid_case_scope invalid_dataset_status invalid_case_dataset_dependencies unknown_export_method unknown_write_scope",
     "Correct the named field in the request using the example in setup-handoff.md and recheck the request."),
    ("case_links_need_a_private_request_and_exact_link_hash_for_every_case case_requires_its_approved_private_request different_links_require_approved_scope_case_links parameter_notes_must_be_an_object_of_names_and_text",
     "Check each case’s private request, exact link hash and the explanation keyed by each parameter name."),
    ("write_not_authorized setup_scope_revision_required scope_expansion_needs_new_approval explicit_submission_scope_required case_not_authorized case_not_approved_for_submission submission_budget_is_zero export_requires_submission_scope export_not_authorized",
     "Use an already approved case or action. For a new write or a higher submission budget, record tester approval and revise the plan."),
    ("link_owner_prepares_deployment_before_handoff",
     "Ask the form owner to prepare the link or use the signed-in browser setup route for an approved deployment."),
    ("link_route_export_is_user_operated",
     "Ask the owner for the existing wide CSV download and use supplied-export."),
    ("restoration_owner_required invalid_settings_baseline temporary_setting_needs_baseline browser_setting_needs_readback settings_change_needs_exact_value conditional_write_needs_current_readback conditional_setting_needs_boolean_readback settings_baseline_changed",
     "Read the current setting, record it as true (on) or false (off) with its evidence, and compare it to the authorized change and restoration owner. If Start over is on for logged-in users only, this journal cannot record it: leave it as it is, take it out of the request, and tell the tester that this setting stays in their hands."),
    ("conditional_dataset_needs_name_and_missing_condition conditional_dataset_readback_must_name_dataset_and_availability dataset_scope_resolution_required_for_this_case",
     "Verify readiness of the case’s named dataset. Continue eligible cases while the affected case awaits the dataset."),
    ("named_dataset_write_required",
     "Name the exact destination dataset in the approved change."),
    ("dataset_is_read_only",
     "Use the existing dataset for reads. For writes, approve a destination dataset in the target group."),
    ("submission_reconciliation_required submission_retry_not_permitted submission_budget_exhausted submission_scope_unresolved submission_cannot_be_discarded_after_begin never_began_needs_evidence_and_no_pending_save",
     "Read the existing attempt and export before considering another submission. A possible save consumes its slot until reconciled. Continue independent no-save work."),
    ("unresolved_prior_attempt case_already_completed route_budget_exhausted route_not_authorized authorization_reference_required case_saved_on_other_route",
     "Read the case and mode in the existing ledger, preserve its evidence and select an eligible approved case."),
    ("record_needs_outcome_or_session",
     "Give the interview's outcome in a word with --outcome (end_reached, refusal_observed, stopped_unavailable_control or form_not_reached) and, optionally, your own case summary with --summary; or --session for a recorder folder if you kept one. After a save that observe or phase-export already recorded, nothing more is needed: record only attaches your note."),
    ("record_needs_attempt",
     "Name the attempt with --attempt (the attempt_id that reserve printed). The case has no single attempt still waiting for its outcome."),
    ("attempt_already_recorded",
     "This attempt already has its outcome. Nothing more is needed; read attempts.jsonl to see what was recorded."),
    ("outcome_contradicts_recorded_save",
     "A save was recorded for this attempt, so it reached the form. Choose the outcome that describes where the interview ended."),
    ("summary_note_must_be_inside_run",
     "Save your case summary as a file inside this run folder and pass its path with --summary."),
    ("run_relative_field_map_required case_inputs_required browser_session_required run_current_target_and_ledger_required private_run_directory_required submission_requires_canonical_ledger",
     "Supply the private run folder, case inputs or session requested. Use that run’s attempts.jsonl for submission evidence."),
    ("brief_file_exists brief_folder_not_writable brief_file_unavailable",
     "Give --out a new file name in a folder you can write to, for example browser/P1/brief.json. Nothing was reserved."),
    ("browser_steps_changed invalid_browser_result invalid_browser_outcome result_not_bound_to_reserved_case browser_result_must_be_inside_run",
     "Locate the original session inside this run. Check its case, mode, version, authorization and saved recorder files before attaching its result."),
    ("live_state_override_forbidden isolated_fixture_state_required",
     "For a local rehearsal use an invented target with its own private fixture-state directory. A live plan uses the configured home."),
    ("setup_handoff_not_open",
     "Run setup_handoff.py open REQUEST --run RUN once after approval, in the original run and home folder (add --fixture-state DIR in a local rehearsal), then repeat this command. Only a tester-supplied link opens by itself, on its first reserve."),
    ("update_needs_owned_deployment_and_new_approval update_needs_higher_deployed_version",
     "Read back the form deployed by this run. Approve the corrected copy as an update and name its higher version."),
    ("update_version_readback_differs",
     "Read back the deployed version of the same form and record whether the approved update applied."),
    ("write_already_attempted_or_unresolved write_outcome_unresolved no_pending_write",
     "Read back the earlier operation at its original target and record applied or unchanged. Keep an ambiguous action pending."),
    ("setting_readback_required setting_readback_differs restoration_unresolved confirm_restoration_with_target_readback no_temporary_setting_to_restore owner_setting_requires_tester_confirmation",
     "Check the actual setting against the recorded baseline and record restoration. For a tester-changed link setting the owner may explicitly retain responsibility."),
    ("transfer_needs_tester_confirmation",
     "Record tester confirmation in the new run, then release the previous journal to it with the confirmation file."),
    ("export_version_unverified invalid_export_header invalid_export_row export_contains_unrelated_or_unkeyed_records duplicate_export_parent",
     "Inspect the CSV header, version and candidate keys. Match attributable rows, retain unresolved rows privately and record what remains open."),
    ("repeat_mapping_required invalid_repeat_mapping repeat_join_unverified duplicate_repeat_ordinal repeat_ordinals_incomplete",
     "Identify the repeat file, parent key and instance position in the original export, then repeat the comparison."),
    ("unknown_journal_action",
     "Choose a listed setup command with --help and the request’s original run."),
)


def next_step(reason):
    code, _, detail = reason.partition(':')
    if detail.strip():
        return detail.strip()
    for names, help_text in STOP_GUIDANCE:
        if code in names.split() or code.startswith('wrong_target_') and 'wrong_target' in names.split():
            return help_text
    return 'Inspect the named case, input and recorder evidence in this run before continuing.'


class SetupStop(ValueError):
    pass


def require(ok, reason):
    if not ok:
        raise SetupStop(reason)


def evidence(ref):
    if not isinstance(ref, str) or not ref or re.match(r'^[A-Za-z]:', ref):
        return False
    return (not any(unicodedata.category(c) in ('Cc', 'Cf') for c in ref)
            and not set(ref.replace('\\', '/').split('/')).intersection({'', '.', '..'}))


def claim(value, source, ref=None):
    require(source in SOURCES, 'invalid_claim_source')
    require((value is None and ref is None) if source == 'unknown'
            else value is not None and evidence(ref), 'claim_needs_value_and_evidence_ref')
    return {'value': value, 'source': source, 'evidence': ref}


def checked_claim(item):
    return claim(item.get('value'), item.get('source'), item.get('evidence'))


def origin(url, environment):
    # A draft prepared before the tester sends the link has neither link nor origin yet.
    require(url not in (None, ''), 'link_not_supplied_yet')
    require(isinstance(url, str) and not any(unicodedata.category(c) in ("Cc", "Cf") for c in unquote(url.partition('?')[0])), "invalid_link_control_character")
    require(url == url.strip(), "unexpected_link_whitespace")
    parsed = urlsplit(url)
    require(not (parsed.username or parsed.password), 'unexpected_url')
    if environment == 'invented':
        require(parsed.port and ((parsed.scheme == 'http' and parsed.hostname == '127.0.0.1')
                or (parsed.scheme == 'https' and (parsed.hostname or '').endswith('.test'))),
                'fixture_requires_loopback')
    else:
        require(environment == 'live' and parsed.scheme == 'https' and parsed.port in (None, 443)
                and re.fullmatch(r'[a-z0-9-]+\.surveycto\.com', parsed.hostname or ''), 'unexpected_origin')
    return parsed.scheme + '://' + parsed.hostname.lower() + ((':' + str(parsed.port)) if parsed.port and not (parsed.scheme == 'https' and parsed.port == 443) else '')


def select_route(requested, *, browser_ready, link_ready):
    """Keep explicit selections. An unavailable browser leads to a link offer."""
    require(requested is None or requested in ROUTES, 'unknown_setup_route')
    if requested:
        ready = browser_ready if requested == ROUTES[0] else link_ready if requested == ROUTES[1] else True
        return {'route': requested, 'ready': ready, 'offer': ROUTES[1] if not ready and requested == ROUTES[0] else None}
    if browser_ready:
        return {'route': ROUTES[0], 'ready': True, 'offer': None}
    return {'route': ROUTES[1], 'ready': link_ready, 'offer': ROUTES[1]}


def handoff(request, *, allow_pending=False):
    require(request['route'] in ROUTES, 'unknown_setup_route')
    require(request['access'] in ('authenticated_browser', 'anonymous_link', 'authenticated_client'), 'unknown_access')
    require(request['access'] != 'authenticated_client' or request['route'] == 'client_assisted', 'client_route_not_selected')
    if request['route'] == 'client_assisted':
        require(request['access'] in ('anonymous_link', 'authenticated_client'), 'invalid_client_access')
    authorization = request.get('authorization')
    require(evidence(authorization) and authorization != 'pending' or allow_pending and not authorization, 'authorization_record_required')
    environment = request['environment']
    target = dict(request['target'])
    server_origin = origin(target['origin'], environment)
    target_url = urlsplit(target['origin'])
    require(target_url.path in ('','/') and not target_url.query and not target_url.fragment, 'target_must_be_origin')
    target['origin'] = server_origin
    require(FORM_ID.fullmatch(target['form_id']), 'invalid_form_id')
    group = target.get('group_id')
    if isinstance(group, str) and group.isdecimal():
        target['group_id'] = group = int(group)
    require(group is None or (type(group) is int and group > 0), 'invalid_group_id')
    group_path = target.get('group_path')
    if isinstance(group_path, str):
        target['group_path'] = group_path = [group_path]
    require(group_path is None or (isinstance(group_path, list) and group_path
            and all(isinstance(part, str) and part.strip() for part in group_path)), 'invalid_group_path')
    url = request.get('form_url')
    fragment = ''
    if url is not None or request['route'] != ROUTES[0]:
        require(isinstance(url, str) and bool(url), 'form_url_absent')
        require(origin(url, environment) == server_origin, 'wrong_link_origin')
        url, fragment = urldefrag(url)
        path = unquote(urlsplit(url).path).rstrip('/')
        if request['route'] != 'browser_assisted' or path.lower().startswith('/collect/'):
            require(path.lower() == '/collect/' + target['form_id'].lower(), 'wrong_form_link')

    parameters = parse_qsl(urlsplit(url).query, keep_blank_values=True) if url else []
    notes = request.get('parameter_notes', {})
    require(isinstance(notes, dict), 'parameter_notes_must_be_an_object_of_names_and_text')
    for name, note in notes.items():
        require(note is None or isinstance(note, str), f'parameter_notes[{name}] must be a text explanation or null')
    parameter_notes = {name: notes.get(name) or 'Effect not established.'
                       for name, _ in parameters}

    scope = {'submission_retry': 'never', **request['scope']}
    require(type(scope['submissions']) is int and scope['submissions'] >= 0, 'invalid_submission_cap')
    for key in ('rehearsals', 'submissions'):
        require(type(scope[key]) is int and scope[key] >= 0, 'invalid_case_cap')
    require(isinstance(scope['changes'], dict) and all(a in ACTIONS for a in scope['changes']),
            'unknown_write_scope')
    for key, planned in scope['changes'].items():
        if key in SETTINGS:
            conditional = isinstance(planned, dict) and planned.get('when') in ('on', 'off')
            require(type(planned) is bool or conditional and type(planned.get('value')) is bool,
                    'settings_change_needs_exact_value')
        if key == 'update':
            require(isinstance(planned, dict) and numeric_version(planned.get('version')) is not None,
                    'update_needs_higher_deployed_version')
        if key == 'dataset' and isinstance(planned, dict) and 'when' in planned:
            require(planned['when'] == 'missing' and bool(planned.get('dataset')), 'conditional_dataset_needs_name_and_missing_condition')
    require(type(scope['attempts_per_case']) is int and scope['attempts_per_case'] >= 1, 'invalid_attempt_budget')
    named = scope.get('attempts_for_case', {})
    require(isinstance(named, dict) and isinstance(scope['cases'], list)
            and all(case in scope['cases'] and type(number) is int and number >= 1 for case, number in named.items()),
            'invalid_attempt_budget: attempts_for_case gives a whole number of entries, 1 or more, for cases named in '
            'cases, for example {"P1": 2}. Every other case keeps attempts_per_case.')
    require(isinstance(scope['cases'], list) and len(scope['cases']) == len(set(scope['cases']))
            and all(FORM_ID.fullmatch(case) for case in scope['cases']), 'invalid_case_scope')
    if 'case_links' in scope:
        links = scope['case_links']
        require(request['route'] == 'user_prepared_link' and isinstance(links, dict)
                and set(links) == set(scope['cases']) and all(
                    isinstance(entry, dict) and evidence(entry.get('request'))
                    and isinstance(entry.get('sha256'), str)
                    and re.fullmatch(r'[a-f0-9]{64}', entry['sha256']) for entry in links.values()),
                'case_links_need_a_private_request_and_exact_link_hash_for_every_case')
    if 'submission_cases' in scope:
        selected = scope['submission_cases']
        require(isinstance(selected, list) and all(isinstance(case, str) and case in scope['cases']
                for case in selected) and len(set(selected)) == len(selected)
                and scope.get('submission_retry') == 'never', 'explicit_submission_scope_required')
        if selected:
            require((request['route'] == 'user_prepared_link' and request['access'] in ('anonymous_link', 'authenticated_browser')
                     or request['route'] == 'browser_assisted' and request['access'] == 'authenticated_browser')
                    and scope['submissions'] > 0, 'submission_setup_not_supported')
    if request['route'] == ROUTES[1]:
        require(not set(scope['changes']) - set(SETTINGS), 'link_owner_prepares_deployment_before_handoff')
    require(scope['export'] in ('none', 'console_test_only', 'user_test_only', 'client_filtered'), 'unknown_export_method')
    require(scope['export'] != 'client_filtered' or paths.EDITION_INFO.get('direct_server', True), 'client_route_not_included')
    require(request['route'] != ROUTES[1] or scope['export'] != 'console_test_only', 'link_route_export_is_user_operated')
    require(scope['export'] == 'none' or scope['submissions'] > 0, 'export_requires_submission_scope')
    restoration_owner = 'user' if request['route'] == ROUTES[1] else 'operator'
    require(request.get('restoration_owner', restoration_owner) == restoration_owner,
            'restoration_owner_required')
    baseline = {key: checked_claim(value) for key, value in request.get('settings_baseline', {}).items()}
    require(all(key in SETTINGS and (item['value'] is None or type(item['value']) is bool)
                for key, item in baseline.items()), 'invalid_settings_baseline')
    settings = {key for key in scope['changes'] if key in SETTINGS and type(scope['changes'][key]) is bool}
    require(all(baseline.get(key, {}).get('source') in ('observed', 'user_confirmed') for key in settings),
            'temporary_setting_needs_baseline')
    if request['route'] == ROUTES[0]:
        require(all(baseline[key]['source'] == 'observed' for key in settings), 'browser_setting_needs_readback')
    datasets = {key: checked_claim(value) for key, value in request.get('datasets', {}).items()}
    require(all(item['value'] in ('ready', 'missing', 'scope_revision_required', 'ready_for_read', None)
                for item in datasets.values()), 'invalid_dataset_status')
    for key, item in request.get('datasets', {}).items():
        kind = item.get('kind', item.get('discriminator'))
        if kind is not None:
            require(kind in ('DATA', 'CASES', 'ENUMERATORS'), 'invalid_dataset_status')
            datasets[key]['kind'] = kind
    identity = request.get('identity', {})
    claims = {key: checked_claim(identity.get(key, {'source':'unknown'}))
              for key in ('origin','form_id','group_id','prepared_version','deployed_version','group_path')}
    for key in ('origin','form_id','group_id','group_path'):
        item = claims[key]
        if item['source'] == 'unknown' or target.get(key) is None:
            continue
        value = item['value']
        if key == 'origin':
            parsed_claim = urlsplit(value)
            require(parsed_claim.path in ('','/') and not parsed_claim.query and not parsed_claim.fragment, 'target_must_be_origin')
            value = origin(value, environment)
        elif key == 'group_id' and isinstance(value, str) and value.isdecimal():
            value = int(value)
        elif key == 'group_path' and isinstance(value, str):
            value = [value]
        desired = target[key]
        if key == 'form_id':
            value, desired = str(value).casefold(), desired.casefold()
        require(value == desired, f'wrong_target_{key}: requested {desired!r}, observed {value!r}; check the intended target')
    acceptable = ('observed', 'user_confirmed') if request['route'] == ROUTES[1] else ('observed',)
    needed = ['origin', 'form_id']
    version = deployment_identity.normalise_version(claims['deployed_version']['value'])
    prepared = deployment_identity.normalise_version(claims['prepared_version']['value'])
    if request['route'] != 'user_prepared_link':
        needed.extend(k for k in ('group_id','group_path') if target.get(k) is not None)
        if prepared is not None or version is not None:
            needed.append('deployed_version')
    missing = [key for key in needed if claims[key]['source'] not in acceptable]
    status = 'identity_pending'
    if not missing:
        status = 'observed' if all(claims[key]['source'] == 'observed' for key in needed) else 'user_confirmed'
    unresolved = [key for key, item in datasets.items() if item['value'] not in ('ready', 'ready_for_read') or item['source'] not in acceptable]
    case_dependencies = request.get('case_dependencies', {})
    require(isinstance(case_dependencies, dict) and all(case in scope['cases'] and isinstance(names, list) and all(name in datasets for name in names) for case,names in case_dependencies.items()), 'invalid_case_dataset_dependencies')
    if request.get('field_map'): require(evidence(request['field_map']), 'run_relative_field_map_required')
    return {'format': 'sfc-setup-handoff/1', 'environment': environment,
            'link_fragment': fragment, 'encrypted': bool(request.get('encrypted') or request.get('public_key')),
            'case_dependencies': case_dependencies, 'field_map': request.get('field_map'),
            'route': request['route'], 'target': target, 'identity': claims, 'form_url': url, 'parameter_notes': parameter_notes,
            'identifying_parameters': identifying_names(parameters, request.get('identifying_parameters', [])),
            'access': request['access'], 'authorization': authorization or 'pending', 'scope': scope,
            'settings_baseline': baseline, 'restoration_owner': restoration_owner,
            'datasets': datasets, 'unresolved_prerequisites': unresolved,
            'status': status, 'missing_identity': missing, 'bound_version': version if not missing else None,
            'version_warning': bool(prepared and version and prepared != version),
            'browser_assisted_live_status': 'live-unverified'}


def check_stable(receipt, current):
    """Re-check projected claims before and after each case, without upgrading their sources."""
    require(receipt['status'] in ('observed', 'user_confirmed'), 'deployment_identity_needs_resolution')
    require(current['status'] in ('observed', 'user_confirmed'), 'deployment_identity_needs_resolution')
    require(receipt['target'] == current['target'], 'identity_changed_during_execution')
    # A redeployed version is bound to each new attempt when it is reserved.
    require(all(current['identity'][key]['source'] == 'observed'
                for key in receipt['identity'] if key not in ('deployed_version', 'prepared_version')
                if receipt['identity'][key]['source'] == 'observed'), 'deployment_readback_unavailable')


def submission_setup_supported(receipt):
    """Link identity may be owner-confirmed; the approved case/budget rules remain shared."""
    return (receipt['route'] == 'user_prepared_link'
            and receipt['access'] in ('anonymous_link', 'authenticated_browser')
            and receipt['status'] in ('observed', 'user_confirmed')
            or receipt['route'] == 'browser_assisted' and receipt['access'] == 'authenticated_browser'
            and receipt['status'] == 'observed')


def exact_link_hash(receipt):
    value = receipt['form_url'] + ('#' + receipt['link_fragment'] if receipt.get('link_fragment') else '')
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def case_resources(receipt, current, run, case_id):
    unresolved = set(current['unresolved_prerequisites'])
    dependencies = receipt.get('case_dependencies', {})
    case_needs = set(dependencies.get(case_id, []))
    plan_path = run / 'plan' / 'plan-data.json'
    plan = json.loads(plan_path.read_text(encoding='utf-8-sig')) if plan_path.is_file() else {}
    assessment = next((entry for entry in plan.get('assessments', []) if entry.get('case_id') == case_id), {})
    lookup_sources = {item['dataset'] for item in assessment.get('dataset_dependencies', []) if item.get('dataset')}
    enum_lookup = any(item.get('kind') == 'ENUMERATORS' for item in assessment.get('dataset_dependencies', []))
    notes = []
    if case_id not in dependencies:
        case_needs.update(lookup_sources)
        if enum_lookup:
            enumerators = {name for name, item in receipt['datasets'].items() if item.get('kind') == 'ENUMERATORS'}
            case_needs.update(enumerators)
            if not enumerators:
                notes.append({'code': 'dataset_dependency_unknown',
                              'message': 'The required enumerator dataset was not identified. Record what the page offers.'})
        if not assessment:
            notes.append({'code': 'dataset_dependency_unknown',
                          'message': 'This case has no dependency assessment. Record any lookup or choices shown on the page.'})
    if receipt['route'] == 'user_prepared_link':
        local = {item['name'] for item in plan.get('workbook', {}).get('attachment_inventory', [])
                 if item.get('present_in_folder')}
        for name in sorted(case_needs):
            filename = name if name.lower().endswith('.csv') else name + '.csv'
            found = filename in local or (Path(filename).name == filename and any(
                path.is_file() and path.resolve().is_relative_to(run.resolve())
                for path in run.rglob(glob_escape(filename))))
            if found:
                unresolved.discard(name)
                notes.append({'code': 'tester_lookup_attachment', 'file': filename,
                              'message': 'The lookup CSV was supplied. Record whether the deployed page loads its choices or values.'})
    require(not unresolved.intersection(case_needs), 'dataset_scope_resolution_required_for_this_case')
    return notes


# An interview that stopped part-way at a control the browser could not use was not entered to its end.
STOPPED_PART_WAY = ('stopped_unavailable_control', 'stopped_ambiguous_control', 'browser_coverage_limit')


def entered_to_its_end(attempt):
    return (attempt.get('submission') in ('confirmed', 'arrived', 'reported')
            or attempt['outcome'] == 'completed' and attempt.get('stage') not in STOPPED_PART_WAY)


def entries_approved(scope, case_id):
    """The number of entries the tester approved for this case: its own number when the plan names one."""
    return scope.get('attempts_for_case', {}).get(case_id, scope['attempts_per_case'])


EVERY_CASE_LINE = 'Approved total entries for every case: %d'


def total_for_every_case(record):
    """The totals an approval record gives for every case, each on a line of its own. The record may hold the date and
    the tester's own words as well. The wording of a sentence is never read to decide what the tester approved."""
    return {int(line[1]) for line in re.finditer(
        r'(?im)^[ \t]*Approved total entries for every case:[ \t]*([1-9][0-9]*)[ \t]*\.?[ \t]*\r?$', record)}


def not_entered_already(receipt, ledger, case_id):
    """A case entered to its end, or saved, is entered again only when the tester approved another entry for it.
    A reservation with no recorded result yet counts against the case as well (v0.4.20)."""
    allowed = entries_approved(receipt['scope'], case_id)
    mine = [a for a in ledger.attempts().values() if a['case_id'] == case_id and a['route'] == 'browser']
    entered = sum(entered_to_its_end(a) for a in mine)
    words = (allowed, 'entry' if allowed == 1 else 'entries')
    require(entered < allowed,
            'case_already_completed: Case %s was already entered%s, and the approved plan allows %d %s for it. '
            'Nothing was reserved. The tester can approve another entry for this case: ask them, record their decision in '
            'a new file that names case %s, point authorization to it, set "attempts_for_case": {"%s": %d} in scope and '
            'raise rehearsals or submissions by one, run setup_handoff.py revise REQUEST --run RUN, then reserve again.'
            % (case_id, '' if entered == 1 else ' %d times' % entered, *words, case_id, case_id, allowed + 1))
    still_open = [a['attempt_id'] for a in mine if a['outcome'] == 'unknown' and not entered_to_its_end(a)]
    require(entered + len(still_open) < allowed,
            'unresolved_prior_attempt: A reservation for case %s is still open (%s), and the approved plan allows %d %s '
            'for it. Nothing was reserved. Record what happened to it first, with setup_handoff.py record REQUEST --run '
            'RUN --current CURRENT --ledger RUN/attempts.jsonl --attempt ID and one of: --outcome form_not_reached if it '
            'was never begun, --outcome stopped_unavailable_control if it stopped part-way, --outcome end_reached if it '
            'reached the end. After never begun or stopped part-way the case can be reserved again.'
            % (case_id, ', '.join(still_open), *words))


def reserve(receipt, current, ledger, *, case_id, case_inputs, mode, allowed_navigation=None, endpoint='end_screen',
            request_path=None, approved_scope=None, single_link=None):
    check_stable(receipt, current)
    require(current['access'] == receipt['access'] and
            (not receipt['form_url'] or current['form_url'] == receipt['form_url']), 'form_access_changed')
    require(case_id in receipt['scope']['cases'], 'case_not_authorized')
    if receipt['route'] == 'user_prepared_link':
        scope = receipt['scope'] if approved_scope is None else approved_scope
        mapped = scope.get('case_links', {}).get(case_id)
        if mapped:
            require(mapped['sha256'] == exact_link_hash(receipt) and request_path is not None
                    and (ledger.path.parent / mapped['request']).resolve() == Path(request_path).resolve(),
                    'case_requires_its_approved_private_request')
        else:
            prior_links = {a['setup_link']['sha256'] for a in ledger.attempts().values() if a.get('setup_link')}
            if single_link:
                prior_links = {single_link}
            require(not prior_links or prior_links == {exact_link_hash(receipt)},
                    'different_links_require_approved_scope_case_links')
    resource_notes = case_resources(receipt, current, ledger.path.parent, case_id)
    if mode == 'submission':
        scope = receipt['scope']
        require(submission_setup_supported(receipt), 'submission_setup_not_supported')
        require(case_id in scope.get('submission_cases', []), 'case_not_approved_for_submission')
        require(scope['submissions'] > 0, 'submission_budget_is_zero')
        rows = ledger.attempts()
        require(no_unaccounted_submit(ledger.path.parent, rows), 'submission_reconciliation_required')
        history = list(rows.values())
        save_states = ('confirmed', 'arrived', 'reported', 'uncertain', 'requested_unconfirmed')
        require(not any(a['mode'] == 'rehearsal' and a['case_id'] == case_id
                        and a.get('submission') in save_states for a in history),
                'submission_retry_not_permitted')
        reserved = [a for a in history if a['mode'] == 'submission' or a.get('submission') in save_states]
        blocking = ('uncertain',) if receipt['route'] == 'user_prepared_link' else ('uncertain', 'reported')
        require(not any(a.get('submission') in blocking or a['outcome'] == 'uncertain_submission'
                        or a['route'] != 'browser' and a['outcome'] == 'unknown' for a in reserved), 'submission_reconciliation_required')
        prior = [a for a in reserved if a['case_id'] == case_id]
        generated = (Path(case_inputs).parent.parent / 'sample-manifest.json').is_file() or scope.get('generated_sample')
        retry = len(prior) == 1 and not generated and (
            prior[0].get('submission') == 'refused' or attempts.no_save_attempt(prior[0]))
        require(not prior or retry, 'submission_retry_not_permitted')
        not_entered_already(receipt, ledger, case_id)
        allocated = sum(a.get('submission') in save_states
                        or (a['outcome'] == 'unknown' and a.get('submission', 'none') == 'none')
                        for a in reserved)
        require(allocated < scope['submissions'], 'submission_budget_exhausted')
    else:
        require(mode == 'rehearsal', 'invalid_browser_mode')
        not_entered_already(receipt, ledger, case_id)
        # The approved number is the tester's own decision; a retry counts inside it. Only a reservation
        # recorded as never begun did not use it.
        used = sum(a['mode'] == 'rehearsal' and a.get('stage') != 'never_began'
                   for a in ledger.attempts().values() if a['route'] == 'browser')
        approved = receipt['scope']['rehearsals']
        require(used < approved, 'rehearsal_total_reached: The approved plan allows %d no-save rehearsal%s and %d %s used. '
                'Nothing was reserved. The tester can approve more: record their decision in a new file, point '
                'authorization to it, run setup_handoff.py revise REQUEST --run RUN, then reserve again.'
                % (approved, '' if approved == 1 else 's', used, 'is' if used == 1 else 'are'))

    kwargs = dict(origin=receipt['environment'], target={**current['target'], 'version': current['bound_version']},
                  mode=mode, allowed_navigation=allowed_navigation, endpoint=endpoint)
    field_map = None
    if receipt.get('field_map'):
        path = (ledger.path.parent / receipt['field_map']).resolve(strict=True)
        require(path.is_relative_to(ledger.path.parent.resolve()), 'run_relative_field_map_required')
        field_map = json.loads(path.read_text(encoding='utf-8-sig'))
    brief = browser_session.brief_from_csv(case_inputs, case_id, 'preflight', receipt['form_url'], field_map=field_map, **kwargs)
    if brief['finalization_note_inventory']['source'] == 'neither':
        del brief['finalization_note_inventory']
    link_record = None
    if receipt['form_url']:
        url = receipt['form_url']
        link_hash = exact_link_hash(receipt)
        link_record = {'sha256': link_hash, 'parameter_names': sorted(receipt['parameter_notes'])}
        # Preserve the private input for masking and later attribution even when
        # the request came from another directory or is subsequently replaced.
        folder = ledger.path.parent / 'browser-private' / 'setup-links'
        folder.mkdir(parents=True, mode=0o700, exist_ok=True)
        _durable(folder / (link_hash + '.json'), {'form_url': url, 'identifying_parameters': receipt.get('identifying_parameters', [])})
    attempt_id = ledger.reserve(case_id, 'browser', mode, authorization=receipt['authorization'],
                                deployed_version=current['bound_version'], target=kwargs['target'], setup_link=link_record,
                                case_inputs_sha256=hashlib.sha256(Path(case_inputs).read_bytes()).hexdigest())
    brief['attempt_id'] = attempt_id
    if resource_notes:
        brief['resource_notes'] = resource_notes
        ledger._append({'event': 'resources', 'attempt_id': attempt_id, 'resource_notes': resource_notes})
    if mode == 'submission':
        brief['endpoint'] = 'submission_confirmation'
        brief['submission_authorization'] = receipt['authorization']
        if prior and prior[0].get('submission') == 'refused':
            # Reported, not blocked: the session and the tester decide. The reason is that a save cannot be undone.
            brief['after_refused_save_note'] = (
                'This case already had one save that the form refused. The tester approved a number of saves '
                'on their server, so pressing Save again for this case needs their word first.')
    return brief


def open_for_record(attempt):
    """An attempt still waiting for its outcome, or a save that observe or phase-export already settled."""
    return not attempt.get('stage') and (attempt['outcome'] == 'unknown'
                                         or attempt.get('submission') in ('confirmed', 'refused'))


# How an interview ended, in a word, and whether the form was reached.
NOTE_OUTCOMES = {'end_reached': True, 'refusal_observed': True, 'stopped_unavailable_control': True,
                 'form_not_reached': False}


def reopen_doubtful(ledger, attempt):
    """The tester's mark reopens a record chosen by time. Evidence attributes it again later."""
    aid = attempt['attempt_id']
    if attempts.doubtful_match(ledger.attempts()[aid]):
        ledger.withdraw_inferred(aid, 'save_moment_not_established')
    return ledger.attempts()[aid]


def entry_result(attempt, entered_by):
    """What record reports about who entered the case, and a record matched before that was known."""
    row = {**attempt, **({'entered_by': entered_by} if entered_by else {})}
    result = {'entered_by': row['entered_by']} if row.get('entered_by') else {}
    if row.get('submission_stage') == 'match_withdrawn':
        result['attribution'] = 'save_moment_not_established'
    return result


def record_from_notes(receipt, ledger, run, *, outcome, attempt_id=None, case_id=None, summary=None,
                      discard=None, approved_refs=None, entered_by=None):
    """Record a reserved attempt's outcome from the session's own notes. No recorder folder is needed.

    The save state recorded by begin, observe and phase-export is kept as it is: a note never
    settles an uncertain save.
    """
    require(outcome is None or outcome in NOTE_OUTCOMES, 'invalid_browser_outcome')
    rows = ledger.attempts()
    if attempt_id is None:
        mine = [a for a in rows.values() if a['case_id'] == case_id and a['route'] == 'browser' and open_for_record(a)]
        require(len(mine) == 1, 'record_needs_attempt')
        attempt = mine[0]
    else:
        attempt = rows.get(attempt_id)
    approved_refs = {receipt['authorization']} if approved_refs is None else approved_refs
    require(attempt and attempt['route'] == 'browser' and (case_id is None or attempt['case_id'] == case_id)
            and attempt['authorization'] in approved_refs
            and {k: v for k, v in (attempt.get('target') or {}).items() if k != 'version'} == receipt['target'],
            'result_not_bound_to_reserved_case')
    marks_only = bool(entered_by and outcome is None and summary is None and discard is None)
    require(open_for_record(attempt) or marks_only, 'attempt_already_recorded')
    if outcome is None:
        # observe or phase-export already settled this save; a note is optional.
        require(attempt.get('submission') in ('confirmed', 'refused') or marks_only and not open_for_record(attempt),
                'record_needs_outcome_or_session')
        if entered_by:
            ledger.entry_event(attempt['attempt_id'], entered_by)
            attempt = reopen_doubtful(ledger, attempt)
        if attempt.get('submission_stage') == 'match_withdrawn':
            return {'attempt_id': attempt['attempt_id'], 'status': 'attribution_reopened',
                    'submission': attempt['submission'], **entry_result(attempt, entered_by),
                    'note': 'The record was chosen by time and the tester pressed Save. It stays in the history; '
                            'attribute the save by its key or other direct evidence and rerun phase-export.'}
        return {'attempt_id': attempt['attempt_id'], 'status': 'nothing_more_needed',
                'submission': attempt.get('submission', 'none'), **entry_result(attempt, entered_by),
                'note': 'The save is already recorded. To attach your case summary, add --outcome and --summary.'}
    note = None
    if summary is not None:
        root = Path(run).resolve()
        path = Path(summary) if Path(summary).is_absolute() else root / summary
        path = path.resolve()
        require(path.is_relative_to(root) and path.is_file(), 'summary_note_must_be_inside_run')
        note = path.relative_to(root).as_posix()
    if entered_by and attempts.doubtful_match({**attempt, 'entered_by': entered_by}):
        ledger.entry_event(attempt['attempt_id'], entered_by)
        attempt = reopen_doubtful(ledger, attempt)
    reached = NOTE_OUTCOMES[outcome]
    submission = attempt.get('submission', 'none')
    if submission != 'none':
        # Save was pressed inside the form.
        require(reached, 'outcome_contradicts_recorded_save')
    status = 'completed' if reached else 'failed_before_form'
    if attempt['mode'] == 'submission' or submission != 'none':
        if submission == 'uncertain' or attempt['outcome'] == 'uncertain_submission':
            status = 'uncertain_submission'
        elif submission in ('confirmed', 'reported', 'arrived'):
            status = 'completed'
        else:
            status = 'failed' if reached else 'failed_before_form'
    evidence = [*attempt.get('evidence', []), *([note] if note else [])]
    ledger.record(attempt['attempt_id'], status, evidence=evidence, reached_form=reached, submission=submission,
                  stage=outcome, discard=(discard or 'unknown') if submission == 'none' and reached else None,
                  instance_id=attempt.get('instance_id'), session='opened' if reached else None, summary=note, entered_by=entered_by)
    return {'attempt_id': attempt['attempt_id'], 'status': status, 'outcome': outcome, 'reached_form': reached,
            'submission': submission, 'summary': note, **entry_result(attempt, entered_by),
            'note': 'Recorded from the session\'s own notes. The save state is unchanged.'}


def record_case(receipt, ledger, session, run, *, approved_refs=None, entered_by=None):
    """Transfer the shared recorder result to the attempt ledger without inferring saved data."""
    folder = session.folder.resolve()
    require(folder.is_relative_to(Path(run).resolve()), 'browser_result_must_be_inside_run')
    brief = session.brief()
    result = json.loads(session.result_path.read_text(encoding='utf-8-sig'))
    attempt_id = brief['attempt_id']
    attempt = ledger.attempts().get(attempt_id)
    approved_refs = {receipt['authorization']} if approved_refs is None else approved_refs
    require(attempt and (open_for_record(attempt) or
                         attempt.get('submission_stage') == 'matched_export' and not attempt.get('stage'))
            and attempt['route'] == 'browser'
            and attempt['case_id'] == brief['case_id'] and attempt['mode'] == brief['mode']
            and attempt['authorization'] in approved_refs
            and attempt.get('deployed_version') == brief['target'].get('version')
            and brief['form_url'] == receipt['form_url'] and brief['origin'] == receipt['environment']
            and brief['target'] == {**receipt['target'], 'version': attempt.get('deployed_version')},
            'result_not_bound_to_reserved_case')
    require(result.get('format') == browser_session.RESULT_FORMAT and result.get('attempt_id') == attempt_id
            and result.get('case_id') == brief['case_id'] and (result.get('submitted') is False or (result.get('submitted') is True and brief['mode'] == 'submission'
                 and attempt.get('submission') in ('reported', 'arrived', 'confirmed', 'uncertain', 'refused')))
            and result.get('brief_sha256') == session.meta()['brief_sha256'],
            'invalid_browser_result')
    steps = session.steps()
    require(result.get('steps_sha256') == (browser_session._sha(session.steps_path)
                                         if session.steps_path.exists() else None), 'browser_steps_changed')
    outcome = result.get('outcome')
    require(outcome in browser_session.OUTCOMES, 'invalid_browser_outcome')
    reached = True if outcome in ('end_reached', 'stopped_at_endpoint', 'refusal_observed', 'stopped_unavailable_control', 'browser_coverage_limit') or any(
        step['action'] in ('answer', 'leave_blank', 'leave_default', 'choice_missing', 'unconfirmed') for step in steps) else None
    # Opening evidence and browser closure are separate from server-side discard.
    disposition_path = session.folder / 'disposition.jsonl'
    disposition = [json.loads(line) for line in disposition_path.read_text(encoding='utf-8-sig').splitlines()] if disposition_path.exists() else []
    discard = 'start_over_used' if any(step['action'] == 'start_over' for step in steps + disposition) else 'not_requested'
    status = 'completed' if outcome in browser_session.OK_OUTCOMES and reached else (
        'failed' if reached else 'uncertain_opening')
    evidence_path = session.result_path.resolve().relative_to(Path(run).resolve()).as_posix()
    if entered_by and attempts.doubtful_match({**attempt, 'entered_by': entered_by}):
        ledger.entry_event(attempt_id, entered_by)
        attempt = reopen_doubtful(ledger, attempt)
    submission = attempt.get('submission', 'none')
    submit = next((step for step in steps if step['action'] == 'submit'), None)
    if submit is not None and submission == 'none':
        ledger.submission_event(attempt_id, 'uncertain', submission_stage='recovered_intent',
                                recorded_after_the_fact=True,
                                accidental_rehearsal_save=brief['mode'] == 'rehearsal',
                                evidence=[*attempt.get('evidence', []), evidence_path])
        submission = 'uncertain'
        reached = True
    if brief['mode'] == 'submission' or submission != 'none':
        started = attempt.get('submission_started_at')
        submit_step = submit['n'] if submit else None
        require(not any(s['action'] == 'start_over' and
                        (s['n'] > submit_step if submit_step is not None else started and s.get('time', '') >= started)
                        for s in steps), 'submission_cannot_be_discarded_after_begin')
        if submission == 'uncertain':
            status = 'uncertain_submission'
        elif submission in ('confirmed', 'reported', 'arrived'):
            status = 'completed'
        else:
            status = 'failed' if reached else 'failed_before_form'
    ledger.record(attempt_id, status, evidence=[*attempt.get('evidence', []), evidence_path],
                  reached_form=reached, submission=submission,
                  stage=outcome, discard=discard if submission == 'none' else None,
                  instance_id=attempt.get('instance_id'), entered_by=entered_by)
    return {'attempt_id': attempt_id, 'status': status, 'recorder_outcome': outcome,
            'evidence': evidence_path, 'disposition': 'unverified', **entry_result(attempt, entered_by)}



def report_markdown(receipt, restoration=None):
    label = {'observed': 'directly observed', 'user_confirmed': 'confirmed by the form owner',
             'identity_pending': 'pending identity evidence'}[receipt['status']]
    route = {'browser_assisted': 'Browser-assisted setup', 'user_prepared_link': 'User-prepared link',
             'client_assisted': 'Client-assisted setup'}[receipt['route']]
    lines = ['## Test setup', '', f'{route}. Deployment identity was {label}.']
    # The intact link belongs to the private receipt. Report only named effects.
    links = [receipt['form_url']] if receipt.get('form_url') else []
    for name, note in receipt.get('parameter_notes', {}).items():
        line = redact_link_values(str(note), links, {link: receipt.get('identifying_parameters', []) for link in links})
        if '://' in line:
            line = 'See the private setup record for the established effect.'
        public_name = name if re.fullmatch(r'[\w.-]+', name) else 'link parameter'
        lines.append(f'{public_name}: {line}')
    if receipt['environment'] == 'invented':
        lines += ['SIMULATED local fixture.']
    if receipt['route'] == ROUTES[0] and receipt['environment'] == 'invented':
        lines += ['Offline-demonstrated. The real SurveyCTO console workflow not yet verified.']
    if receipt['bound_version']:
        lines += [f"Results refer to deployed version {receipt['bound_version']} ({label})."]
    if not receipt['bound_version']:
        lines.append('The deployed version was unknown at setup.')
    if receipt['version_warning']:
        prepared = receipt['identity']['prepared_version']['value']
        lines += [f"The prepared copy was version {prepared}."]
    if receipt['bound_version'] and receipt['identity']['deployed_version']['source'] == 'user_confirmed':
        lines += ['The form owner supplied the deployed version. Independent version read-back remains pending.']
    if receipt['missing_identity']:
        lines += ['Identity evidence still needed for ' + ', '.join(receipt['missing_identity']) + '.']
    for key, item in receipt['settings_baseline'].items():
        lines += [f"{key.replace('_', ' ').capitalize()} baseline was {item['value']} "
                  f"({item['source'].replace('_', ' ')})."]
    if restoration:
        states = ', '.join(f"{key.replace('_', ' ')} ({value['source'].replace('_', ' ')})"
                           for key, value in restoration.items())
        lines += [f'Restoration evidence for {states}.']
    if receipt['unresolved_prerequisites']:
        lines += ['Dataset readiness pending.']
    if receipt['scope']['export'] == 'none':
        lines += ['Browser cases had no saved-value check in scope.']
    return '\n'.join(lines) + '\n'


def state_root(receipt, fixture_root=None):
    if receipt['environment'] == 'invented':
        require(fixture_root is not None, 'isolated_fixture_state_required')
        return Path(fixture_root)
    require(fixture_root is None, 'live_state_override_forbidden')
    server = urlsplit(receipt['target']['origin']).hostname.split('.')[0]
    return paths.state_root(server, 1).parent


def read_only_datasets(receipt):
    return {name.casefold() for name, item in receipt['datasets'].items() if item['value'] == 'ready_for_read'}


def numeric_version(value):
    text = deployment_identity.normalise_version(value)
    return int(text) if text and re.fullmatch(r'[0-9]+', text) else None


def latest_deployed_version(writes):
    update = writes.get('update', {})
    for item in [update, *reversed(update.get('previous', [])), writes.get('deploy', {})]:
        if item.get('state') == 'applied':
            return item.get('version')
    return None


def approval_bytes(run, ref):
    if not evidence(ref):
        return None
    path = (Path(run) / ref).resolve()
    if path.is_relative_to(Path(run).resolve()) and path.is_file():
        return path.read_bytes()
    return None


def approval_digest(run, ref):
    record = approval_bytes(run, ref)
    return hashlib.sha256(record).hexdigest() if record is not None else None


def approval_references(state):
    return {state['authorization'], *(entry['authorization'] for entry in state.get('revisions', [])),
            *state.get('approvals', {})}


def export_was_approved(state):
    return any(scope.get('export', 'none') != 'none' for scope in
               [state['scope'], *(rev['prior_scope'] for rev in state.get('revisions', []))])


def sessions_for_attempts(run, attempt_ids):
    if not attempt_ids:
        return
    for brief_path in Path(run).rglob('brief.json'):
        try:
            brief = json.loads(brief_path.read_text(encoding='utf-8-sig'))
        except (OSError, ValueError):
            continue
        if (isinstance(brief, dict) and brief.get('attempt_id') in attempt_ids
                and (brief_path.parent / 'session.json').is_file()):
            session = browser_session.Session(brief_path.parent)
            session.brief()
            yield session


def session_has_answer_or_save(run, attempt_id):
    interactions = {'answer', 'leave_blank', 'leave_default', 'choice_missing', 'unconfirmed', 'submit'}
    return any(step.get('action') in interactions
               for session in sessions_for_attempts(run, {attempt_id}) for step in session.steps())


def no_unaccounted_submit(run, rows):
    unsubmitted = {aid for aid, row in rows.items()
                   if row['route'] == 'browser' and row.get('submission', 'none') == 'none'}
    return not any(step.get('action') == 'submit'
                   for session in sessions_for_attempts(run, unsubmitted) for step in session.steps())


def record_approved_table(receipt, run, case_inputs=None):
    """Keep the table at approval, once for each approval record; reopening cannot re-approve edited bytes."""
    source = Path(case_inputs) if case_inputs else Path(run) / 'cases' / 'case-inputs.csv'
    path = Path(run) / 'setup' / 'case-table-approvals.json'
    records = json.loads(path.read_text(encoding='utf-8')) if path.is_file() else []
    ref = receipt['authorization']
    if any(r['authorization'] == ref for r in records) or not source.is_file():
        return
    records.append({'authorization': ref, 'cases': receipt['scope']['cases'],
                    'sha256': hashlib.sha256(source.read_bytes()).hexdigest()})
    path.parent.mkdir(parents=True, exist_ok=True)
    _durable(path, records)


def journal(receipt, run, command, *, action=None, result=None, fixture_root=None, on_ready=None, case_inputs=None):
    """Durable before possible mutation; uncertain writes keep the same target blocked."""
    root = state_root(receipt, fixture_root)
    form_id = receipt['target']['form_id']
    marker = no_client_marker(root, form_id)
    owner = str(Path(run).resolve())
    require(Path(owner).is_dir(), 'private_run_directory_required')
    require(receipt['route'] != 'client_assisted', 'use_existing_client_guard')
    root_receipt = Path(owner) / 'browser-private' / 'setup-journal-home.json'
    with locked(root):
        private = root_receipt.parent
        private.mkdir(parents=True, mode=0o700, exist_ok=True)
        closure_path = private / 'setup-closures' / (marker.name.lstrip('.') + '.json')
        id_file = private / 'run-id.json'
        if not id_file.is_file():
            try:
                _durable(id_file, {'id': str(uuid4())}, exclusive=True)
            except FileExistsError:
                pass
        run_id = json.loads(id_file.read_text(encoding='utf-8-sig'))['id']
        if command == 'recover-restoration':
            from setup_exclusivity import target_markers
            recorded = []
            item = checked_claim(result or {})
            require(item['source'] in ('observed', 'user_confirmed') and item['value'] == 'restored'
                    and (Path(owner)/item['evidence']).is_file(), 'confirm_restoration_with_target_readback')
            for stale in target_markers(root, form_id):
                state = json.loads(stale.read_text(encoding='utf-8-sig'))
                import socket
                if state.get('host') == socket.gethostname() and type(state.get('pid')) is int:
                    try: os.kill(state['pid'], 0)
                    except ProcessLookupError: pass
                    else: raise SetupStop(f'window_still_running: {stale}; finish the active window first')
                # Preserve each receipt privately before releasing the exact form.
                _durable(private / ('restored-' + stale.name[1:]), {'marker': str(stale), 'before': state, 'evidence': item})
                stale.unlink()
                sync_dir(stale.parent)
                recorded.append(str(stale))
            return {'status': 'restoration_recorded', 'markers': recorded}
        exists = marker.is_file()
        if command in ('open', 'release') and not exists:
            previous_home = {}
            if root_receipt.is_file():
                previous_home = json.loads(root_receipt.read_text(encoding='utf-8-sig'))
                require(previous_home.get('form_id') != form_id or previous_home.get('root') == str(root.resolve()),
                        'setup_handoff_not_open: use the home folder recorded when this journal was opened')
            prior = old_marker(root, form_id)
            require(not prior, f'blocked_client_restoration: {prior}; read the current settings and record their restoration')
            require(command == 'open', f'no_journal_to_release: {marker}; open the new run')
            state = {'owner': owner, 'run_id': run_id, 'route': receipt['route'], 'target': receipt['target'],
                     'authorization': receipt['authorization'], 'scope': receipt['scope'], 'writes': {},
                     'settings_baseline': receipt['settings_baseline']}
            state['read_only_datasets'] = sorted(read_only_datasets(receipt))
            state['access'] = receipt['access']
            state['form_url_sha256'] = exact_link_hash(receipt) if receipt['form_url'] else None
            state['approvals'] = {receipt['authorization']: approval_digest(owner, receipt['authorization'])}
            if receipt['route'] == 'user_prepared_link' and 'case_links' not in receipt['scope']:
                state['single_link_sha256'] = exact_link_hash(receipt)
            closure = closure_path if closure_path.is_file() else private / 'setup-closure.json'
            if closure.is_file():
                previous = json.loads(closure.read_text(encoding='utf-8-sig'))
                saved = previous.get('journal')
                if saved and saved['run_id'] == run_id and saved['target'] == receipt['target']:
                    require(saved['route'] == receipt['route'], 'setup_scope_revision_required')
                    state = {**saved, 'owner': owner}
                elif not saved and previous_home.get('form_id') == form_id:
                    state['writes'] = previous.get('writes', {})
        else:
            if not marker.is_file() and root_receipt.is_file():
                opened = json.loads(root_receipt.read_text(encoding='utf-8-sig'))
                require(opened.get('form_id') != form_id or opened.get('root') == str(root.resolve()),
                        'setup_handoff_not_open: the home folder differs from the one used to open the journal; use the original home folder')
            require(marker.is_file(), 'setup_handoff_not_open')
            state = json.loads(marker.read_text(encoding='utf-8-sig'))
            same = state.get('run_id', run_id if state['owner'] == owner else None) == run_id
            same_target = state['route'] == receipt['route'] and state['target'] == receipt['target']
            if command == 'release' and not same:
                require(same_target, 'different_target: use the original route and target for journal transfer')
                source = Path(state['owner'])
                require(result and result.get('source') == 'user_confirmed' and result.get('value') == 'transfer'
                        and evidence(result.get('evidence')) and (Path(owner)/result['evidence']).is_file(),
                        'transfer_needs_tester_confirmation')
                require(not any(w['state'] == 'pending' for w in state['writes'].values()), 'write_outcome_unresolved')
                # Import the whole history so confirmed and possible writes still consume their budgets.
                carried = attempts.AttemptLedger(source/'attempts.jsonl', {})
                receiving = attempts.AttemptLedger(Path(owner)/'attempts.jsonl', {})
                require(carried.path.is_file() or (source.is_dir() and not state.get('pending_submissions')),
                        'previous_run_ledger_unavailable: locate the original run before transferring')
                existing = receiving._events()
                incoming = carried._events()
                # Retry-safe transfer after interruption. New events can only follow the same history.
                require(existing == incoming[:len(existing)], 'new_run_ledger_has_different_history: use an empty run folder')
                for event in incoming[len(existing):]:
                    receiving._append(event)
                _durable(private/'transferred-journal.json', {'source_run': str(source), 'confirmation': result, 'original': state})
                state.update(owner=owner, run_id=run_id)
                _durable(marker, state)
                _durable(root_receipt, {'form_id': form_id, 'root': str(root.resolve())})
                return {'status':'transferred', 'attempts':len(receiving.attempts()), 'open_submissions':list(state.get('pending_submissions', {}))}
            require(same and same_target, ('blocked_setup_handoff' if command == 'open' else 'setup_owned_by_another_run')
                    + f': {marker}; resume the owning run or use release with tester confirmation')
            if same and state['owner'] != owner:
                require(not Path(state['owner']).exists(), f'run_folder_was_copied: use release or resume {state["owner"]}')
                state['owner'] = owner
                _durable(marker, state)
            if command == 'release':
                return {'status':'already_owned', 'marker':str(marker)}
        writes = state['writes']
        if command == 'revise':
            old, new = state['scope'], receipt['scope']
            url_hash = exact_link_hash(receipt) if receipt['form_url'] else None
            link_changed = (not new.get('case_links') and
                            url_hash != state.get('form_url_sha256', state.get('single_link_sha256', url_hash)))
            more = {case: entries_approved(new, case) for case in new['cases']
                    if case in old['cases'] and entries_approved(new, case) > entries_approved(old, case)}
            grows = (any(new[key] > old[key] for key in ('submissions', 'rehearsals')) or more
                     or set(new['cases']) - set(old['cases'])
                     or set(new.get('submission_cases', [])) - set(old.get('submission_cases', []))
                     or any(a not in old['changes'] or old['changes'][a] != detail for a, detail in new['changes'].items())
                     or old.get('case_links') != new.get('case_links')
                     or old.get('export') != new.get('export')
                     or state.get('access', receipt['access']) != receipt['access']
                     or link_changed)
            approvals = state.setdefault('approvals', {})
            for ref in approval_references(state):
                if ref not in approvals or approvals[ref] is None:
                    approvals[ref] = approval_digest(owner, ref)
            ref = receipt['authorization']
            raw_record = approval_bytes(owner, ref)
            digest = hashlib.sha256(raw_record).hexdigest() if raw_record is not None else None
            every = new['attempts_per_case']
            overrides = new.get('attempts_for_case', {})
            if more and digest:
                # Entries rise in two ways only. Case by case: attempts_for_case names the cases and the record names each
                # ID. For every case: attempts_per_case rises and the record holds the fixed line with the same total.
                record = raw_record.decode('utf-8-sig', errors='replace')
                line = EVERY_CASE_LINE % every
                inherited = [case for case in more if case not in overrides]
                require(not inherited or total_for_every_case(record) == {every},
                        'approval_does_not_cover_shared_limit: Raising attempts_per_case to %d would give another entry to '
                        '%s. Nothing was revised. If the tester approved another entry for some cases only, keep '
                        'attempts_per_case as it was and set attempts_for_case for those cases, in an approval record '
                        'that names each case. If they approved %d entries for every case, put this in the approval '
                        'record, on a line of its own: %s' % (every, ', '.join(inherited), every, line))
                unnamed = [case for case in more if case in overrides
                           and not re.search(r'(?<![\w-])%s(?![\w-])' % re.escape(case), record)]
                require(not unnamed, 'approval_does_not_name_case: %s does not name case %s. Nothing was revised. Ask the '
                        'tester which case gets another entry, write their decision with each case ID in a new file, '
                        'point authorization to it and run revise again. If they approved more entries for every case '
                        'instead, raise attempts_per_case, leave attempts_for_case out and put this in the record, on a '
                        'line of its own: %s' % (Path(ref).name, ', '.join(unnamed), line))
            if grows:
                require(digest and ref not in approvals and digest not in approvals.values(),
                        'scope_expansion_needs_new_approval: record the tester decision in a new file and point authorization to it')
            else:
                require(digest and (ref not in approvals or digest == approvals[ref]),
                        'authorization_record_required: use the recorded approval or a new decision file')
            state['revisions'] = [*state.get('revisions', []), {'prior_scope':old, 'authorization':state['authorization']}]
            fresh_decision = ref not in approvals and digest not in approvals.values()
            deploy = writes.get('deploy', {})
            if fresh_decision and 'deploy' in new['changes'] and deploy.get('state') in ('unchanged', 'refused'):
                del writes['deploy']
            approvals.setdefault(ref, digest)
            if (new['changes'].get('update') != old['changes'].get('update')
                    or fresh_decision and writes.get('update', {}).get('state') in ('unchanged', 'refused')):
                state['update_approval'] = ref if 'update' in new['changes'] else None
            state.update(scope=new, authorization=ref, access=receipt['access'], form_url_sha256=url_hash,
                         read_only_datasets=sorted(set(state.get('read_only_datasets', [])) | read_only_datasets(receipt)))
            if fresh_decision:
                record_approved_table(receipt, owner, case_inputs)
            if receipt['route'] == 'user_prepared_link' and not new.get('case_links'):
                state['single_link_sha256'] = url_hash
            else:
                state.pop('single_link_sha256', None)
            _durable(marker, state)
            result = {'status':'revised', 'scope':new}
            if more:
                plural = lambda n: '%d %s' % (n, 'entry' if n == 1 else 'entries')
                named = {case: number for case, number in overrides.items() if number != every}
                result['another_entry'] = {'cases': named, 'every_other_case': every}
                unchanged = set(new['cases']) - more.keys()
                if not named and not unchanged:
                    result['note'] = 'Every case now has %s.' % plural(every)
                else:
                    result['note'] = 'Another entry is approved for: %s.' % ', '.join(
                        '%s (%s)' % (case, plural(number)) for case, number in more.items())
                    if unchanged and unchanged.isdisjoint(named):
                        result['note'] += ' Every other case keeps %s.' % plural(every)
            return result
        if command not in ('close', 'restore', 'record-write'):
            url_hash = exact_link_hash(receipt) if receipt['form_url'] else None
            require(state['authorization'] == receipt['authorization'] and state['scope'] == receipt['scope']
                    and state.get('access', receipt['access']) == receipt['access']
                    and (receipt['scope'].get('case_links')
                         or state.get('form_url_sha256', state.get('single_link_sha256', url_hash)) == url_hash),
                    'setup_scope_revision_required')
        if command == 'never-began':
            aid = (result or {}).get('attempt_id')
            ref = (result or {}).get('evidence')
            require(aid not in state.get('pending_submissions', {}) and evidence(ref) and
                    (Path(owner)/ref).is_file(), 'never_began_needs_evidence_and_no_pending_save')
            require(not session_has_answer_or_save(owner, aid),
                    'attempt_already_began: reconcile the recorded answers or save before considering another attempt')
            return attempts.AttemptLedger(Path(owner)/'attempts.jsonl', {}).never_began(aid, ref)
        if command == 'before-write':
            require(action in receipt['scope']['changes'], 'write_not_authorized')
            require(all(w['state'] != 'pending' for w in writes.values()),
                    'write_already_attempted_or_unresolved')
            planned = receipt['scope']['changes'][action]
            previous_updates = []
            if action == 'update':
                previous = writes.get('update')
                if previous:
                    previous_updates = [*previous.get('previous', []), {k: v for k, v in previous.items() if k != 'previous'}]
                deploy = writes.get('deploy', {})
                prior_version = numeric_version(latest_deployed_version(writes))
                if prior_version is None and 'version' not in deploy:
                    # Older journals retained operation ownership but did not store the deployed version.
                    prior_version = numeric_version(receipt['bound_version'])
                desired = numeric_version(planned['version'])
                require(receipt['route'] == 'browser_assisted' and deploy.get('state') == 'applied'
                        and state.get('update_approval') == state['authorization']
                        and state['authorization'] != deploy.get('authorization')
                        and state.get('approvals', {}).get(state['authorization'])
                        and all(item.get('authorization') != state['authorization'] for item in previous_updates),
                        'update_needs_owned_deployment_and_new_approval')
                require(prior_version is not None and desired > prior_version
                        and prior_version == numeric_version(receipt['bound_version'])
                        and receipt['identity']['deployed_version']['source'] == 'observed',
                        'update_needs_higher_deployed_version')
            else:
                require(action not in writes, 'write_already_attempted_or_unresolved')
            conditional = isinstance(planned, dict) and 'when' in planned and (action == 'dataset' or action in SETTINGS)
            if action == 'dataset':
                dataset = planned.get('dataset') if isinstance(planned, dict) else planned
                require(isinstance(dataset, str) and FORM_ID.fullmatch(dataset), 'named_dataset_write_required')
                read_only = set(state.get('read_only_datasets', [])) | read_only_datasets(receipt)
                if (result and result.get('dataset') == dataset and result.get('source') == 'observed'
                        and result.get('value') == 'ready_for_read'):
                    read_only.add(dataset.casefold())
                if dataset.casefold() in read_only:
                    state['read_only_datasets'] = sorted(read_only)
                    _durable(marker, state)
                    require(conditional and result and result.get('value') == 'ready_for_read',
                            'dataset_is_read_only')
            if conditional:
                observed = checked_claim(result or {})
                require(observed['source'] == 'observed', 'conditional_write_needs_current_readback')
                seen = observed['value']
                if action == 'dataset':
                    require(result.get('dataset') == planned['dataset'] and seen in ('missing', 'ready', 'ready_for_read'),
                            'conditional_dataset_readback_must_name_dataset_and_availability')
                    applies = seen == 'missing'
                else:
                    require(type(seen) is bool, 'conditional_setting_needs_boolean_readback')
                    state['settings_baseline'][action] = observed
                    applies = seen == (planned['when'] == 'on') and seen != planned['value']
                if not applies:
                    writes[action] = {'state':'unchanged', 'planned':planned, 'readback':observed}
                    _durable(marker, state)
                    return {'status':'condition_not_met', 'write':False, 'writes':writes}
            if action in SETTINGS and not conditional:
                require(state['settings_baseline'].get(action) == receipt['settings_baseline'].get(action),
                        'settings_baseline_changed')
            writes[action] = {'state': 'pending', 'planned': planned, 'authorization': state['authorization']}
            if action == 'update':
                writes[action].update(previous=previous_updates, before_version=receipt['bound_version'])
        elif command == 'record-write':
            require(writes.get(action, {}).get('state') == 'pending', 'no_pending_write')
            item = checked_claim(result)
            basis = ('observed', 'user_confirmed') if receipt['route'] == 'user_prepared_link' else ('observed',)
            require(item['source'] in basis and (item['value'] in ('applied', 'unchanged')
                    or item['value'] == 'refused' and action in ('deploy', 'update')), 'write_outcome_unresolved')
            if action == 'deploy' and item['value'] == 'applied':
                require(receipt['status'] in basis, 'deployment_readback_required')
                writes[action]['version'] = receipt['bound_version']
                if state.get('form_url_sha256') is None and receipt['form_url']:
                    state['form_url_sha256'] = exact_link_hash(receipt)
            if action == 'update':
                expected = (writes[action]['planned']['version'] if item['value'] == 'applied'
                            else writes[action]['before_version'])
                require(receipt['status'] == 'observed'
                        and receipt['identity']['deployed_version']['source'] == 'observed'
                        and numeric_version(receipt['bound_version']) == numeric_version(expected),
                        'update_version_readback_differs')
                writes[action]['version'] = receipt['bound_version']
            if action in SETTINGS:
                require(type(result.get('setting_value')) is bool, 'setting_readback_required')
                intended = (writes[action]['planned'] if item['value'] == 'applied'
                            else state['settings_baseline'][action]['value'])
                if isinstance(intended, dict):
                    intended = intended['value']
                require(result['setting_value'] == intended, 'setting_readback_differs')
            writes[action].update(state=item['value'], readback=item)
        elif command == 'restore':
            require(action in SETTINGS and action in writes, 'no_temporary_setting_to_restore')
            baseline = state['settings_baseline'][action]
            item = checked_claim(result)
            basis = ('observed', 'user_confirmed') if receipt['route'] == 'user_prepared_link' else ('observed',)
            require(type(item['value']) is bool and item['value'] == baseline['value'] and item['source'] in basis,
                    'restoration_unresolved')
            writes[action]['restoration'] = item
        elif command == 'assert-ready':
            require(all(w['state'] != 'pending' for w in writes.values()), 'write_outcome_unresolved')
            if 'deploy' in receipt['scope']['changes']:
                require(writes.get('deploy', {}).get('state') == 'applied', 'deployment_readback_required')
            if 'update' in receipt['scope']['changes']:
                update = writes.get('update', {})
                require(update.get('state') == 'applied' and update.get('planned') == receipt['scope']['changes']['update']
                        and update.get('version') == receipt['bound_version'], 'deployment_readback_required')
            return on_ready(state, marker) if on_ready else {'status': 'ready_for_case'}
        elif command == 'close':
            require(all(w['state'] != 'pending' or (key in SETTINGS and w.get('restoration'))
                        for key, w in writes.items()), 'write_outcome_unresolved')
            if receipt['route'] == 'user_prepared_link' and result:
                for setting, declaration in result.get('left_to_owner', {}).items():
                    require(setting in SETTINGS and setting in writes
                            and writes[setting].get('readback', {}).get('source') == 'user_confirmed'
                            and declaration.get('source') == 'user_confirmed'
                            and declaration.get('value') == 'left_to_owner' and evidence(declaration.get('evidence')),
                            'owner_setting_requires_tester_confirmation')
                    writes[setting]['restoration'] = checked_claim(declaration)
            require(all(key not in SETTINGS or w['state'] == 'unchanged' or 'restoration' in w for key, w in writes.items()),
                    'restoration_unresolved')
            history = attempts.AttemptLedger(Path(owner) / 'attempts.jsonl', {}).attempts()
            pending = set(state.get('pending_submissions', {})) | {
                aid for aid, row in history.items() if row.get('submission') == 'reported'
            }
            require(no_unaccounted_submit(owner, history)
                    and not any(row.get('submission') in ('uncertain', 'requested_unconfirmed')
                                or row['outcome'] == 'uncertain_submission' for row in history.values()),
                    'submission_reconciliation_required')
            require(all((not export_was_approved(state) or aid in state.get('phase_export_reviewed', []))
                        and history.get(aid, {}).get('submission') == 'reported' for aid in pending),
                    'submission_reconciliation_required')
            closing = {'status': 'closed', 'writes': writes, 'unreconciled_reported': sorted(pending)}
            unrecorded = sorted(aid for aid, row in history.items()
                                if row['outcome'] == 'unknown' and row.get('submission', 'none') == 'none')
            if unrecorded:
                closing['outcome_not_recorded'] = unrecorded
                closing['note'] = ('These attempts have no recorded outcome, so the counts table shows whether they '
                                   'reached the form as not counted. Record each with setup_handoff.py record --outcome '
                                   '(this still works after close), or give reached_form in a counts summary.')
            snapshot = {**closing, 'journal': state}
            closure_path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            _durable(closure_path, snapshot)
            _durable(private / 'setup-closure.json', snapshot)
            marker.unlink()
            sync_dir(root)
            return closing
        else:
            require(command == 'open', 'unknown_journal_action')
        if command == 'open':
            if not exists:
                record_approved_table(receipt, owner, case_inputs)
            root_receipt.parent.mkdir(parents=True, exist_ok=True)
            _durable(root_receipt, {'form_id': form_id, 'root': str(root.resolve())})
        _durable(marker, state)
        return {'status': command, 'writes': writes}


def read_csv(path):
    with Path(path).open(newline='', encoding='utf-8-sig') as stream:
        reader = csv.DictReader(stream)
        require(reader.fieldnames and len(set(reader.fieldnames)) == len(reader.fieldnames), 'invalid_export_header')
        rows = list(reader)
        require(all(None not in row and None not in row.values() for row in rows), 'invalid_export_row')
        return rows


def compare_export(receipt, ledger_rows, parent_csv, repeats, expectations):
    """Compare a local parent CSV and optional long repeat CSVs using their exported keys."""
    from browser_exchange import csv_document, compare_console
    from types import SimpleNamespace
    require(receipt['scope']['export'] in ('console_test_only', 'user_test_only'), 'export_not_authorized')
    attempts = [a for a in ledger_rows if a.get('route') == 'browser' and a.get('submission') == 'confirmed'
                and a.get('case_id') in receipt['scope']['cases']]
    ids = {a.get('instance_id') for a in attempts}
    require(None not in ids and len(ids) == len(attempts) <= receipt['scope']['submissions'],
            'submission_scope_unresolved')
    parent = Path(parent_csv)
    raw = parent.read_bytes()
    detected = {}
    columns, records = csv_document(raw, detected=detected)
    spec = {'expectations': expectations, 'encrypted': receipt.get('encrypted',False)}
    metadata = {'file':parent.name,'sha256':hashlib.sha256(raw).hexdigest(),'csv_delimiter':',',
                'csv_encoding':detected['encoding'],'encoding_fallback':detected.get('encoding_fallback'),
                'version_column_verified':'formdef_version' in columns,
                'version_basis':receipt.get('identity',{}).get('deployed_version',{}).get('source','unknown'),
                'layout':'long_main' if repeats else 'wide',
                'key_column':'KEY','version_column':'formdef_version' if 'formdef_version' in columns else None,'repeat_files_available':[
                     {**r,'file':str(Path(r['file']).resolve())} for r in repeats]}
    result = compare_console(SimpleNamespace(run=parent.parent), spec, meta=metadata, raw=raw, attempts=attempts)
    by_id = {a['attempt_id']:a for a in attempts}
    statuses = {'match':'saved_matches','difference':'saved_differs','unverified':'saved_unverified'}
    return {'export':metadata,'counts':result['matching']['counts'], 'missing':result['matching']['missing'],
            'other_export_rows':[i for i,row in enumerate(records,1) if row.get('KEY') not in ids],
            'other_version_not_compared':result['other_version_not_compared'],
            'comparisons':[{**entry, 'case_id':by_id[entry['attempt_id']]['case_id'],
                            'status':statuses[entry['assessment']]} for entry in result['saved_value_comparison']]}


class CurrentIncomplete(KeyError):
    pass


def current_observation(path, load):
    """The --current file: the saved output of check for a fresh observation, or a full request copy."""
    try:
        return handoff(load(path))
    except KeyError as exc:
        raise CurrentIncomplete(exc.args[0] if exc.args else '') from None


RESULT_PATH = ('--result takes the path of a file, not the JSON itself. Save the JSON in a new UTF-8 file in the run '
               'folder, for example setup/result.json, and run the command again with --result and that path. Nothing '
               'was recorded.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('check', 'report', 'reserve', 'record', 'stable', 'open', 'before-write',
                                           'record-write', 'restore', 'recover-restoration', 'never-began', 'revise', 'release', 'assert-ready', 'close', 'compare-export'))
    parser.add_argument('request', type=Path)
    parser.add_argument('--current', type=Path,
                        help='reserve, record, stable: the saved output of check for a fresh observation of the target '
                             '(check CURRENT_REQUEST --out CURRENT.json); on a tester-supplied link the request is used when left out')
    parser.add_argument('--run', type=Path)
    parser.add_argument('--fixture-state', type=Path)
    parser.add_argument('--action', choices=ACTIONS)
    parser.add_argument('--result', type=Path)
    parser.add_argument('--case')
    parser.add_argument('--endpoint', default='end_screen', help='the planned rehearsal endpoint')
    parser.add_argument('--cases', type=Path)
    parser.add_argument('--navigation', type=Path)
    parser.add_argument('--session', type=Path, help='record: a recorder folder, if one was kept (optional)')
    parser.add_argument('--outcome', choices=tuple(NOTE_OUTCOMES),
                        help='record without a recorder: how the interview ended, in a word')
    parser.add_argument('--summary', type=Path, help="record: the session's own case summary, a file inside the run "
                                                     "(a relative path is read from the run folder, for example notes/P1.md)")
    parser.add_argument('--attempt', help='record: the attempt_id that reserve printed (or give --case)')
    parser.add_argument('--discard', choices=('start_over_used', 'not_requested'),
                        help='record: Start over was used, or the interview was left without it')
    parser.add_argument('--entered-by', type=attempts.role, choices=attempts.TESTER_ENTRY,
                        help='record: the tester entered this interview by hand, or part of it')
    parser.add_argument('--mode', choices=('rehearsal', 'submission'), default='rehearsal')
    parser.add_argument('--out', type=Path, help='Save the result to a new UTF-8 file')
    parser.add_argument('--ledger', type=Path)
    args = parser.parse_args()
    # v0.4.17 (I-050): --result given the JSON itself, not a file holding it. Said before anything is read or recorded,
    # by the commands that read --result (check does not, and accepts it as before).
    def a_file(path):
        try:
            return path.is_file()
        except (OSError, ValueError):
            return False
    if (args.command != 'check' and args.result is not None and str(args.result).lstrip()[:1] in ('{', '[')
            and not a_file(args.result)):
        print(json.dumps({'status': 'stopped', 'reason': 'setup_file_unavailable', 'file': '--result', 'next': RESULT_PATH}))
        return 2

    def load(path):
        return json.loads(path.read_text(encoding='utf-8-sig'))

    try:
        receipt = handoff(load(args.request), allow_pending=args.command == 'check')
        if receipt['route'] == 'user_prepared_link' and args.current is None:
            args.current = args.request
        if args.command == 'check':
            result = receipt
            if receipt['environment'] != 'invented' or args.fixture_state is not None:
                root = state_root(receipt, args.fixture_state)
                form = receipt['target']['form_id']
                from setup_exclusivity import target_markers
                markers = [no_client_marker(root, form), *target_markers(root, form)]
                result['open_markers'] = sorted(str(marker) for marker in markers if marker.is_file())
        elif args.command == 'report':
            report = report_markdown(receipt, load(args.result) if args.result else None)
            if args.out:
                with args.out.open('x', encoding='utf-8') as stream:
                    stream.write(report)
            else:
                print(report, end='')
            return 0
        elif args.command == 'stable':
            require(args.current, 'run_current_target_and_ledger_required: Add --current CURRENT, the saved output of check for a fresh observation of the target.')
            check_stable(receipt, current_observation(args.current, load))
            result = {'status': 'stable'}
        elif args.command in ('reserve', 'record'):
            missing = [name for name, value in (('--run RUN', args.run), ('--current CURRENT', args.current),
                                                ('--ledger RUN/attempts.jsonl', args.ledger)) if not value]
            require(not missing, 'run_current_target_and_ledger_required: Add ' + ' and '.join(missing) + '. '
                    + ('CURRENT is the saved output of check for a fresh observation of the target, for example '
                       'setup_handoff.py check CURRENT_REQUEST --out CURRENT.json. ' if not args.current else '')
                    + 'Nothing was recorded.')
            if args.command == 'reserve':
                missing = [name for name, value in (('--cases CASE_INPUTS', args.cases), ('--case ID', args.case)) if not value]
                require(not missing, 'case_inputs_required: Add ' + ' and '.join(missing)
                        + ' (the case-inputs table and the case to reserve). Nothing was reserved.')
            else:
                require(args.session or args.outcome or args.attempt or args.case, 'record_needs_outcome_or_session')
            require(args.ledger.resolve() == (args.run.resolve() / 'attempts.jsonl'),
                    'submission_requires_canonical_ledger')
            ledger = attempts.AttemptLedger(args.ledger, {'browser': {
                'attempts_per_case': entries_approved(receipt['scope'], args.case)}})
            current = current_observation(args.current, load)

            def case_action(_state, _marker):
                if args.command == 'record':
                    check_stable(receipt, current)
                    if args.session is None:
                        return record_from_notes(receipt, ledger, args.run, outcome=args.outcome,
                                                 attempt_id=args.attempt, case_id=args.case, summary=args.summary,
                                                 discard=args.discard, approved_refs=approval_references(_state),
                                                 entered_by=args.entered_by)
                    return record_case(receipt, ledger, browser_session.Session(args.session), args.run,
                                       approved_refs=approval_references(_state), entered_by=args.entered_by)
                navigation = load(args.navigation) if args.navigation else None
                if args.navigation:
                    problems = browser_session.navigation_problems(navigation)
                    require(not problems, 'brief_invalid: ' + '; '.join(problems))
                if args.out:
                    # The brief's file is created before the reservation and removed if reserve stops, so the
                    # reservation and its brief succeed or fail together.
                    folder_stop = SetupStop(f'brief_folder_not_writable: the folder {args.out.parent.name} cannot be '
                                            'written. Give --out a file in a folder you can write to. Nothing was reserved.')
                    try:
                        args.out.parent.mkdir(parents=True, exist_ok=True)
                    except OSError:
                        raise folder_stop from None
                    try:
                        os.close(os.open(args.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
                    except FileExistsError:
                        raise SetupStop(f'brief_file_exists: {args.out.name} already exists. Give --out '
                                        'a new file name, for example browser/P1/brief.json. Nothing was reserved.') from None
                    except (PermissionError, NotADirectoryError):
                        raise folder_stop from None
                    except OSError as exc:
                        raise SetupStop(f'brief_file_unavailable: the brief file cannot be created ({exc.strerror}). '
                                        'Give --out a shorter file name in a folder you can write to, for example '
                                        'browser/P1/brief.json. Nothing was reserved.') from None
                try:
                    return reserve(receipt, current, ledger, case_id=args.case, case_inputs=args.cases,
                                   mode=args.mode, allowed_navigation=navigation, endpoint=args.endpoint,
                                   request_path=args.request, approved_scope=_state['scope'],
                                   single_link=_state.get('single_link_sha256'))
                except BaseException:
                    if args.out:
                        args.out.unlink(missing_ok=True)
                    raise

            if args.command == 'reserve' and receipt['route'] == 'user_prepared_link':
                journal(receipt, args.run, 'open', fixture_root=args.fixture_state, case_inputs=args.cases)
            closed = args.run / 'browser-private' / 'setup-closure.json'
            try:
                result = journal(receipt, args.run, 'assert-ready', fixture_root=args.fixture_state,
                                 on_ready=case_action)
            except SetupStop as exc:
                # A note can still be attached after close: it changes nothing on the server.
                if not (args.command == 'record' and args.session is None
                        and str(exc).startswith('setup_handoff_not_open') and closed.is_file()):
                    raise
                result = case_action(json.loads(closed.read_text(encoding='utf-8-sig'))['journal'], None)
        elif args.command == 'compare-export':
            spec = load(args.result)
            ledger = attempts.AttemptLedger(args.ledger, {})
            result = compare_export(receipt, ledger.attempts().values(), spec['parent'],
                                    spec['repeats'], spec['expectations'])
        else:
            require(args.run is not None, 'private_run_directory_required')
            result = journal(receipt, args.run, args.command, action=args.action,
                             result=load(args.result) if args.result else None, fixture_root=args.fixture_state,
                             case_inputs=args.cases)
        if args.out and args.command == 'reserve':
            import durable_state
            try:
                # Replaces the empty file created for this brief before the reservation.
                durable_state.write_json(args.out, result)
            except OSError as exc:
                args.out.unlink(missing_ok=True)
                attempts.AttemptLedger(args.ledger, {}).never_began(result['attempt_id'], 'brief_not_written')
                print(json.dumps({'status': 'stopped', 'reason': 'setup_file_unavailable', 'file': args.out.name,
                                  'next': 'The brief could not be written (%s), so its reservation is recorded as '
                                          'never begun and does not count. Give --out a file in a folder you can '
                                          'write to and reserve again.' % (exc.strerror or 'file error')}))
                return 2
        elif args.out:
            from durable_state import write_json
            write_json(args.out, result, exclusive=True)
        else:
            print(json.dumps(result, indent=2))
        return 0
    except (SetupStop, SetupBusy, attempts.AttemptError, browser_session.SessionRefusal) as exc:
        print(json.dumps({'status': 'stopped', 'reason': str(exc), 'next':next_step(str(exc))}))
    except CurrentIncomplete as exc:
        print(json.dumps({'status':'stopped','reason':'missing_setup_field', 'field':str(exc.args[0]), 'file':'--current',
                          'next':'The --current file is not a full observation of the target. Give the saved output of '
                                 'check instead: write the fresh observation as a request copy, run setup_handoff.py check '
                                 'CURRENT_REQUEST --out CURRENT.json and pass --current CURRENT.json. A hand-written note is '
                                 'not enough.'}))
    except KeyError as exc:
        guidance = 'Add the missing field to the private request or result and run check again.'
        print(json.dumps({'status':'stopped','reason':'missing_setup_field', 'field':str(exc.args[0]),
                          'next':guidance}))
    except OSError as exc:
        print(json.dumps({'status':'stopped','reason':'setup_file_unavailable','file':str(exc.filename or ''),
                          'next':'Check this file exists and is readable in the original run.'}))
    except json.JSONDecodeError as exc:
        print(json.dumps({'status':'stopped', 'reason':'invalid_setup_json', 'line':exc.lineno, 'column':exc.colno,
                          'next':'Correct the JSON syntax at this location and recheck.'}))
    except (AttributeError, TypeError, ValueError) as exc:
        print(json.dumps({'status':'stopped','reason':'invalid_setup_value', 'detail':str(exc),
                          'next':'Check the named value and object shape against setup-handoff.md.'}))
    return 2


if __name__ == '__main__':
    sys.exit(main())
