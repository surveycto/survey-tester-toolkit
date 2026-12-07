"""Check the owner-facing part of a report for tester jargon and unanswered finding questions.

  "<runtime python>" "<skill>/scripts/owner_language.py" report.md --out language.json

It prints a short summary; --out keeps the full result in a file and --json prints it.

The owner-facing part is everything before the evidence appendix (a heading containing
"Evidence" or "Technical detail", or an HTML <details> block). Technical terms are fine
in the appendix. Each finding in the owner part should say what was found, what it means
and the owner's action (which may be "No action needed for the behaviour tested").
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

JARGON = {
    'regression coverage': 'say which checks to repeat after the next form change, and name them',
    'regression probe': 'describe the check in ordinary words',
    'remote attachment bytes': 'say whether the file on the server was confirmed to be the same file supplied',
    'remote workbook bytes': 'say whether the form file on the server was confirmed to be the same file supplied',
    'evidence binding': 'say what was confirmed to match',
    'boundary exercised': 'say which values were tried (just below, at, just above the limit)',
    'route attribution': 'say which method produced the observation',
    'disposition': 'say whether the test session was confirmed removed from the server',
    'probe mode': 'say the answers were checked and then discarded, never submitted',
    'capture artifact': 'say what was seen and that the cause was not established',
    'technical probe': 'say this is a test of how the form handles an unusual entry',
}
LABELS = ('what we found', 'what this means', 'your action')
APPENDIX = re.compile(r'^(#+ .*(evidence|technical detail|appendix).*|<details.*)$', re.I | re.M)


def finalization_notes(field_map):
    fields = field_map.get('fields', field_map) if isinstance(field_map, dict) else field_map
    if isinstance(fields, dict):
        entries = fields.items()
    elif isinstance(fields, list):
        entries = ((f.get('name', f.get('field')), f) for f in fields if isinstance(f, dict))
    else:
        return []
    return [name for name, info in entries if isinstance(info, dict) and isinstance(name, str)
            and info.get('type') == 'note' and 'thankyou' in str(info.get('appearance', '')).split()]


def _without_quotes(text):
    """A message's own future tense/negation is not the observer's qualification."""
    output, quote = [], None
    for i, char in enumerate(text):
        if quote:
            internal_apostrophe = char == "'" and i > 0 and i+1 < len(text) and text[i-1].isalnum() and text[i+1].isalnum()
            if char == quote and not internal_apostrophe: quote = None
            output.append(' ')
        elif char in ('"','“') or char == "'" and (i==0 or not text[i-1].isalnum()):
            quote = '”' if char == '“' else char
            output.append(' ')
        else: output.append(char)
    return ''.join(output)


def _step_phase(step):
    explicit = step.get('screen_stage')
    if explicit in ('after_save', 'after_finish'): return 'after_save'
    if explicit in ('before_save', 'before_finish', 'form_end'): return 'before_save'
    text = _without_quotes(str(step.get('observation') or ''))
    # Older recorders did not carry a phase. Accept an affirmative recorded screen
    # observation, not a prediction that a message would appear after finalization.
    if (re.search(r"\bafter\b.{0,80}\b(?:sav(?:e|ing)|finish|submission)\b", text, re.I)
            and re.search(r'\b(?:page|screen) (?:showed|displayed)|\bappeared\b|\bI saw\b', text, re.I)
            and not re.search(r'\b(?:would|will|might)\b|not (?:seen|observed)', text, re.I)):
        return 'after_save'
    return None


def finish_evidence(result, steps=(), *, submission_confirmed=False):
    """Session progress is not proof that any particular closing message was seen."""
    if (submission_confirmed or result.get('post_save_text_observed') or result.get('past_finish')
            or any(_step_phase(o) == 'after_save' for o in (*steps, *result.get('observations', [])))):
        return 'past_finish'
    if result.get('submitted') or any(s.get('action') == 'submit' for s in steps):
        return 'finish_requested_outcome_unverified'
    if result.get('mode') == 'rehearsal' and result.get('submitted') is False:
        return 'stopped_before_finish'
    return 'unknown'


def note_inventory(field_map, *, source='field_map'):
    """Missing appearance metadata is unknown, not a verified empty note list."""
    fields = field_map.get('fields', field_map) if isinstance(field_map, dict) else field_map
    entries = list(fields.items()) if isinstance(fields, dict) else [
        (f.get('name', f.get('field')), f) for f in fields if isinstance(f, dict)]
    notes = finalization_notes(field_map)
    missing = [name for name, info in entries if info.get('type') == 'note' and 'appearance' not in info]
    complete = source == 'workbook' or (any('appearance' in info for _, info in entries) and not missing)
    result = {'source':source, 'status':'read', 'notes':notes if complete else None,
              'appearance_status':'complete' if complete else 'not_recorded' if not any(
                  'appearance' in info for _, info in entries) else 'incomplete'}
    if not complete:
        result.update(recorded_notes=notes, missing_appearance_fields=missing)
    return result


def closing_context(run, *, workbook=None, field_map=None):
    """Keep form inventory, progress and observations separate for every attempt."""
    run = Path(run).resolve()
    def optional_record(path):
        try: return json.loads(path.read_text(encoding='utf-8-sig'))
        except UnicodeDecodeError:
            issues.append({'reason':'invalid_utf8', 'file':path.name})
            return None
        except (OSError, ValueError): return None
    inventory = {'source':'neither', 'status':'not_read', 'notes':None}
    issues = []
    books = [Path(workbook)] if workbook else (sorted((run/'deploy').glob('*.xlsx')) or sorted(run.glob('*.xlsx')))
    if len(books) > 1:
        issues.append({'reason':'ambiguous_workbooks', 'candidates':[p.relative_to(run).as_posix() for p in books]})
    elif books:
        from openpyxl import load_workbook
        from verify_definition import rows
        fields = None
        try:
            book = load_workbook(books[0], read_only=True, data_only=False)
            try: fields = [cells for _, cells in rows(book, 'survey')]
            finally: book.close()
        except Exception as exc:  # a damaged workbook must not stop the report or the pack
            issues.append({'reason':'requested_workbook_unreadable' if workbook else 'workbook_unreadable',
                           'file':books[0].name, 'error_type':type(exc).__name__})
        if fields is not None:
            try:
                inventory = {**note_inventory(fields, source='workbook'), 'file':books[0].name,
                             'sha256':hashlib.sha256(books[0].read_bytes()).hexdigest()}
            except Exception as exc:  # the workbook was read; what failed is the reading of its notes
                issues.append({'reason':'note_inventory_failed_workbook_was_read', 'file':books[0].name,
                               'error_type':type(exc).__name__})
    else:
        issues.append({'reason':'no_workbook_found'})
    if inventory['source'] == 'neither':
        maps = [Path(field_map)] if field_map else [run/'cases/field-map.json', run/'field-map.json']
        for path in maps:
            data = optional_record(path)
            fields = data.get('fields',data) if isinstance(data,dict) else data
            valid = (isinstance(fields,dict) and all(isinstance(v,dict) for v in fields.values())
                     or isinstance(fields,list) and all(isinstance(v,dict) for v in fields))
            if valid:
                inventory = {**note_inventory(data), 'file':path.name,
                             'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
                break
            if field_map or path.exists():
                issues.append({'reason':'field_map_unreadable_or_invalid', 'file':path.name})
    inventory['issues'] = issues
    ledger = {}
    ledger_path = run / 'attempts.jsonl'
    if ledger_path.is_file():
        from attempts import AttemptLedger
        try:
            ledger = AttemptLedger(ledger_path, {}).attempts()
        except (KeyError, TypeError, ValueError, OSError) as error:
            detail = 'missing field ' + str(error) if isinstance(error, KeyError) else type(error).__name__
            raise ValueError(f'Invalid attempt ledger {ledger_path} ({detail}). Restore or reconcile the private ledger before building the report or return pack.') from None
    attempts = []
    paths = {p.parent for pattern in ('browser/**/result.json','browser/**/brief.json') for p in run.glob(pattern)}
    seen = set()
    for folder in sorted(paths, key=lambda p:(not (p/'result.json').is_file(),p)):
        result = optional_record(folder/'result.json') or {}
        brief = optional_record(folder/'brief.json') or {}
        aid, cid = result.get('attempt_id',brief.get('attempt_id')), result.get('case_id',brief.get('case_id'))
        if not aid: continue
        if (cid, aid) in seen: continue  # a preparation brief may also sit above the session folder
        seen.add((cid, aid))
        if any(brief.get(k) and result.get(k) and brief[k] != result[k] for k in ('attempt_id','case_id')):
            attempts.append({'case_id':cid,'attempt_id':aid,'finish_evidence':'unknown',
                             'screen_observations':[], 'identity_conflict':True})
            continue
        step_file = folder/'steps.jsonl'
        try: steps = [json.loads(line) for line in step_file.read_text(encoding='utf-8-sig').splitlines() if line.strip()]
        except UnicodeDecodeError:
            issues.append({'reason':'invalid_utf8', 'file':step_file.relative_to(run).as_posix()})
            steps = []
        except (OSError, ValueError): steps = []
        steps = [step for step in steps if all(not step.get(k) or step[k] == value
                 for k, value in (('attempt_id',aid),('case_id',cid)))]
        stored = ledger.get(aid, {})
        confirmed = stored.get('case_id') == cid and stored.get('submission') == 'confirmed'
        progress = finish_evidence(result, steps, submission_confirmed=confirmed)
        observations = []
        for step in steps:
            text = step.get('observation')
            if not text or step.get('action') in ('submit','consult'): continue
            phase = _step_phase(step)
            if phase is None:
                phase = 'before_save' if progress == 'stopped_before_finish' else 'unknown'
            observations.append({'phase':phase, 'phase_basis':'recorded' if step.get('screen_stage') else 'inferred_from_legacy_step', 'field':step.get('field'), 'text':text,
                                 'source':{'file':step_file.relative_to(run).as_posix(),'step':step.get('n')}})
        attempts.append({'case_id':cid,'attempt_id':aid,'finish_evidence':progress,
                         'storage_evidence':'confirmed_submission' if confirmed else 'not_established_here',
                         'finalization_note_inventory':result.get('finalization_note_inventory') or
                             brief.get('finalization_note_inventory') or {'source':'neither','status':'not_recorded','notes':None},
                         'screen_observations':observations})
    recorded = {a['attempt_id'] for a in attempts}
    for aid, stored in ledger.items():
        if stored.get('route') == 'browser' and aid not in recorded:
            confirmed = stored.get('submission') == 'confirmed'
            # A rehearsal whose outcome was recorded without a save stopped before Finish.
            known = ({'mode':'rehearsal','submitted':False} if stored.get('mode') == 'rehearsal'
                     and stored.get('outcome') not in (None, 'unknown') and stored.get('submission', 'none') == 'none' else {})
            attempts.append({'case_id':stored.get('case_id'), 'attempt_id':aid, 'summary':stored.get('summary'),
                             'finish_evidence':finish_evidence(known,submission_confirmed=confirmed),
                             'storage_evidence':'confirmed_submission' if confirmed else 'not_established_here',
                             'screen_observations':[],
                             'finalization_note_inventory':{'source':'neither','status':'not_recorded','notes':None}})
    return {'confirmed_cases':sorted({str(a.get('case_id')) for a in ledger.values()
                                      if a.get('submission') == 'confirmed' and a.get('case_id') is not None}),
            'finalization_notes':inventory['notes'] or inventory.get('recorded_notes', []),
            'finalization_note_inventory':inventory, 'finalization_notes_source':inventory['source'],
            'form_read':inventory['status']=='read', 'workbook_read':inventory['source']=='workbook',
            'browser_attempts':sorted(attempts, key=lambda a:(str(a['case_id']),str(a['attempt_id'])))}


CLOSING_NOTICE = 'A result with no closing advice is not verification of any closing claim; ok does not verify closing wording.'
CLOSING_QUESTION = 'For each statement about what a respondent saw or was told at the end, does one of these attempts support it?'
CLOSING_ACTION = "If not, write it as what the form's rules predict, or as not observed, and list it as still to check."


CLOSING_TOPIC = re.compile(r'\b(?:closing|thank.?you|disqualification|eligibility explanation)\b', re.I)
# Finish, finishing, finished, saving, submission; also "it was finished" and "the form was finished".
FINISH = (r'(?:(?:it|the (?:form|interview|case|survey)) (?:was|is|had been|has been) )?'
          r'(?:pressing |the )?(?:finish(?:ed|ing)?|save|saving|submission|submitting|finali[sz](?:ation|ing|ed))\b')


def before_finish_only(sentence):
    """A sentence that says plainly it describes what was seen before Finish, and nothing after it (v0.4.17, I-060)."""
    plain = _without_quotes(sentence)
    return (re.search(r'\bbefore ' + FINISH, plain, re.I) is not None
            and re.search(r'\b(?:after|once|when) ' + FINISH + r'|\bpost-finish\b', plain, re.I) is None)


def closing_advice(text, *, context=None):
    """Locate a topic, show recorded facts once, and leave interpretation to the reader."""
    locations, heading, qualified = [], None, False
    for n, block in enumerate(re.split(r'\n\s*\n', owner_part(text)), 1):
        for line in block.splitlines():
            if line.startswith('#'): heading = line.lstrip('#').strip()
        topical = [s for s in re.split(r'(?<=[.!?])\s+|\n', block) if CLOSING_TOPIC.search(s)]
        if topical and all(before_finish_only(s) for s in topical):
            qualified = True  # every mention is placed before Finish: no claim about what came after
        elif topical:
            locations.append({'paragraph':n,'heading':heading,'passage':block})
    context = context or {}
    if not locations and (qualified or not context.get('browser_attempts')): return []
    inventory = context.get('finalization_note_inventory', {'source':'neither','status':'not_read','notes':None})
    attempts = context.get('browser_attempts', [])
    lines = ['Closing-message review — recorded facts (not a wording verdict):']
    notes = inventory.get('notes')
    lines.append('Notes displayed only after Finish (thankyou appearance): ' +
                 (', '.join(notes) if notes else 'none in the read inventory' if notes == [] else 'not established') +
                 '. List source: ' + inventory['source'] + '; status: ' + inventory['status'] +
                 ('; file: ' + inventory['file'] if inventory.get('file') else '') + '.')
    if inventory.get('sha256'): lines.append('Inventory source SHA-256: ' + inventory['sha256'] + '.')
    if inventory.get('appearance_status') in ('not_recorded','incomplete'):
        lines.append('Field-map appearances are ' + inventory['appearance_status'].replace('_',' ') + '; this is not a verified empty note list.')
        if inventory.get('recorded_notes'): lines.append('Recorded finalization notes (incomplete inventory): ' + ', '.join(inventory['recorded_notes']) + '.')
    for issue in inventory.get('issues', []):
        lines.append('Inventory issue: ' + issue['reason'].replace('_',' ') +
                     ('; file: ' + issue['file'] if issue.get('file') else '') +
                     ('; candidates: ' + ', '.join(issue['candidates']) if issue.get('candidates') else '') + '.')
    if attempts and not any(a['finish_evidence'] == 'past_finish' for a in attempts):
        lines.append('No attempt in this run is recorded as having gone past Finish.')
    if not attempts: lines.append('No browser attempt evidence was read.')
    attempt_facts = []
    for attempt in attempts:
        lines.append('Case ' + str(attempt['case_id']) + '; attempt ' + str(attempt['attempt_id']) +
                     ': ' + attempt['finish_evidence'] + '; storage: ' + attempt.get('storage_evidence','not_established_here') + '.')
        if attempt.get('identity_conflict'): lines.append('  Brief/result identities conflict; observations are not attributed.')
        after = [o for o in attempt.get('screen_observations',[]) if o['phase'] == 'after_save']
        phase_bases = sorted({o['phase_basis'] for o in after if o.get('phase_basis')})
        if phase_bases:
            lines[-1] += ' Post-Finish phase basis: ' + ', '.join(phase_bases) + '.'
        attempt_facts.append({key:attempt[key] for key in
            ('case_id','attempt_id','finish_evidence','storage_evidence','identity_conflict','summary') if attempt.get(key) is not None} |
            {'phase_bases':phase_bases,'post_finish_observations':[{'field':o.get('field'),'source':o['source'],'phase_basis':o.get('phase_basis')} for o in after]})
        for observation in after:
            source = observation['source']
            lines.append('  Recorded post-Finish observation, step ' + str(source['step']) + ' (' + source['file'] + '; phase basis: ' + observation.get('phase_basis','recorded') + '). Read that step for the recorded message.')
        if not after: lines.append('  No post-Finish message observation recorded for this attempt.')
        if attempt.get('summary'):
            lines.append("  The session's case summary for this attempt: " + attempt['summary'] + '. Read it for what the closing screen showed.')
    lines.append('A saved record establishes what was stored; it does not establish a displayed message.')
    if locations:
        lines.append('Report discusses closing messages at: ' + '; '.join('paragraph ' + str(p['paragraph']) +
                     (' under "' + p['heading'] + '"' if p['heading'] else '') for p in locations) + '.')
    lines.extend([CLOSING_QUESTION,CLOSING_ACTION,CLOSING_NOTICE])
    return [{'facts':{'finalization_note_inventory':inventory,'browser_attempts':attempt_facts},
             'locations':locations, 'question':CLOSING_QUESTION,
             'if_unsupported':CLOSING_ACTION, 'text':'\n'.join(lines)}]


SAVED = re.compile(r'\b(?:saved|submitted)\b', re.I)
# "case P1", "cases P1, P2 and P9": the word case, then IDs holding a digit, as a list. Shared with cases_named.
CASE_LIST = r'\b(?i:cases?)\s+(?:[\w-]*\d[\w-]*,?\s+(?:(?i:and|or)\s+)?)*?'
CASE_TOKEN = r'[\w-]*\d[\w-]*'


def cases_named(text):
    """Case IDs the text presents as cases (v0.4.17, I-030): an ID holding a digit right after "case" or "cases", or in the
    list that follows, read as saved_claims reads a case ID of digits alone. Any other word is never taken for a case ID."""
    found = []
    for match in re.finditer(r'\b(?i:cases?)\s+((?:%s,?\s+(?:(?i:and|or)\s+)?)*%s)(?![\w-])' % (CASE_TOKEN, CASE_TOKEN), text):
        for case in re.findall(CASE_TOKEN, match.group(1)):
            if case not in found:
                found.append(case)
    return found
UNSETTLED = re.compile(r"\b(?:not|never|unconfirmed|unverified|cannot|whether|would|will|pending|uncertain|unknown)\b|n't\b", re.I)


def saved_claims(text, *, context=None):
    """Cases the report calls saved while the attempt record shows no confirmed save (v0.4.17, I-057). Advice only.
    A save confirmed on any route counts; a case ID of digits alone is matched only as "case 2"; each clause of a
    sentence is read on its own."""
    stored = {}
    for attempt in (context or {}).get('browser_attempts', []):
        if attempt.get('case_id') is not None:
            stored.setdefault(str(attempt['case_id']), set()).add(attempt.get('storage_evidence', 'not_established_here'))
    confirmed = set((context or {}).get('confirmed_cases') or ())
    found = {}
    for n, block in enumerate(re.split(r'\n\s*\n', text), 1):
        for sentence in re.split(r'(?<=[.!?;])\s+|\n', block):
            if not SAVED.search(sentence) or UNSETTLED.search(sentence):
                continue
            for case, evidence in stored.items():
                named = (r'(?<![\w-])' if re.search('[^0-9]', case) else
                         CASE_LIST) + re.escape(case)
                if ('confirmed_submission' not in evidence and case not in confirmed
                        and re.search(named + r'(?![\w-])', sentence)):
                    found.setdefault(case, []).append(n)
    return [{'case_id': case, 'paragraphs': sorted(set(where)),
             'text': ('The report calls case %s saved (paragraph %s), but its attempt record has no confirmed save. Bind the '
                      'save to its record first (browser_exchange.py phase-export or supplied-export), or say the save is not '
                      'confirmed.' % (case, ', '.join(map(str, sorted(set(where))))))}
            for case, where in sorted(found.items())]


def owner_part(text):
    m = APPENDIX.search(text)
    return text[:m.start()] if m else text


def check(text, *, context=None):
    part = owner_part(text)
    lower = part.lower()
    jargon = [{'term': t, 'advice': a, 'count': lower.count(t)} for t, a in JARGON.items() if t in lower]
    findings = re.split(r'(?m)^#{2,4} .*\bF-?\d+\b', part)[1:]
    missing = []
    for n, block in enumerate(findings, 1):
        b = block.lower()
        lacking = [label for label in LABELS if label not in b]
        if lacking:
            missing.append({'finding_block': n, 'missing_labels': lacking})
    claims = {
        'no defects': r'no defects',
        'the form is correct': r'(?:the )?form is correct',
        'ready to field': r'ready to field',
        'fully verified': r'fully verified',
        'all fields verified': r'all fields (?:were |are |have been )?verified',
    }
    negation = r"\b(?:not|cannot|can't|never|unable|without|unverified|no evidence)\b"
    sentences = re.split(r'[.!?]+|\n', lower)
    vague = [label for label, pattern in claims.items()
             if any(not re.search(negation, sentence[:match.start()])
                    for sentence in sentences for match in re.finditer(r'\b(?:' + pattern + r')\b', sentence))]

    advice = closing_advice(part, context=context)
    unbound = saved_claims(text, context=context)
    return {'jargon_in_owner_part': jargon, 'findings_missing_labels': missing, 'overclaims': vague,
            'saved_claims_without_record': unbound, 'closing_claim_advice': advice, 'closing_claim_notice': CLOSING_NOTICE,
            'ok': not jargon and not missing and not vague and not unbound}


def summary(result, out=None):
    """A few lines for the console; the detail stays in the --out file (v0.4.17, I-061)."""
    review = []
    if result['jargon_in_owner_part']:
        review.append('tester terms (' + ', '.join(j['term'] for j in result['jargon_in_owner_part']) + ')')
    if result['findings_missing_labels']:
        review.append('findings missing labels (' + '; '.join('finding %d: %s' % (m['finding_block'], ', '.join(m['missing_labels']))
                                                              for m in result['findings_missing_labels']) + ')')
    if result['overclaims']:
        review.append('overclaims (' + ', '.join(result['overclaims']) + ')')
    lines = ['Owner-language check: ' + ('review ' + '; '.join(review) + '.' if review else 'no tester terms, missing labels or overclaims.')]
    lines += [item['text'] for item in result['saved_claims_without_record']]
    for item in result['closing_claim_advice']:
        where = '; '.join('paragraph %d' % p['paragraph'] for p in item['locations']) or 'no paragraph, but browser attempts are recorded'
        lines.append('Closing messages: ' + where + '. ' + CLOSING_QUESTION)
    if not result['closing_claim_advice']:
        lines.append(CLOSING_NOTICE)
    lines.append('Details: ' + str(out) if out else 'Details: add --out FILE to keep them, or --json to print them.')
    return '\n'.join(lines)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Check the owner-facing language of a local report.')
    parser.add_argument('report', type=Path)
    parser.add_argument('--out', type=Path)
    parser.add_argument('--run', type=Path, help='Run folder if the report is stored elsewhere')
    parser.add_argument('--workbook', type=Path)
    parser.add_argument('--field-map', type=Path)
    parser.add_argument('--json', action='store_true', help='print the full result instead of the short summary')
    args = parser.parse_args()
    try:
        context = closing_context(args.run or args.report.parent, workbook=args.workbook, field_map=args.field_map)
        result = check(args.report.read_text(encoding='utf-8'), context=context)
        result['closing_context'] = context
    except (OSError, UnicodeError):
        parser.error('could not read the report file')
    except ValueError as error:
        parser.exit(2, str(error) + '\n')
    if args.out:
        import hashlib
        result['report_sha256'] = hashlib.sha256(args.report.read_bytes()).hexdigest()
        args.out.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result, indent=2) if args.json else summary(result, args.out))
    # A readable report was checked. Editorial findings are advisory.
