"""Case, attempt, interview-session and access-window accounting from attributable records.

Terms (see references/operation-ledger.md):
- A **case** is a planned test. An **attempt** is one invocation intended to exercise it.
- An attempt may open an **interview session** on the server, or not. A value the tool refuses
  locally never reaches SurveyCTO, but the interview may already have been opened.
- A **warm-up continuation** belongs to the opening it continues; it is not another session.
- An **access window** is a temporary settings state; it is neither a case nor an interview.
- Reaching an end screen is not a submission. A discard request or Start over is not a
  confirmed disposition.

Counts are derived only from records that attribute an event to an attempt. When the
records cannot settle a number, the known count and the open question are both reported.
"""
from collections import Counter
import re
import json
from pathlib import Path


def browser_session(steps):
    """Opening and abandonment evidence for one browser case from its steps.jsonl events."""
    events = [s.get('event', s.get('action')) for s in steps]
    # Older step records used an ordinary navigation step and named its action
    # in the note. Observing a page opened after Start over is not another use.
    start_over_uses = sum(event == 'start_over' or (
        event == 'navigate' and re.match(r'^start over (?:use|used)\b', str(step.get('note', '')), re.I) is not None)
        for step, event in zip(steps, events))
    page_seen = any(s.get('action') in ('answer','inspect','observe','observe_value','choice_missing') for s in steps)
    posted = [s for s in steps if s.get('event') == 'page_sent']
    refused_at = next((i for i, s in enumerate(steps) if s.get('event') == 'refused'), None)
    last_entry = None
    if refused_at is not None:
        before = steps[:refused_at]
        entered = [i for i, s in enumerate(before) if s.get('event') == 'entered']
        if entered:
            i = entered[-1]
            sent_after = any(s.get('event') == 'page_sent' and steps[i].get('column') in json.dumps(s.get('answers'))
                             for s in before[i + 1:])
            last_entry = {'column': steps[i].get('column'), 'value': steps[i].get('value'),
                          'answers_request_seen_after_entry': sent_after}
    return {
        'opened': 'opened' in events or page_seen,
        'session': 'opened' if posted or page_seen else ('unknown' if 'opened' in events else 'none'),
        'answers_requests': len(posted),
        'reached_end': 'end_reached' in events,
        'start_over_used': bool(start_over_uses),
        'start_over_uses': start_over_uses,
        'blank_form_after_start_over': events.count('blank_form_confirmed') > 1,
        'refusal_entry': last_entry,
        'discard': 'start_over_used' if start_over_uses else 'unknown',
        'disposition': 'unverified',
        'note': ('Start over showed a blank form. Whether that blank form created another server interview is '
                 'not recorded.' if events.count('blank_form_confirmed') > 1 else None),
    }


def reconcile(attempts, *, browser=None, windows=0):
    """Attempt-level ledger rows and session counts with explicit uncertainty."""
    browser = browser or {}
    rows, opened, unknown, none, continuations = [], 0, 0, 0, 0
    attempts = list(attempts)
    occurrences = Counter((a['case_id'], a['route']) for a in attempts)
    unknown_discards = 0
    start_over_uses = 0
    for a in attempts:
        cid, route = a['case_id'], a['route']
        evidence = browser
        ev = evidence.get(a['attempt_id'])
        if ev is None and occurrences[cid, route] == 1:
            ev = evidence.get(cid)
        ev = ev or {}
        session = ev.get('session', a.get('session', 'unknown'))
        if session == 'unknown' and a.get('reached_form') is True:
            session = 'opened'  # The form was seen, as when a step record shows a page.
        if a.get('submission') == 'confirmed' and a.get('instance_id'):
            session = 'opened'
        opened += session == 'opened'
        unknown += session == 'unknown'
        none += session == 'none'
        continued = ev.get('continuations', a.get('continuations', 0)) or 0
        continuations += continued
        # Missing recorder events cannot contradict a positive ledger entry.
        recorded = {value for value in (a.get('discard'), ev.get('discard'))
                    if value not in (None, 'unknown', 'requested_per_tool_unrecorded')}
        if ev.get('start_over_used'):
            discard = 'start_over_used'
        elif len(recorded) == 1:
            discard = recorded.pop()
        elif recorded and 'not_requested' not in recorded:
            discard = 'requested_best_effort'
        else:
            discard = 'unknown'
        if (discard == 'unknown' and session != 'none'
                and a.get('outcome') in ('completed', 'failed')
                and a.get('submission', 'none') in ('none', 'refused')
                and not (a.get('submission_started_at') and a.get('submission') != 'refused')):
            unknown_discards += 1
        if route == 'browser':
            start_over_uses += max(ev.get('start_over_uses', 0), int(discard == 'start_over_used'))
        rows.append({'attempt_id': a['attempt_id'], 'case_id': cid, 'route': route, 'mode': a.get('mode'),
                     'local_rejection': ev.get('local_rejection') or a.get('local_rejection'),
                     'session': session, 'continuations': continued,
                     'reached_end': ev.get('reached_end', a.get('stage', '') in ('probed:', 'rehearsed_to_end', 'end_reached')),
                     'submission': a.get('submission', 'none'),
                     'discard': discard,
                     'disposition': 'unverified'})
    extra = [cid for cid, ev in browser.items() if ev.get('blank_form_after_start_over')]
    counts = {
        'attempts': len(attempts),
        'sessions_opened_attributable': opened,
        'attempts_without_session': none,
        'attempts_session_unknown': unknown,
        'warmup_continuations_not_counted_as_sessions': continuations,
        'access_windows': windows,
        'browser_start_over_uses': start_over_uses,
        'discard_or_start_over_requested': sum(1 for r in rows if r['discard'] in (
            'requested_best_effort', 'requested_per_tool_unrecorded', 'start_over_used')),
        'discard_unknown': unknown_discards,
        'disposition_confirmed': 0,
        'possible_additional_sessions': len(extra),
    }
    noun = 'session was' if opened == 1 else 'sessions were'
    statement = f'At least {opened} interview {noun} opened (one per attributable opening).'
    if unknown:
        noun = 'attempt has' if unknown == 1 else 'attempts have'
        statement += f' {unknown} {noun} unknown opening evidence.'
    if extra:
        noun = 'action' if len(extra) == 1 else 'actions'
        statement += f' {len(extra)} Start over {noun} left a blank form with no recorded server session.'
    statement += " No session's final disposition was confirmed."
    return {'rows': rows, 'counts': counts, 'statement': statement}


def load_jsonl(path):
    return [json.loads(x) for x in Path(path).read_text(encoding='utf-8-sig').splitlines() if x.strip()]


def refusal_source(steps):
    """Where a browser refusal came from, as far as the step log can tell.

    - ``page_before_sending``: the page was posting answers during this case (so the recorder
      was working) and posted none carrying the refused value before the message appeared.
    - ``not_established``: an answers request carrying the value was sent, or no answers
      requests were recorded at all; page versus server is then unresolved.
    """
    ev = browser_session(steps)
    entry = ev['refusal_entry']
    if entry is None:
        return None
    if ev['answers_requests'] and not entry['answers_request_seen_after_entry']:
        return {'source': 'page_before_sending', 'field': entry['column'], 'value': entry['value'],
                'reading': 'The page refused the typed value before sending it. Whether SurveyCTO\'s server would '
                           'also refuse it is not established.'}
    return {'source': 'not_established', 'field': entry['column'], 'value': entry['value'],
            'reading': 'The record does not show whether the page or the server refused the value.'}
