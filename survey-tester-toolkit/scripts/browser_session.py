"""Model-directed browser case: brief, guarded step record, result (v0.4.4).

The model inspects the live page with the host's browser tools (or the packaged
``browser_tool.mjs``), works out how to enter each prepared answer, enters it through the real
interface and records what it did and saw here. There is **no field-type registry**: any
SurveyCTO control may be handled, provided the model can identify it and the answer stays the
one the case specifies.

What this module enforces is the case, not the widget:

* every entered value must equal the prepared value for that field and repeat instance;
* a deliberate blank stays blank; an intended refusal keeps its refused value (no "try 19");
* going back or changing an answer happens only where the brief allows it;
* Finish/Submit is refused unless the brief carries explicit submission permission (the guarded
  browser route in this release is rehearsal only, so it never does);
* text that looks like a password, token, cookie or private key is refused;
* evidence pointers must be files inside the session folder;
* after ``finish`` the record is closed.

The selected setup route records restoration separately from ``result.json``.
Nothing here contacts a server.

  "<runtime python>" "<skill>/scripts/browser_session.py" brief-from-csv --case-inputs CSV --case P1 --attempt P1-B-1 --url URL --out brief.json
  "<runtime python>" "<skill>/scripts/browser_session.py" start --brief brief.json --session DIR
  "<runtime python>" "<skill>/scripts/browser_session.py" wait-open --session DIR [--timeout 600]
  "<runtime python>" "<skill>/scripts/browser_session.py" step --session DIR --action answer --field select_chw --value E102 --method "..." ...
  "<runtime python>" "<skill>/scripts/browser_session.py" finish --session DIR --outcome end_reached --reason "..."
  "<runtime python>" "<skill>/scripts/browser_session.py" wait-closed --session DIR
"""
import argparse
import csv
import datetime
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True  # keep the installed package byte-identical

BRIEF_FORMAT = 'sfc-browser-brief/1'
STEP_FORMAT = 'sfc-browser-step/1'
RESULT_FORMAT = 'sfc-model-browser-result/1'
INTENTS = {'not_shown', 'unspecified_blank', 'answer', 'deliberate_blank', 'intended_refusal', 'untouched_default'}
ACTIONS = {
    'inspect': 'read the page (DOM, accessibility tree or screenshot) to find the question and its control',
    'consult': 'consult SurveyCTO guidance about an unfamiliar interaction',
    'answer': 'enter the prepared value through the page',
    'leave_blank': 'deliberately leave a prepared blank and try to continue',
    'leave_default': 'leave the displayed default untouched and record what was seen',
    'advance': 'press the form\'s own Next/Continue control',
    'observe': 'record a validation message, navigation or other visible effect',
    'focus': 'return focus to a prepared field without changing it',
    'observe_value': 'record current page state with --value-state and an observation',
    'navigate': 'use ordinary navigation; any change to a fixed answer must be prepared',
    'start_over': 'use the form\'s Start over control to abandon the rehearsal',
    'discard_confirmed': 'confirm the in-page discard and record the resulting page; server removal stays unknown',
    'blocked': 'record an action the model deliberately did not take (for example Finish)',
    'submit': 'record pressing Save in the authorized submission case; the ledger tracks the outcome',
    'select_language': 'record the interview language chosen in the visible form',
    'not_fillable': 'record the question, why the browser cannot fill it and whether it is required',
    'tool_error': 'the browser tool failed; record what is known',
    # v0.4.5 rc5: answer outcomes other than "entered"
    'choice_missing': 'the question is on screen but the prepared choice is not among the inspected options '
                      '(give --question, --inspection complete|incomplete and, where captured, --options-seen)',
    'not_reached': 'record explicit evidence that the planned question was never reached',
    'unconfirmed': 'the prepared value was attempted but the page did not confirm it (outcome uncertain)',
}
INSPECTION = {'complete', 'incomplete'}
# Answer statuses (rc5). Each prepared answer has exactly one; together they add up to "prepared".
STATUSES = ('entered', 'rejected', 'left_blank', 'default_untouched', 'choice_not_found', 'outcome_uncertain', 'not_reached',
            'identity_unresolved', 'not_observed', 'observed_only')
OK_OUTCOMES = {'end_reached', 'refusal_observed', 'stopped_at_endpoint', 'stopped_ambiguous_control',
               'stopped_unavailable_control', 'browser_coverage_limit'}
FAIL_OUTCOMES = {'tool_failure', 'stopped_missing_capability', 'window_time_limit', 'stopped_out_of_scope'}
OUTCOMES = OK_OUTCOMES | FAIL_OUTCOMES
SAFE_SCAN = {'password_assignment', 'token_or_cookie', 'private_key'}
RETIRED_KNOWN_VALUES = '--known-values is no longer used: the record does not look for names, so nothing was checked.'


class SessionRefusal(ValueError):
    """A fixed, safe reason why a step or finish was not recorded."""


# ----------------------------------------------------------------------------- answer identity
#
# One identity contract for prepared answers, recorded steps, navigation, reconciliation at finish
# and reporting. An answer's identity is (field path without repeat indexes, repeat-index chain):
#
#   household_roster[2]/enter_hh_age            -> ('household_roster/enter_hh_age', ('2',))
#   visits[2]/medicines[1]/dose                 -> ('visits/medicines/dose', ('2', '1'))
#   member_age with instance "2"                -> ('member_age', ('2',))
#   dose with instance "2/1" (nested)           -> ('dose', ('2', '1'))
#
# Explicit indexes in the path win. An instance given beside an indexed path must agree with it
# (the full chain or the innermost index); a human-readable label ("Member 2") may accompany the
# identity and is kept as ``instance_label``, but its number must agree and it never replaces the
# index. A label that cannot be matched to exactly one prepared answer is refused when recording
# and reported as unresolved at reconciliation; nothing is assigned by guess.

_INDEXED = re.compile(r'^(?P<name>[^\[\]]+)\[(?P<idx>\d+)\]$')
_CHAIN = re.compile(r'^\d+(?:[./]\d+)*$')


def answer_identity(field, instance=None):
    """Return ((path, chain), label) for a field and optional instance, or raise SessionRefusal."""
    base, chain = [], []
    for seg in _norm(field).strip('/').split('/'):
        m = _INDEXED.match(seg)
        if m:
            base.append(m['name'])
            chain.append(str(int(m['idx'])))
        else:
            base.append(seg)
    inst, label = _norm(instance), ''
    if inst and _CHAIN.match(inst):
        given = [str(int(x)) for x in re.split(r'[./]', inst)]
        if chain and given != chain[-len(given):]:
            raise SessionRefusal('instance_conflict: %s is repeat instance %s by its path, not %s'
                                 % (field, '/'.join(chain), inst))
        if not chain:
            chain = given
    elif inst:
        label = inst
        numbers = re.findall(r'\d+', inst)
        if chain and numbers and str(int(numbers[0])) != chain[-1]:
            raise SessionRefusal('instance_label_conflict: label %r does not match %s' % (inst, field))
    return ('/'.join(base), tuple(chain)), label


def _prepared_index(answers):
    index = {}
    for a in answers:
        key, label = answer_identity(a['field'], a.get('instance'))
        if label and not key[1]:
            key = (key[0], ('~' + label.casefold(),))
        index.setdefault(key, a)
    return index


def resolve_answer(answers, field, instance=None, *, routine=False):
    """Match a recorded field/instance to exactly one prepared answer.

    Returns (prepared answer or None when the field is not in the case, identity key, label).
    Raises SessionRefusal with a diagnostic when the identity conflicts or cannot be resolved.
    """
    index = _prepared_index(answers)
    key, label = answer_identity(field, instance)
    if label and (key[0], ('~' + label.casefold(),)) in index:
        key = (key[0], ('~' + label.casefold(),))
        return index[key], key, label
    if key in index:
        return index[key], key, label
    same = [k for k in index if k[0] == key[0]]
    if len(same) == 1 and not same[0][1]:
        # The position is observed context for a single unindexed planned question.
        return index[same[0]], same[0], label
    if not same or (routine and key[1] and all(known[1] for known in same)):
        return None, key, label
    if not key[1]:
        if label:
            raise SessionRefusal('instance_label_unresolved: %r does not identify one prepared answer for %s; '
                                 'give the repeat index' % (label, field))
        raise SessionRefusal('instance_required: %s is answered in several repeat instances' % field)
    raise SessionRefusal('instance_not_in_case: %s instance %s' % (field, '/'.join(key[1])))


def _key_text(key):
    """Readable identity: 'household_roster/enter_hh_age#2', 'visits/medicines/dose#2/1'."""
    return key[0] + ('#' + '/'.join(key[1]) if key[1] else '')


ANSWER_ACTIONS = ('answer', 'leave_blank', 'leave_default', 'navigate', 'focus', 'observe_value', 'choice_missing', 'unconfirmed', 'not_reached')
RELATED_ACTIONS = ('inspect', 'observe', 'blocked', 'advance')


def _options(value):
    """Options seen on the page, as a list ("A|B|C" on the command line)."""
    if value is None:
        return None
    items = value if isinstance(value, (list, tuple)) else str(value).split('|')
    return [str(x).strip() for x in items if str(x).strip()] or None


def prior_keys_for(prior, brief, action):
    keys = []
    for s in prior:
        if s.get('action') == action and s.get('field'):
            try:
                keys.append(resolve_answer(brief['answers'], s['field'], s.get('instance'))[1])
            except SessionRefusal:
                pass
    return keys


def answer_state(events, reset, rejected):
    """Keep delivery and current page evidence separate, even when the latter is lost."""
    recorded = False
    state = 'unrecorded'
    last_value = current = reason = last_observed = last_observed_state = None
    last_state_step = 0
    for event in events:
        action = event['action']
        delivered = action == 'answer' or (action == 'navigate' and event.get('navigation') == 'change_answer')
        if delivered or action in ('leave_blank', 'leave_default', 'observe_value', 'unconfirmed'):
            last_state_step = event.get('n', 0)
        if delivered:
            recorded, last_value = True, event.get('value')
            state = 'cleared' if last_value in (None, '') else 'entered'
            current, reason = last_value if state == 'entered' else None, None
        elif action == 'leave_blank':
            state, current, reason = 'cleared', None, None
        elif action == 'leave_default':
            state, current, reason = 'default_untouched', event.get('value'), event.get('observation')
            last_observed, last_observed_state = current, state
        elif action == 'observe_value':
            state = event['value_state']
            current = event.get('value') if state == 'observed' else None
            reason = event.get('observation')
            if state != 'uncertain':
                last_observed, last_observed_state = current, state
        elif action == 'unconfirmed':
            state, current, reason = 'uncertain', None, event.get('observation')
    if last_state_step and reset.get('n', 0) > last_state_step:
        reason = ('Start over restarted the interview after the last field observation.'
                  if reset.get('action') == 'start_over' else 'The language changed after the last field observation.')
        state, current = 'uncertain', None
    if rejected:
        state, current, reason = 'uncertain', None, 'The page refused this answer.'
    return {'last_entered': last_value, 'entry_recorded': recorded, 'current_value_state': state,
            'current_observed_value': current if state in ('observed', 'default_untouched') else None,
            'last_observed_value': last_observed, 'last_observed_state': last_observed_state,
            'current_value_reason': reason, 'final_value': current}


def next_steps(steps, start):
    """Keep the next transition local to the field whose entry or blank was observed."""
    for step in steps:
        if step.get('n', 0) <= start.get('n', 0):
            continue
        if step['action'] in ANSWER_ACTIONS or step['action'] in ('start_over', 'rejected_entry'):
            break
        if step.get('field'):
            try:
                if answer_identity(step['field'], step.get('instance'))[0] != answer_identity(
                        start['field'], start.get('instance'))[0]:
                    break
            except SessionRefusal:
                break
        yield step
        if step['action'] == 'advance':
            break


def reconcile(brief, steps, *, stop_field=None, stop_instance=None, outcome=None):
    """Answer-level reconciliation of a step record against its brief (also usable on saved copies).

    Separates what was prepared, recorded as entered, backed by page evidence on the step, and
    followed by the form's own Next. Assessment against expectations and saved-value checks are
    made elsewhere and are left as None here: a recorded entry is not an independent check.

    rc5: each prepared answer gets exactly one status:
      entered            delivered through the page and not rejected by it;
      rejected           delivered (or deliberately left blank) and explicitly refused by the page
                         (the case finished ``refusal_observed`` at that answer);
      left_blank         a prepared deliberate blank, not refused;
      choice_not_found   the question was reached but the prepared choice was not among the inspected
                         options; ``absence_established`` is true only after a complete inspection;
      outcome_uncertain  the value was attempted but the page did not confirm it, or the case stopped
                         at the answer (for any other reason) with nothing delivered for it;
      not_reached        explicit evidence that the question was never reached;
      not_observed       no attributable observation of the question;
      observed_only      the question was observed but delivery is unverified;
                         (inspect/observe/blocked/advance steps naming the answer are listed in
                         ``related_steps`` as recorded, and are not read into the status);
      identity_unresolved  steps for the field could not be attributed (see ``unresolved_entries``).
    None of these is an assessment: a missing choice or a refusal becomes a finding only after
    comparison with the expectation.
    """
    answers = brief.get('answers') or []
    index = _prepared_index(answers)
    events, unresolved, related = {}, [], {}
    corrected = {s['corrects'] for s in steps if 'corrects' in s}
    # Reconcile a correction at the observation's original place without changing the log.
    steps = sorted(({**s, 'recorded_step': s['n'], 'n': s['corrects']} if 'corrects' in s else s
                    for s in steps if s.get('n') not in corrected), key=lambda s: s.get('n', 0))
    for s in steps:
        if s.get('action') == 'rejected_entry' and s['n'] not in corrected:
            try:
                planned, key, _ = resolve_answer(answers, s['field'], s.get('instance'))
            except SessionRefusal:
                planned = None
            if planned is not None:
                events.setdefault(key, []).append(s)
            else:
                unresolved.append(s)
            continue
        if s.get('action') in RELATED_ACTIONS and s.get('field'):
            # observations naming an answer are kept beside it (never parsed into a status)
            try:
                rkey = resolve_answer(answers, s['field'], s.get('instance'))[1]
            except SessionRefusal as error:
                unresolved.append({**s, 'diagnostic': str(error).split(':')[0]})
                continue
            related.setdefault(rkey, []).append({'n': s.get('n'), 'action': s['action'],
                                                 'field': s['field'], 'instance': s.get('instance'),
                                                 'text': s.get('observation') or s.get('note'),
                                                 'evidence': [e['path'] for e in s.get('evidence', [])]})
            continue
        if s.get('action') not in ANSWER_ACTIONS or not s.get('field'):
            continue
        try:
            planned, key, label = resolve_answer(answers, s['field'], s.get('instance'), routine=s.get('routine') is True)
        except SessionRefusal as e:
            unresolved.append({'n': s.get('n'), 'action': s['action'], 'field': s['field'],
                               'instance': s.get('instance'), 'value': s.get('value'),
                               'diagnostic': str(e).split(':')[0], 'detail': str(e)})
            continue
        if planned is None:
            if s['action'] != 'navigate' and not s.get('routine'):
                unresolved.append({'n': s.get('n'), 'action': s['action'], 'field': s['field'],
                                   'instance': s.get('instance'), 'value': s.get('value'),
                                   'diagnostic': 'field_not_in_case'})
            continue
        events.setdefault(key, []).append(s)
    stop_key = None
    if stop_field:
        try:
            stop_key = resolve_answer(answers, stop_field, stop_instance)[1]
        except SessionRefusal:
            stop_key = None
    unresolved_bases = {answer_identity(u['field'])[0][0] for u in unresolved}
    reset = max((s for s in steps if s.get('action') in ('start_over', 'select_language')),
                key=lambda s: s.get('n', 0), default={})
    planned_out = []
    for key, a in index.items():
        ev = events.get(key, [])
        entries = [s for s in ev if s['action'] == 'answer']
        blanks = [s for s in ev if s['action'] == 'leave_blank']
        defaults = [s for s in ev if s['action'] == 'leave_default']
        missing = [s for s in ev if s['action'] == 'choice_missing']
        unconfirmed = [s for s in ev if s['action'] == 'unconfirmed']
        at_stop = stop_key == key
        edits = [s for s in ev if s['action'] == 'navigate' and s.get('navigation') == 'change_answer']
        delivered = blanks if a.get('intent') == 'deliberate_blank' else sorted(entries + edits, key=lambda s: s.get('n', 0))
        choice = None
        if delivered:
            if at_stop and outcome == 'refusal_observed':
                status = 'rejected'
            else:
                status = 'left_blank' if a.get('intent') == 'deliberate_blank' else 'entered'
        elif defaults:
            status = 'default_untouched'
        elif missing:
            status = 'choice_not_found'
            last = missing[-1]
            choice = {'inspection': last.get('inspection'), 'options_seen': last.get('options_seen'),
                      'question_seen': last.get('question_seen'),
                      'instance_label': last.get('label_seen'), 'observation': last.get('observation'),
                      'absence_established': last.get('inspection') == 'complete'}
        elif at_stop and outcome == 'stopped_unavailable_control':
            status = 'choice_not_found'
            choice = {'inspection': 'not_recorded', 'options_seen': None, 'question_seen': None,
                      'instance_label': None, 'observation': None, 'absence_established': False}
        elif unconfirmed or at_stop:
            # attempted without confirmation, or the case stopped at this answer before it was delivered
            status = 'outcome_uncertain'
        elif key[0] in unresolved_bases:
            status = 'identity_unresolved'
        elif any(s['action'] in ('rejected_entry', 'observe_value') for s in ev) or any(
                s['action'] in ('inspect', 'observe') for s in related.get(key, [])):
            status = 'observed_only'
        elif any(s['action'] == 'not_reached' for s in ev):
            status = 'not_reached'
        else:
            status = 'not_observed'
        if choice is not None and not choice['absence_established']:
            choice['uncertainty'] = ('the inspection was incomplete or not recorded, so the choice may exist '
                                     'where it was not read')
        first = (delivered or [None])[0]
        evidence = sorted({e['path'] for s in ev if s['action'] not in ('not_reached', 'focus')
                           for e in s.get('evidence', [])} |
                          {path for s in related.get(key, []) for path in s['evidence']})
        planned_out.append({
            'field': a['field'], 'instance': a.get('instance'), 'identity': _key_text(key),
            'intent': a.get('intent', 'answer'), 'prepared': a.get('value'), 'status': status,
            'entered': entries[0].get('value') if entries else None,
            **answer_state(ev, reset, status == 'rejected'),
            'observed_positions': [
                {'step': s.get('n'), 'field': s['field'], 'instance': s.get('instance')}
                for s in ev + related.get(key, []) if s['action'] != 'not_reached'
                and ('[' in s['field'] or s.get('instance'))
            ],
            'instance_labels': sorted({s['instance_label'] for s in ev if s.get('instance_label')}),
            'history': [{'n': s.get('n'), 'action': s['action'], 'value': s.get('value'),
                         **({'recorded_step': s['recorded_step']} if 'recorded_step' in s else {}),
                         **({'diagnostic': s['diagnostic'], 'attempted_action': s['attempted_action']}
                            if s['action'] == 'rejected_entry' else {}),
                         **({'value_state': s['value_state']} if 'value_state' in s else {})} for s in ev],
            'duplicate_events': max(len(entries) - 1, 0),
            'page_evidence': evidence,
            'advanced_after': bool(first and any(
                step.get('action') == 'advance' and (step.get('observation') or step.get('evidence'))
                for step in next_steps(steps, first))),
            'related_steps': related.get(key, []),
            'stop_point': at_stop,
            'refused_on_page': status == 'rejected',
            'choice_check': choice,
            'assessed': None, 'saved_value_verified': None})
    by_identity = {(_key_text(answer_identity(a['field'], a.get('instance'))[0])): a for a in brief['answers']}
    for answer in planned_out:
        answer['observed_differs_from_prepared'] = (answer['last_observed_state'] == 'observed' and
            str(answer['last_observed_value']).strip() != str(answer['prepared']).strip())
        answer['observed_differs_from_entered'] = (answer['entry_recorded'] and answer['last_observed_state'] == 'observed' and
            str(answer['last_observed_value']).strip() != str(answer['last_entered']).strip())
        relevant = [s for s in steps if s.get('field') == answer['field']]
        answer['entry_channels'] = sorted({s.get('entered_by', 'unknown') for s in relevant if s['action'] == 'answer'})
        is_identity = by_identity.get(answer['identity'], {}).get('identity_list', False)
        entries = [s for s in relevant if s['action'] == 'answer']
        after = entries[-1]['n'] if entries else 0
        following = [s for s in steps if s.get('n', 0) > after]
        boundary = next((s['n'] for s in following if s['action'] in ('advance', 'answer')), float('inf'))
        displays = [s for s in relevant if s['action'] in ('observe', 'observe_value') and after < s['n'] < boundary]
        answer['identity_not_checked'] = bool(is_identity and entries and not displays)
        answer['displayed_identity'] = (displays[-1].get('value', displays[-1].get('observation')) if is_identity and displays else None)
    count = lambda st: sum(1 for p in planned_out if p['status'] == st)
    summary = {'changed_from_prepared_on_page': sum(p['observed_differs_from_prepared'] for p in planned_out),
               'changed_from_entered_on_page': sum(p['observed_differs_from_entered'] for p in planned_out),
               'script_entries': sum(s.get('entered_by') == 'script' for s in steps if s['action'] == 'answer'),
               'entry_method_unknown': sum(not s.get('entered_by') or not s.get('reached_by') for s in steps if s['action'] == 'answer'),
               'identity_not_checked': sum(p['identity_not_checked'] for p in planned_out),
               'prepared': len(planned_out), 'recorded_entered': count('entered'), 'rejected': count('rejected'),
               'left_blank': count('left_blank'), 'default_untouched': count('default_untouched'),
               'choice_not_found': count('choice_not_found'),
               'choice_absence_established': sum(1 for p in planned_out
                                                 if p['choice_check'] and p['choice_check']['absence_established']),
               'outcome_uncertain': count('outcome_uncertain'),
               'identity_unresolved': count('identity_unresolved'), 'not_reached': count('not_reached'),
               'not_observed': count('not_observed'), 'observed_only': count('observed_only'),
               'statuses_add_up': sum(count(st) for st in STATUSES) == len(planned_out),
               'with_page_evidence': sum(1 for p in planned_out if p['page_evidence']),
               'advanced_after': sum(1 for p in planned_out if p['advanced_after']),
               'unresolved_entries': len(unresolved),
               'uncorrected_recording_rejections': sum(s['action'] == 'rejected_entry' for s in steps),
               'duplicate_events': sum(p['duplicate_events'] for p in planned_out),
               'assessed': None, 'saved_value_verified': None,
               'note': 'Each prepared answer is counted once. Recorded entries are what the model reports it '
                       'entered; they are not independent checks. A rejected answer or a choice not found is an '
                       'observation, not a defect, until it is compared with the expectation. Assessment and '
                       'saved-value checks are separate.'}
    return planned_out, unresolved, summary


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _write(path, data, exclusive=False):
    path = Path(path)
    temp = path if exclusive else path.with_name(path.name + '.tmp')
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    fd = os.open(temp, flags, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as stream:
        stream.write(json.dumps(data, indent=2, sort_keys=True) + '\n')
        stream.flush()
        os.fsync(stream.fileno())
    if not exclusive:
        temp.replace(path)


def _read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def _norm(value):
    return '' if value is None else str(value).strip()


# ----------------------------------------------------------------------------- brief

NAVIGATION_EXAMPLE = '[{"action":"change_answer","field":"roster/age","instance":"2","new_value":"8"}]'


def navigation_problems(navigation):
    expected = 'Expected a list of navigation objects, for example ' + NAVIGATION_EXAMPLE
    if not isinstance(navigation, list):
        return ['allowed_navigation: ' + expected]
    problems = []
    for index, entry in enumerate(navigation):
        location = f'allowed_navigation[{index}]'
        if not isinstance(entry, dict):
            problems.append(f'{location}: expected a navigation object')
            continue
        action = entry.get('action')
        if action not in ('back', 'change_answer'):
            problems.append(f'{location}.action: expected back or change_answer')
            continue
        if not isinstance(entry.get('field'), str) or not entry['field'].strip():
            problems.append(f'{location}.field: expected a nonempty field path')
        if entry.get('instance') is not None and type(entry['instance']) not in (str, int):
            problems.append(f'{location}.instance: expected a repeat index or text label')
        if action == 'change_answer' and ('new_value' not in entry or
                type(entry['new_value']) not in (str, int, float, bool, type(None))):
            problems.append(f'{location}.new_value: expected the exact prepared scalar value')
    if problems:
        problems.append(expected)
    return problems


def check_brief(brief):
    """Validate a brief. Returns the list of problems (empty when usable)."""
    if not isinstance(brief, dict):
        return ['brief: expected a JSON object']
    problems = navigation_problems(brief.get('allowed_navigation', []))
    if brief.get('format') != BRIEF_FORMAT:
        problems.append('format must be %s' % BRIEF_FORMAT)
    for key in ('case_id', 'attempt_id', 'form_url', 'mode', 'answers', 'endpoint', 'origin'):
        if key not in brief:
            problems.append('missing %s' % key)
    if brief.get('mode') not in ('rehearsal', 'submission'):
        problems.append('mode must be rehearsal or submission')
    if brief.get('mode') == 'submission' and brief.get('submission_permitted') is not True:
        problems.append('submission mode needs submission_permitted: true from the authorized plan')
    if brief.get('mode') == 'rehearsal' and brief.get('submission_permitted'):
        problems.append('a rehearsal cannot permit submission')
    if brief.get('origin') not in ('live', 'invented'):
        problems.append('origin must be live or invented')
    seen = set()
    answers = brief.get('answers', [])
    if not isinstance(answers, list):
        return problems + ['answers: expected a list of answer objects']
    for n, a in enumerate(answers):
        if not isinstance(a, dict):
            problems.append(f'answers[{n}]: expected an answer object')
            continue
        if not isinstance(a.get('field'), str) or not a['field'].strip():
            problems.append('answer %d has no field' % n)
            continue
        if not isinstance(a.get('intent', 'answer'), str) or a.get('intent', 'answer') not in INTENTS:
            problems.append('answer %d intent must be one of %s' % (n, sorted(INTENTS)))
        untouched = a.get('intent') in ('deliberate_blank', 'untouched_default', 'not_shown', 'unspecified_blank')
        if untouched and _norm(a.get('value')):
            label = 'deliberate blank' if a['intent'] == 'deliberate_blank' else a['intent'].replace('_',' ')
            problems.append('answer %d is a %s but has a value' % (n, label))
        if not untouched and not _norm(a.get('value')):
            problems.append('answer %d (%s) has no value; mark it deliberate_blank if the blank is the test'
                            % (n, a['field']))
        try:
            key, label = answer_identity(a['field'], a.get('instance'))
        except SessionRefusal as e:
            problems.append('answer %d: %s' % (n, e))
            continue
        if label and not key[1]:
            key = (key[0], ('~' + label.casefold(),))
        if key in seen:
            problems.append('answer for %s appears twice; use allowed_navigation for a change' % _key_text(key))
        seen.add(key)
    bases = {}
    for k in seen:
        bases.setdefault(k[0], set()).add(k[1])
    for base, chains in bases.items():
        if len(chains) > 1 and () in chains:
            problems.append('%s is answered in several repeat instances; every answer needs its instance' % base)
    return problems


def brief_from_csv(case_inputs, case_id, attempt_id, form_url, *, origin, target=None, endpoint='end_screen',
                   mode='rehearsal', window_minutes=60, expectations_ref=None, allowed_navigation=None, field_map=None):
    """Build a brief straight from ``cases/case-inputs.csv`` (no YAML or probe folder in between).

    Required columns: case_id, field_path, value. Optional: instance, intent, label, relevance, order.
    """
    rows = []
    with Path(case_inputs).open(newline='', encoding='utf-8-sig') as stream:
        reader = csv.DictReader(stream)
        missing = {'case_id', 'field_path', 'value'} - set(reader.fieldnames or [])
        if missing:
            raise SessionRefusal('case_inputs_missing_columns: %s' % ', '.join(sorted(missing)))
        for row in reader:
            if row.get('case_id') == case_id:
                rows.append(row)
    if not rows:
        raise SessionRefusal('case_not_in_case_inputs')
    rows.sort(key=lambda r: float(r['order']) if _norm(r.get('order')) else 0)
    answers = []
    for r in rows:
        relevance = _norm(r.get('relevance')).lower()
        intent = _norm(r.get('intent')) or ('unspecified_blank' if not _norm(r.get('value')) else 'answer')
        if relevance == 'not_shown' and not _norm(r.get('intent')):
            intent = 'not_shown'
        if relevance and _norm(r.get('intent')) and (relevance == 'not_shown') != (intent == 'not_shown'):
            raise SessionRefusal('not_shown_relevance_and_intent_must_agree')
        answers.append({'field': r['field_path'], 'instance': _norm(r.get('instance')) or None,
                        'value': _norm(r.get('value')), 'intent': intent,
                        **({'expected_visibility': 'hidden'} if intent == 'not_shown' else {}),
                        'label_hint': _norm(r.get('label')) or None,
                        'scenario_relevant': relevance in ('scenario', 'scenario-relevant', 'scenario_relevant'),
                        'flexible_routine': relevance == 'routine' and intent == 'answer'})
    field_map_read = field_map is not None
    field_map_file = None
    if field_map is None:
        sibling = Path(case_inputs).with_name('field-map.json')
        try:
            field_map = _read(sibling)
            field_map_read = True
            field_map_file = sibling
        except (OSError, ValueError):
            field_map = {}
    from owner_language import finalization_notes, note_inventory
    inventory = (note_inventory(field_map) if field_map_read else
                 {'source':'neither','status':'not_read','notes':None})
    if field_map_file:
        inventory.update(file=field_map_file.name, sha256=_sha(field_map_file))
    elif field_map_read:
        inventory.update(provided_as='mapping', sha256=hashlib.sha256(
            json.dumps(field_map, sort_keys=True, ensure_ascii=False).encode()).hexdigest())
    fields = (field_map or {}).get('fields', field_map or {})
    if isinstance(fields, list): fields = {f.get('name', f.get('field')): f for f in fields}
    for answer in answers:
        info = fields.get(answer['field'], fields.get(answer['field'].rsplit('/', 1)[-1], {}))
        answer['identity_list'] = info.get('type', '').split(' ')[0] == 'enumerator'
    brief = {'format': BRIEF_FORMAT, 'case_id': case_id, 'attempt_id': attempt_id, 'form_url': form_url,
             'origin': origin, 'target': target, 'mode': mode, 'submission_permitted': mode == 'submission',
             'endpoint': endpoint, 'answers': answers, 'finalization_notes': finalization_notes(field_map or {}), 'allowed_navigation': [] if allowed_navigation is None else allowed_navigation,
             'finalization_note_inventory': inventory,
             'existing_identities_only': True, 'window_minutes': window_minutes,
             'expectations_ref': expectations_ref,
             'rules': ['Preserve the profile facts, test inputs and deliberate omissions. Record any plausible '
                                 'routine answer chosen for what the form actually asks.',
                       'An intended refusal is the result: record it, do not try another value.',
                       'Distinguish a deliberate blank, an untouched default and an entered answer.',
                       'Select or enter existing identities (for example an enumerator) only; creating one needs '
                       'separate authorization.',
                       'Never press Finish or Submit unless submission_permitted is true.',
                       'Stop honestly when a control is ambiguous or unavailable.']}
    problems = check_brief(brief)
    if problems:
        raise SessionRefusal('brief_invalid: ' + '; '.join(problems))
    return brief


# ----------------------------------------------------------------------------- session

class Session:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.meta_path = self.folder / 'session.json'
        self.steps_path = self.folder / 'steps.jsonl'
        self.result_path = self.folder / 'result.json'

    @classmethod
    def start(cls, brief_path, folder, known_values=None):  # known_values: retired in v0.4.14, accepted and ignored
        brief = _read(brief_path)
        problems = check_brief(brief)
        if problems:
            raise SessionRefusal('brief_invalid: ' + '; '.join(problems))
        folder = Path(folder)
        if folder.exists() and any(folder.iterdir()):
            raise SessionRefusal('session_folder_not_empty: start the recorder before saving evidence, or use a new empty session folder')
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(folder, 0o700)
        local_brief = folder / 'brief.json'
        _write(local_brief, brief, exclusive=True)
        meta = {'format': 'sfc-browser-session/1', 'case_id': brief['case_id'], 'attempt_id': brief['attempt_id'],
                'origin': brief['origin'], 'brief_sha256': _sha(local_brief), 'started': _now()}
        _write(folder / 'session.json', meta, exclusive=True)
        return cls(folder)

    # -- state
    def meta(self):
        return _read(self.meta_path)

    def brief(self):
        brief = _read(self.folder / 'brief.json')
        # Session.start writes sorted, indented JSON. Compare that representation so
        # editors can reformat a brief without invalidating its original content hash.
        # Earlier recorders wrote native newlines on Windows.
        canonical = json.dumps(brief, indent=2, sort_keys=True) + '\n'
        original_hash = self.meta()['brief_sha256']
        if all(hashlib.sha256(canonical.replace('\n', newline).encode()).hexdigest() != original_hash
               for newline in ('\n', '\r\n')):
            raise SessionRefusal('brief_changed_after_start')
        return brief

    def steps(self):
        if not self.steps_path.exists():
            return []
        return [json.loads(x) for x in self.steps_path.read_text(encoding='utf-8-sig').splitlines() if x.strip()]

    def closed(self):
        return self.result_path.exists()

    def _scan(self, record, planned_values=None):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from privacy_scan import scan_text
        values = {key: value for key, value in record.items()
                  if key not in (planned_values or {}) or _norm(value) != _norm(planned_values[key])}
        text = '\n'.join(str(v) for v in values.values() if isinstance(v, (str, int, float)))
        hits = {k for k in scan_text(text) if k in SAFE_SCAN}
        if hits:
            raise SessionRefusal('possible_secret_in_record: %s (describe it instead of copying it)'
                                 % ', '.join(sorted(hits)))

    def _evidence(self, evidence):
        refs = []
        for item in evidence or []:
            p = Path(item)
            p = p if p.is_absolute() else self.folder / p
            try:
                resolved = p.resolve(strict=True)
            except OSError:
                raise SessionRefusal('evidence_file_missing: use an existing path relative to --session, e.g. page.json; '
                                     'validate the file and retry the record only') from None
            if not resolved.is_relative_to(self.folder.resolve()) or not resolved.is_file():
                raise SessionRefusal('evidence_outside_session_folder')
            refs.append({'path': resolved.relative_to(self.folder.resolve()).as_posix(), 'sha256': _sha(resolved)})
        return refs

    # -- recording
    def step(self, action, **details):
        try:
            return self._step(action, **details)
        except SessionRefusal as refusal:
            field = details.get('field')
            if (field and action in ANSWER_ACTIONS and action != 'not_reached'
                    and self.meta_path.is_file() and not self.closed()):
                rejected = {'format': STEP_FORMAT, 'n': len(self.steps()) + 1, 'time': _now(),
                            'action': 'rejected_entry', 'attempted_action': action, 'field': field,
                            'instance': details.get('instance'), 'value': details.get('value'),
                            'observation': details.get('observation'), 'entered_as': details.get('entered_as'),
                            'method': details.get('method'), 'diagnostic': str(refusal)}
                try:
                    self._scan(rejected)
                except SessionRefusal:
                    raise refusal from None
                try:
                    rejected['evidence'] = self._evidence(details.get('evidence'))
                except SessionRefusal:
                    rejected['evidence'] = []
                self._append(rejected)
                refusal.step_number = rejected['n']
            raise

    def _step(self, action, *, field=None, instance=None, value=None, entered_as=None, method=None,
             observation=None, evidence=None, consulted=None, note=None, label=None, inspection=None,
             options_seen=None, question=None, value_state=None, retrospective=False, routine=False, corrects=None, reached_by=None, entered_by=None,
             at_form_end=False, screen_stage=None):
        if self.closed():
            raise SessionRefusal('session_closed')
        if action not in ACTIONS:
            raise SessionRefusal('unknown_action: one of %s' % ', '.join(sorted(ACTIONS)))
        brief = self.brief()
        prior = self.steps()
        record = {'format': STEP_FORMAT, 'n': len(prior) + 1, 'time': _now(), 'action': action,
                  'field': field, 'instance': _norm(instance) or None, 'label_seen': label,
                  'value': None if value is None else str(value), 'entered_as': entered_as, 'method': method,
                  'observation': observation, 'consulted': consulted, 'note': note, 'inspection': inspection,
                  'options_seen': _options(options_seen), 'question_seen': question,
                  'reached_by': reached_by, 'entered_by': entered_by, 'screen_stage': screen_stage,
                  'timestamp_basis': 'retrospective' if retrospective else 'recorded_at_call'}
        if reached_by is not None and reached_by not in ('snapshot', 'ax', 'screenshot', 'keyboard'):
            raise SessionRefusal('invalid_reached_by')
        if entered_by is not None and entered_by not in ('pointer', 'keyboard', 'form_input', 'script', 'tester'):
            raise SessionRefusal('invalid_entered_by')
        if at_form_end:
            if action != 'observe' or not observation:
                raise SessionRefusal('form_end_requires_page_observation')
            record['at_form_end'] = True
        record = {k: v for k, v in record.items() if v is not None}
        if corrects is not None:
            original = next((s for s in prior if s['n'] == corrects and s['action'] == 'rejected_entry'), None)
            if (not retrospective or not original or original['attempted_action'] != action or
                    not field or answer_identity(original['field'])[0][0] != answer_identity(field)[0][0] or
                    any(s.get('corrects') == corrects for s in prior)):
                raise SessionRefusal('correction_needs_original_rejected_step_and_same_question')
            record['corrects'] = corrects
        if retrospective:
            record['retrospective'] = True
        if value_state is not None and action != 'observe_value':
            raise SessionRefusal('value_state_requires_observe_value')
        if action == 'observe_value':
            if value_state not in ('observed', 'cleared', 'irrelevant', 'uncertain'):
                raise SessionRefusal('value_state_required: observed, cleared, irrelevant or uncertain')
            if (value_state == 'observed') != (value is not None and str(value) != ''):
                raise SessionRefusal('observed_value_required: use --value only with observed; use cleared for an empty control')
            record['value_state'] = value_state
        if routine and (action != 'answer' or not note or not _norm(value)):
            raise SessionRefusal('routine_entry_requires_value_and_rationale')
        ordinary_navigation = action == 'navigate' and value is None
        if action in ANSWER_ACTIONS and not field and not ordinary_navigation:
            raise SessionRefusal('field_required')
        if action == 'consult' and not consulted:
            raise SessionRefusal('consulted_source_required')
        if action in ('inspect', 'observe', 'observe_value', 'not_fillable', 'choice_missing', 'unconfirmed', 'not_reached') and not observation:
            raise SessionRefusal('observation_required')
        if action == 'choice_missing' and not question:
            raise SessionRefusal('question_required: give the question as shown on the page')
        if action == 'choice_missing' and inspection not in INSPECTION:
            raise SessionRefusal('inspection_required: complete (every option of the question was read) or '
                                 'incomplete (part of the question could not be read)')
        if action in ANSWER_ACTIONS and not ordinary_navigation:
            planned, key, label = resolve_answer(brief['answers'], field, instance, routine=routine)
            record['identity'] = _key_text(key)
            if label:
                record['instance_label'] = label
            reset = max((s['n'] for s in prior if s['action'] in ('start_over', 'select_language')
                         or (s['action'] == 'observe_value' and s.get('identity') == record['identity']
                             and s.get('value_state') in ('cleared', 'irrelevant'))), default=0)
            prior = [s for s in prior if s['n'] > reset]
            prior_keys = []
            for s in prior:
                if s['action'] == action and s.get('field'):
                    try:
                        prior_keys.append(resolve_answer(brief['answers'], s['field'], s.get('instance'))[1])
                    except SessionRefusal:
                        pass
        planned_values = {}
        if action in ('answer', 'choice_missing', 'unconfirmed', 'observe_value') and planned is not None:
            planned_values.update(value=planned['value'], prepared_value=planned['value'])
        if action == 'answer':
            if routine and planned and planned.get('intent') in ('not_shown', 'unspecified_blank'):
                record['prediction_observation'] = ('shown, contrary to prediction' if planned['intent'] == 'not_shown'
                                                    else 'shown; the planned blank had no stated intent')
            elif routine and planned is not None and (not planned.get('flexible_routine')
                    or planned.get('scenario_relevant') or planned.get('intent', 'answer') != 'answer'):
                raise SessionRefusal('routine_entry_cannot_change_a_fixed_answer')
            if planned is None and not routine:
                raise SessionRefusal('field_not_in_case: record an applicable routine answer with its rationale')
            if any(step['action'] == 'answer' and step.get('identity') == record['identity'] for step in prior) or key in prior_keys:
                raise SessionRefusal('already_answered: use navigate with an allowed change_answer')
            if not routine:
                if planned.get('intent', 'answer') in ('deliberate_blank', 'untouched_default', 'not_shown', 'unspecified_blank'):
                    raise SessionRefusal(f"{planned['intent']}: leave this field as planned")
                if _norm(value) != _norm(planned['value']):
                    raise SessionRefusal('answer_differs_from_case: the prepared value must be entered unchanged')
            record['intent'] = planned.get('intent', 'answer') if planned else 'answer'
            if routine:
                record['routine'] = True
                if planned is not None:
                    record['prepared_value'] = planned['value']
        elif action in ('choice_missing', 'unconfirmed'):
            if planned is None:
                raise SessionRefusal('field_not_in_case: only prepared answers are recorded')
            if value is not None and _norm(value) != _norm(planned['value']):
                raise SessionRefusal('answer_differs_from_case: the prepared value is kept unchanged')
            record['value'] = str(planned['value'])
            entered = [k for k in prior_keys_for(prior, brief, 'answer') if k == key]
            if entered:
                raise SessionRefusal('already_answered: this answer is already recorded as entered')
            if action == 'choice_missing' and any(k == key for k in prior_keys_for(prior, brief, 'choice_missing')):
                raise SessionRefusal('already_recorded: the missing choice is already recorded')
        elif action == 'leave_blank':
            if planned is None or planned.get('intent') != 'deliberate_blank':
                raise SessionRefusal('blank_not_planned: only a prepared deliberate blank may be left empty')
        elif action == 'leave_default':
            if planned is None or planned.get('intent') != 'untouched_default' or not observation:
                raise SessionRefusal('default_intent_and_observation_required')
            if any(step['action'] in ('answer', 'leave_blank') and step.get('identity') == record['identity']
                   for step in prior):
                raise SessionRefusal('field_already_changed')
        elif ordinary_navigation:
            record['navigation'] = 'back' if field else 'browse'
        elif action == 'navigate':
            allowed = []
            for n in brief.get('allowed_navigation') or []:
                try:
                    if n.get('action') == 'change_answer' and n.get('field') and resolve_answer(brief['answers'], n['field'], n.get('instance'))[1] == key:
                        allowed.append(n)
                except SessionRefusal:
                    pass
            if not allowed:
                raise SessionRefusal('navigation_not_in_case: going back or changing an answer is not specified')
            used = sum(step['action'] == 'navigate' and step.get('navigation') == 'change_answer'
                       and step.get('identity') == record['identity'] for step in prior)
            if used >= len(allowed):
                raise SessionRefusal('navigation_already_used')
            nav = allowed[used]
            if nav['action'] == 'change_answer' and _norm(value) != _norm(nav['new_value']):
                raise SessionRefusal('changed_answer_differs_from_case')
            if nav['action'] == 'back' and value is not None:
                raise SessionRefusal('back_does_not_take_value: record a separate observe_value step')
            record['navigation'] = nav['action']
            if nav['action'] == 'change_answer':
                planned_values['value'] = nav['new_value']
        elif action in ('focus', 'observe_value'):
            if planned is None:
                raise SessionRefusal('field_not_in_case: only prepared answers are recorded')
            if action == 'focus' and value is not None:
                raise SessionRefusal('focus_does_not_take_value: record a separate observe_value step')
        elif action == 'not_reached' and planned is None:
            raise SessionRefusal('not_reached_needs_planned_identity')
        elif action == 'submit' and brief['mode'] != 'submission' and not record.get('retrospective'):
            raise SessionRefusal('submission_not_permitted_in_rehearsal: record an accidental save with --retrospective')
        record['evidence'] = self._evidence(evidence)
        if corrects is not None and not record['evidence']:
            record['evidence'] = original['evidence']
        self._scan(record, planned_values)
        self._append(record)
        return record

    def _append(self, record):
        line = json.dumps(record, sort_keys=True)
        fd = os.open(self.steps_path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with os.fdopen(fd, 'a', encoding='utf-8') as stream:
            stream.write(line + '\n')
            stream.flush()
            os.fsync(stream.fileno())

    def disposition(self, action, *, observation, evidence=None):
        from setup_exclusivity import locked
        with locked(self.folder.resolve() / '.disposition-state'):
            return self._disposition(action, observation=observation, evidence=evidence)

    def _disposition(self, action, *, observation, evidence=None):
        if action not in ('start_over', 'discard_confirmed') or not self.closed() or not observation:
            raise SessionRefusal('closed_rehearsal_disposition_requires_action_and_observation')
        if self.brief()['mode'] != 'rehearsal': raise SessionRefusal('submission_cannot_be_discarded')
        event_id = hashlib.sha256((self.brief()['attempt_id'] + ':' + action).encode()).hexdigest()
        event = {'id': event_id, 'action': action, 'time': _now(), 'observation': observation,
                 'evidence': self._evidence(evidence), 'server_removal': 'unverified'}
        self._scan(event)
        path = (self.folder / 'disposition.jsonl').resolve()
        previous = [json.loads(line) for line in path.read_text(encoding='utf-8-sig').splitlines()] if path.exists() else []
        existing = next((e for e in previous if e.get('action') == action), None)
        if existing:
            event = existing
        else:
            fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            with os.fdopen(fd, 'a', encoding='utf-8') as stream:
                stream.write(json.dumps(event) + '\n'); stream.flush(); os.fsync(stream.fileno())
        # Bind a late discard to the same reserved attempt, without rewriting its outcome.
        from attempts import AttemptLedger
        for parent in self.folder.resolve().parents:
            if (parent / 'attempts.jsonl').is_file():
                ledger = AttemptLedger(parent / 'attempts.jsonl', {})
                attempt = ledger.attempts().get(self.brief()['attempt_id'])
                if attempt and attempt['case_id'] == self.brief()['case_id'] and attempt['route'] == 'browser':
                    ledger.disposition_event(attempt['attempt_id'], action, path.relative_to(parent).as_posix(), event_id=event_id)
                break
        return event

    def finish(self, outcome, *, reason=None, stop_field=None, stop_instance=None, stop_message=None,
               missing_capability=None):
        if self.closed():
            raise SessionRefusal('session_closed')
        if outcome not in OUTCOMES:
            raise SessionRefusal('unknown_outcome: one of %s' % ', '.join(sorted(OUTCOMES)))
        if outcome == 'stopped_missing_capability' and not missing_capability:
            raise SessionRefusal('name_the_missing_capability')
        brief = self.brief()
        steps = self.steps()
        planned, unresolved, summary = reconcile(brief, steps, stop_field=stop_field, stop_instance=stop_instance,
                                                 outcome=outcome)
        if outcome == 'refusal_observed' and not (stop_field and stop_message):
            raise SessionRefusal('refusal_needs_field_and_message')
        if outcome == 'stopped_unavailable_control' and not stop_field:
            raise SessionRefusal('unavailable_needs_field: name the question whose choice was not found')
        if outcome == 'end_reached' and brief['endpoint'] not in ('end_screen', 'before_finish', 'submission_confirmation'):
            raise SessionRefusal('case_endpoint_is_not_form_end: use stopped_at_endpoint')
        form_end = any(s.get('at_form_end') for s in steps)
        if outcome == 'end_reached' and brief['origin'] == 'live' and not form_end:
            raise SessionRefusal('form_end_page_observation_required')
        reached_end = outcome == 'end_reached'
        from collections import Counter
        timestamps = Counter(s.get('time') for s in steps)
        summary['steps_sharing_a_timestamp'] = sum(n for stamp,n in timestamps.items() if stamp and n > 1)
        summary['retrospective_steps'] = sum(s.get('retrospective',False) for s in steps)
        summary['timing_note'] = 'Timestamps record the recorder call; shared timestamps do not establish action pacing.'
        result = {'format': RESULT_FORMAT, 'case_id': brief['case_id'], 'attempt_id': brief['attempt_id'],
                  'mode': brief['mode'], 'origin': brief['origin'], 'outcome': outcome,
                  'infrastructure_failure': outcome in FAIL_OUTCOMES, 'reached_end': reached_end,
                  'case_endpoint_reached': outcome in ('end_reached', 'stopped_at_endpoint'),
                  'form_end_observed': form_end,
                  'post_save_text_observed': any(s.get('screen_stage') == 'after_save' and s.get('action') in ('observe', 'inspect', 'observe_value') for s in steps),
                  'submitted': False,  # the recorder never sends the form
                  'submission_action_recorded': any(s['action'] == 'submit' for s in steps),
                  'stop': ({'field': stop_field, 'instance': stop_instance, 'message': stop_message}
                           if stop_field or stop_message else None),
                  'reason': reason, 'missing_capability': missing_capability, 'planned_answers': planned,
                  'unresolved_entries': unresolved, 'answer_summary': summary,
                  'deviations': [], 'routine_entries': [s for s in steps if s.get('routine')],
                  'observations': [s for s in steps if s['action'] in ('observe', 'inspect', 'tool_error', 'not_fillable')],
                  'blocked_actions': [s for s in steps if s['action'] == 'blocked'],
                  'consultations': [s for s in steps if s['action'] == 'consult'],
                  'step_count': len(steps), 'steps_sha256': _sha(self.steps_path) if self.steps_path.exists() else None,
                  'brief_sha256': self.meta()['brief_sha256'], 'started': self.meta()['started'], 'finished': _now(),
                  'evidence_files': sorted({e['path'] for s in steps for e in s.get('evidence', [])}),
                  'evidence_kind': 'SIMULATED (invented page, not SurveyCTO)' if brief['origin'] == 'invented'
                                   else 'live SurveyCTO web form'}
        if brief.get('resource_notes'):
            result['resource_notes'] = brief['resource_notes']
        self._scan({'reason': reason or '', 'message': stop_message or '', 'cap': missing_capability or ''})
        from owner_language import finish_evidence
        result['finalization_notes'] = brief.get('finalization_notes', [])
        result['finalization_note_inventory'] = brief.get('finalization_note_inventory',
            {'source':'neither','status':'not_read','notes':None})
        result['finish_evidence'] = finish_evidence(result, steps)
        _write(self.result_path, result, exclusive=True)
        return result


# ----------------------------------------------------------------------------- window coordination

def wait_for(path, timeout, poll=0.5, abort=None):
    """Wait for a JSON file; return its content or None on timeout / abort file."""
    deadline = time.monotonic() + timeout
    path = Path(path)
    while time.monotonic() < deadline:
        if path.exists():
            try:
                return _read(path)
            except ValueError:
                pass
        if abort is not None and Path(abort).exists():
            return None
        time.sleep(poll)
    return None


def close_on_time_limit(folder, reason='window time limit reached before the case finished'):
    """Holder side: close an unfinished session so partial evidence is kept and labelled."""
    session = Session(folder)
    if session.closed():
        return _read(session.result_path)
    return session.finish('window_time_limit', reason=reason)


def main(argv=None):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    parser = argparse.ArgumentParser(description='Model-directed browser case record. No server contact.')
    sub = parser.add_subparsers(dest='command', required=True)
    b = sub.add_parser('brief-from-csv')
    b.add_argument('--case-inputs', required=True)
    b.add_argument('--case', required=True)
    b.add_argument('--attempt', required=True)
    b.add_argument('--url', required=True)
    b.add_argument('--origin', choices=('live', 'invented'), required=True)
    b.add_argument('--endpoint', default='end_screen')
    b.add_argument('--window-minutes', type=int, default=60)
    b.add_argument('--expectations-ref')
    b.add_argument('--out', required=True)
    b.add_argument('--field-map', type=Path)
    b.add_argument('--workbook', type=Path, help='Use survey rows from the supplied XLSForm for the brief')
    c = sub.add_parser('check-brief')
    c.add_argument('brief')
    s = sub.add_parser('start')
    s.add_argument('--brief', required=True)
    s.add_argument('--session', required=True)
    # Retired in v0.4.14: accepted, so that an older command still runs, and named in the result.
    s.add_argument('--known-values', help=argparse.SUPPRESS)
    w = sub.add_parser('wait-open')
    w.add_argument('--session', required=True)
    w.add_argument('--timeout', type=float, default=600)
    wc = sub.add_parser('wait-closed')
    wc.add_argument('--session', required=True)
    wc.add_argument('--timeout', type=float, default=600)
    st = sub.add_parser('step')
    st.add_argument('--session', required=True)
    st.add_argument('--action', required=True)
    for name in ('field', 'instance', 'value', 'entered-as', 'method', 'consulted', 'label',
                 'inspection', 'options-seen', 'question'):
        st.add_argument('--' + name)
    for name in ('observation', 'note'):
        group = st.add_mutually_exclusive_group()
        group.add_argument('--' + name)
        group.add_argument('--' + name + '-file', metavar='FILE',
                           help='Read UTF-8 text from FILE, or use - for standard input.')
    st.add_argument('--reached-by', choices=('snapshot', 'ax', 'screenshot', 'keyboard'))
    st.add_argument('--entered-by', choices=('pointer', 'keyboard', 'form_input', 'script', 'tester'))
    st.add_argument('--at-form-end', action='store_true')
    st.add_argument('--screen-stage', choices=('before_save', 'form_end', 'after_save'))
    st.add_argument('--evidence', action='append', help='file relative to --session')
    st.add_argument('--value-state', choices=('observed', 'cleared', 'irrelevant', 'uncertain'))
    st.add_argument('--routine', action='store_true', help='record a routine answer with a reason in --note')
    st.add_argument('--corrects', type=int, help='link a retrospective correction to a rejected step')
    st.add_argument('--retrospective', action='store_true', help='record an earlier UI action without repeating it')
    f = sub.add_parser('finish')
    f.add_argument('--session', required=True)
    f.add_argument('--outcome', required=True)
    for name in ('reason', 'stop-field', 'stop-instance', 'stop-message', 'missing-capability'):
        f.add_argument('--' + name)
    d = sub.add_parser('disposition')
    d.add_argument('--session', required=True)
    d.add_argument('--action', choices=('start_over', 'discard_confirmed'), required=True)
    d.add_argument('--observation', required=True)
    d.add_argument('--evidence', action='append')
    sub.add_parser('status').add_argument('--session', required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == 'brief-from-csv':
            fields = _read(args.field_map) if args.field_map else None
            if args.workbook:
                from openpyxl import load_workbook
                from verify_definition import rows
                book = load_workbook(args.workbook, read_only=True, data_only=True)
                try:
                    headings = list(next(book['survey'].values, ()))
                    fields = {'fields': [cells for _, cells in rows(book, 'survey') if cells.get('name')]}
                finally:
                    book.close()
                absent = [h for h in ('type', 'name') if h not in headings]
            brief = brief_from_csv(args.case_inputs, args.case, args.attempt, args.url, origin=args.origin,
                                   endpoint=args.endpoint, window_minutes=args.window_minutes,
                                   expectations_ref=args.expectations_ref, field_map=fields)
            if args.workbook and absent:
                # Without these headings nothing about the fields was read: unknown, not "none".
                brief['finalization_note_inventory'] = {
                    'source': 'workbook', 'status': 'not_read', 'notes': None, 'missing_headings': absent,
                    'reason': 'Row 1 of the survey sheet has no %s heading, so the form\'s fields could not be '
                              'read from the workbook. Whether the form has notes shown only after finalization '
                              'is unknown, not none. The brief was built without that list.'
                              % ' or '.join(repr(h) for h in absent)}
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            _write(args.out, brief, exclusive=True)
            out = {'brief': args.out, 'answers': len(brief['answers']), 'finalization_notes': brief['finalization_notes']}
            if brief['finalization_note_inventory'].get('reason'):
                out['finalization_note_inventory'] = brief['finalization_note_inventory']
        elif args.command == 'check-brief':
            problems = check_brief(_read(args.brief))
            out = {'usable': not problems, 'problems': problems}
            if problems:
                print(json.dumps(out, indent=2))
                return 2
        elif args.command == 'start':
            out = Session.start(args.brief, args.session).meta()
            if args.known_values:
                out['retired_options'] = [RETIRED_KNOWN_VALUES]
        elif args.command == 'wait-open':
            folder = Path(args.session)
            got = wait_for(folder / 'window-open.json', args.timeout, abort=folder / 'window-closed.json')
            out = got or {'open': False, 'closed': _read(folder / 'window-closed.json')
                          if (folder / 'window-closed.json').exists() else None,
                          'note': 'the access window did not open; do not open the form'}
        elif args.command == 'wait-closed':
            out = wait_for(Path(args.session) / 'window-closed.json', args.timeout) or {'closed': 'unknown'}
        elif args.command == 'step':
            stdin_text = None
            for name in ('observation', 'note'):
                source = getattr(args, name + '_file')
                if source == '-':
                    if stdin_text is None:
                        stdin_text = sys.stdin.buffer.read().decode('utf-8-sig')
                    setattr(args, name, stdin_text)
                elif source is not None:
                    setattr(args, name, Path(source).read_bytes().decode('utf-8-sig'))
            out = Session(args.session).step(args.action, field=args.field, instance=args.instance,
                                             value=args.value, entered_as=args.entered_as, method=args.method,
                                             observation=args.observation, evidence=args.evidence,
                                             consulted=args.consulted, note=args.note, label=args.label,
                                             inspection=args.inspection, options_seen=args.options_seen,
                                             question=args.question, value_state=args.value_state,
                                             retrospective=args.retrospective, routine=args.routine, corrects=args.corrects,
                                             reached_by=args.reached_by, entered_by=args.entered_by, at_form_end=args.at_form_end,
                                             screen_stage=args.screen_stage)
        elif args.command == 'disposition':
            out = Session(args.session).disposition(args.action, observation=args.observation, evidence=args.evidence)
        elif args.command == 'finish':
            out = Session(args.session).finish(args.outcome, reason=args.reason, stop_field=args.stop_field,
                                               stop_instance=args.stop_instance, stop_message=args.stop_message,
                                               missing_capability=args.missing_capability)
        else:
            s = Session(args.session)
            steps = s.steps()
            corrected = {step['corrects'] for step in steps if 'corrects' in step}
            out = {'meta': s.meta(), 'steps': len(steps), 'closed': s.closed(),
                   'rejected_entries': [step for step in steps
                                        if step['action'] == 'rejected_entry' and step['n'] not in corrected]}
    except SessionRefusal as exc:
        out = {'recorded':False, 'refused':str(exc),
               'next':'Check the recorded case and field, then correct the input or continue from its existing session.'}
        if hasattr(exc, 'step_number'):
            out['rejected_step'] = exc.step_number
        print(json.dumps(out, indent=2))
        return 2
    except (OSError, KeyError, ValueError, TypeError) as exc:
        print(json.dumps({'usable':False,'problems':[str(exc)],
                          'next':'Check the session folder and input format against the command help.'}))
        return 2
    print(json.dumps(out, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
