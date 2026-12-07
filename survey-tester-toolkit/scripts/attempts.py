"""Durable attempt reservations with route-specific budgets, for resumable runs.

Append-only JSONL with fsync. A reservation is written before any request is
dispatched. On resume, completed attempts carry forward and are never repeated;
a reservation without an outcome is an unknown state and stops that case/route
until it is reconciled. This module performs no execution itself and has no
command line: the setup journal commands (setup_handoff.py reserve and record,
browser_exchange.py begin, observe and phase-export) write attempts.jsonl.
"""
import json
import os
from pathlib import Path
from uuid import uuid4

from routes import ROUTES, MODES, included

OUTCOMES = {'completed', 'failed_before_form', 'failed', 'uncertain_opening', 'uncertain_submission'}
TESTER_ENTRY = ('tester', 'assistant_and_tester')
# Records store the role, never a product name. Records written before v0.4.15 say claude; they are still read.
OLD_ROLE_SPELLINGS = {'claude': 'assistant', 'claude_and_tester': 'assistant_and_tester'}
STOPS = {'uncertain_opening', 'uncertain_submission', 'unknown'}


def role(value):
    """Who entered or saved, as a role, whichever spelling the record or the command used."""
    return OLD_ROLE_SPELLINGS.get(value, value)


class AttemptError(ValueError):
    """Fixed local reason."""


def no_save_attempt(row):
    return (row.get('submission', 'none') == 'none' and not row.get('submission_started_at')
            and row['outcome'] in ('failed', 'failed_before_form'))


def save_moment_known(row):
    """Whether the recorded interval is a Save that the assistant operated and watched.

    For a save the tester pressed, the interval only says when they were asked and when they answered.
    It can list candidate rows; it can never choose one.
    """
    entered, saved = role(row.get('entered_by')), role(row.get('saved_by'))
    if saved == 'tester':
        return False
    return not entered or entered == 'assistant_and_tester' and saved == 'assistant'


def inferred_key(row):
    """A confirmed key chosen by time, as distinct from one shown on screen or stated with evidence."""
    return row.get('submission') == 'confirmed' and (row.get('phase_export') or {}).get('method') == 'time_window'


def doubtful_match(row):
    """A record attributed by time although the tester pressed Save."""
    return inferred_key(row) and not save_moment_known(row)


def shown_key(row):
    """A key shown by the site, or confirmed with evidence. Neither time nor a statement replaces it."""
    return None if inferred_key(row) else row.get('instance_id') or row.get('pending_instance_id')


def own_key(row):
    """The key to look for: recorded, shown, or identified by the tester while its row has yet to arrive."""
    return (row.get('instance_id') or row.get('pending_instance_id')
            or (row.get('stated_record') or {}).get('instance_id'))


def withdrawn_keys(row):
    return {item['instance_id'] for item in row.get('withdrawn_matches', [])}


class AttemptLedger:
    def __init__(self, path, budgets):
        """``budgets``: {route: {'attempts_per_case': int}} from the authorized plan."""
        self.path = Path(path)
        # Older plans can also contain budgets for routes this edition cannot run.
        budgets = {route: budget for route, budget in budgets.items() if included(route)}
        for route, budget in budgets.items():
            if route not in ROUTES or type(budget.get('attempts_per_case')) is not int or budget['attempts_per_case'] < 1:
                raise AttemptError('invalid_route_budget')
        self.budgets = budgets

    def _events(self):
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text(encoding='utf-8-sig').splitlines() if line.strip()]

    def _append(self, event):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with os.fdopen(fd, 'a', encoding='utf-8') as stream:
            stream.write(json.dumps(event, sort_keys=True) + '\n')
            stream.flush()
            os.fsync(stream.fileno())

    def attempts(self):
        state = {}
        for event in self._events():
            aid = event['attempt_id']
            if event['event'] == 'reserved':
                state[aid] = {**event, 'outcome': 'unknown'}
            elif aid in state:
                state[aid].update({k: v for k, v in event.items() if k not in ('event',)})
        return state

    def status(self, case_id, route, mode=None):
        rows = list(self.attempts().values())
        mine = [a for a in rows if a['case_id'] == case_id and a['route'] == route and (mode is None or a['mode'] == mode)]
        if mode == 'submission' and len(mine) == 1 and (mine[0].get('submission') == 'refused' or route == 'browser' and no_save_attempt(mine[0])
                or mine[0]['outcome'] == 'failed_before_form'):
            return 'eligible'
        if any(a['outcome'] == 'completed' or a.get('submission') in ('reported', 'arrived', 'confirmed') for a in mine):
            return 'completed'
        if any(a['outcome'] in STOPS and a['mode'] != 'rehearsal' for a in mine):
            return 'stopped_unresolved'
        if sum(a['outcome'] != 'failed_before_form' and not (a['mode'] == 'rehearsal' and a['outcome'] in STOPS) for a in mine) >= self.budgets.get(route, {}).get('attempts_per_case', 0):
            return 'budget_exhausted'
        return 'eligible'

    def reserve(self, case_id, route, mode, *, authorization, deployed_version=None, target=None, supersedes=None, case_inputs_sha256=None, setup_link=None):
        """Bind each attempt to its own deployed version and the same authorized form and group."""
        if supersedes is not None and (not isinstance(supersedes, dict) or not supersedes.get('finding_id') or not supersedes.get('change')):
            raise AttemptError('predecessor_finding_and_change_required')
        if not included(route):
            raise AttemptError('route_not_included_in_edition')
        if route not in self.budgets:
            raise AttemptError('route_not_authorized')
        if mode not in MODES:
            raise AttemptError('unknown_mode')
        if not authorization:
            raise AttemptError('authorization_reference_required')
        if target:
            for row in self.attempts().values():
                prior_target = row.get('target') or {}
                for key in ('origin', 'server', 'form_id', 'group_id', 'group_path'):
                    if prior_target.get(key) is not None and target.get(key) is not None and prior_target[key] != target[key]:
                        raise AttemptError('target_changed_during_execution: start a separately authorized run for the new target')
        status = self.status(case_id, route, mode)
        # A browser rehearsal is bounded by the approved rehearsal total, which setup_handoff.py reserve checks.
        # status() still identifies completed work for an ordinary resume.
        if status != 'eligible' and not (route == 'browser' and mode == 'rehearsal'):
            raise AttemptError({'completed': 'case_already_completed', 'stopped_unresolved': 'unresolved_prior_attempt',
                                'budget_exhausted': 'route_budget_exhausted',
                                'saved_on_other_route': 'case_saved_on_other_route'}[status])
        number = sum(1 for a in self.attempts().values() if a['case_id'] == case_id and a['route'] == route) + 1
        aid = '%s-B-%d-%s' % (case_id, number, uuid4().hex[:8])
        event = {'event': 'reserved', 'attempt_id': aid, 'case_id': case_id, 'route': route,
                 'mode': mode, 'number': number, 'authorization': authorization}
        if deployed_version is not None:
            event['deployed_version'] = str(deployed_version)
        if target is not None:
            if not isinstance(target, dict) or target.get('version') != event.get('deployed_version'):
                raise AttemptError('attempt_target_version_mismatch')
            event['target'] = target
        if setup_link:
            event['setup_link'] = setup_link
        if case_inputs_sha256:
            event['case_inputs_sha256'] = case_inputs_sha256
        if supersedes: event['supersedes'] = supersedes
        if route == 'browser':
            from run_record import open_window_check
            folder = open_window_check(self.path.parent)
            if folder: event['browser_folder_check'] = folder
        self._append(event)
        return aid

    def record(self, attempt_id, outcome, *, evidence=(), reached_form=None, submission='none', stage=None,
               delivered=None, local_rejection=None, session=None, continuations=0, discard=None,
               instance_id=None, input_changes=None, summary=None, entered_by=None):
        """Record an attempt's outcome.

        Accounting fields (all optional, all evidence-based):
        - ``delivered``: the values actually sent or typed, as recorded.
        - ``local_rejection``: the tool refused a value before sending it (the value never reached SurveyCTO).
        - ``session``: interview-opening evidence: ``opened`` (attributable record), ``none`` (nothing was
          opened), or ``unknown``. A locally rejected value does not prove that no interview was opened.
        - ``continuations``: warm-up continuation requests inside this attempt's opening (not new openings).
        - ``discard``: ``requested_best_effort``, ``start_over_used``, ``not_requested`` or ``unknown``. A
          discard request is not a confirmed disposition; disposition stays ``unverified`` here.
        - ``instance_id``: the submission's instance ID when a submission was confirmed.
        - ``input_changes``: [{field, planned, delivered, reason, authorization}] when delivery differs from plan.
        - ``summary``: run-relative path of the session's own free-text summary of the interview.
        - ``entered_by``: ``tester`` or ``assistant_and_tester`` when the tester entered the answers, or some of them.
        """
        entered_by = role(entered_by)
        if outcome not in OUTCOMES:
            raise AttemptError('unknown_outcome: choose ' + ', '.join(sorted(OUTCOMES)))
        if submission not in ('none', 'requested_unconfirmed', 'confirmed', 'reported', 'arrived', 'uncertain', 'refused'):
            raise AttemptError('unknown_submission_state')
        if session not in (None, 'opened', 'none', 'unknown'):
            raise AttemptError('unknown_session_state')
        if discard not in (None, 'requested_best_effort', 'start_over_used', 'not_requested', 'unknown'):
            raise AttemptError('unknown_discard_state')
        if submission == 'confirmed' and not instance_id:
            raise AttemptError('confirmed_submission_needs_instance_id')
        if entered_by not in (None, *TESTER_ENTRY):
            raise AttemptError('unknown_entered_by')
        if type(continuations) is not int or continuations < 0:
            raise AttemptError('invalid_continuations')
        if attempt_id not in self.attempts():
            raise AttemptError('attempt_not_reserved')
        if outcome == 'failed_before_form':
            reached_form = False
        event = {'event': 'outcome', 'attempt_id': attempt_id, 'outcome': outcome,
                 'evidence': list(evidence), 'reached_form': reached_form,
                 'submission': submission, 'stage': stage}
        extra = {'delivered': delivered, 'local_rejection': local_rejection, 'session': session,
                 'continuations': continuations or None, 'discard': discard, 'instance_id': instance_id,
                 'input_changes': input_changes, 'summary': summary, 'entered_by': entered_by}
        event.update({k: v for k, v in extra.items() if v is not None})
        if session is not None or discard is not None:
            event['disposition'] = 'unverified'
        self._append(event)

    def entry_event(self, attempt_id, entered_by):
        entered_by = role(entered_by)
        if entered_by not in TESTER_ENTRY:
            raise AttemptError('unknown_entered_by')
        self._append({'event': 'entry', 'attempt_id': attempt_id, 'entered_by': entered_by})

    def state_key(self, attempt_id, instance_id, evidence, sha256):
        """Keep the key the tester identified until an export holds its row. A later statement replaces it."""
        stated = {'instance_id': instance_id, 'evidence': evidence, 'sha256': sha256}
        if self.attempts()[attempt_id].get('stated_record') != stated:
            self._append({'event': 'stated_key', 'attempt_id': attempt_id, 'stated_record': stated})

    def withdraw_inferred(self, attempt_id, reason):
        """Reopen a save whose record was chosen by time. The earlier inference stays in the history."""
        row = self.attempts()[attempt_id]
        if not inferred_key(row):
            raise AttemptError('no_inferred_match_to_withdraw')
        item = {'instance_id': row['instance_id'], 'phase_export': row['phase_export'], 'reason': reason}
        self._append({'event': 'submission', 'attempt_id': attempt_id, 'submission': 'reported',
                      'submission_stage': 'match_withdrawn', 'instance_id': None, 'phase_export': None,
                      'outcome': row['outcome'] if row.get('stage') else 'unknown',
                      'withdrawn_matches': [*row.get('withdrawn_matches', []), item]})

    def never_began(self, attempt_id, evidence):
        row = self.attempts().get(attempt_id)
        if not row or row.get('outcome') != 'unknown' or row.get('submission', 'none') != 'none' or row.get('submission_started_at'):
            raise AttemptError('attempt_already_began: reconcile the existing attempt before considering another')
        self.record(attempt_id, 'failed_before_form', reached_form=False, evidence=[evidence], stage='never_began')
        return {'attempt_id': attempt_id, 'status': 'never_began'}

    def disposition_event(self, attempt_id, action, evidence, event_id=None):
        attempt = self.attempts().get(attempt_id)
        if not attempt or attempt.get('mode') != 'rehearsal' or attempt.get('submission', 'none') != 'none':
            raise AttemptError('disposition_requires_own_unsubmitted_rehearsal')
        if action not in ('start_over', 'discard_confirmed'):
            raise AttemptError('unknown_disposition_action')
        if event_id and any(e.get('disposition_id') == event_id for e in self._events()):
            return
        self._append({'event': 'disposition', 'attempt_id': attempt_id, 'discard': 'start_over_used',
                      'disposition_id': event_id,
                      'discard_confirmation': 'page_confirmed' if action == 'discard_confirmed' else 'requested',
                      'disposition': 'unverified', 'disposition_evidence': evidence})

    def submission_event(self, attempt_id, state, **evidence):
        """Append a submission event while the caller holds the shared target lock."""
        attempt = self.attempts()[attempt_id]
        current = attempt.get('submission', 'none')
        if (state, current) not in {('uncertain', 'none'), ('uncertain', 'uncertain'),
                                    ('confirmed', 'uncertain'), ('refused', 'uncertain'),
                                    ('reported', 'uncertain'), ('reported', 'reported'),
                                    ('arrived', 'reported'), ('arrived', 'uncertain'),
                                    ('confirmed', 'reported'), ('confirmed', 'arrived')}:
            raise AttemptError('submission_already_started_or_resolved')
        if state == 'confirmed' and any(row.get('instance_id') == evidence.get('instance_id')
                                        for row in self.attempts().values()
                                        if row['attempt_id'] != attempt_id):
            raise AttemptError('duplicate_submission_instance_id')
        self._append({'event': 'submission', 'attempt_id': attempt_id, 'submission': state, **evidence})

    def resume_plan(self, planned):
        """``planned``: [(case_id, route)]. Returns carried-forward, eligible and blocked work."""
        result = {'carried_forward': [], 'eligible': [], 'blocked': []}
        marker = self.path.parent / 'browser-private/revision-pending.json'
        if marker.exists():
            result['report_revision_pending'] = {'evidence': str(marker.relative_to(self.path.parent)),
                                                 'next': json.loads(marker.read_text(encoding='utf-8-sig'))['next']}
        for case_id, route in planned:
            status = self.status(case_id, route)
            key = {'completed': 'carried_forward', 'eligible': 'eligible'}.get(status, 'blocked')
            result[key].append({'case_id': case_id, 'route': route, 'status': status})
        return result
