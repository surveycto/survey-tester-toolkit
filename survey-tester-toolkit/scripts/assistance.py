"""Classify setup history, assistance and approvals; keep conflicting records visible.

An entry: {"id", "when", "stage", "what", "kind"?, "status"?, "claims": {key: value}?, "source"}.

Kinds:
- setup_state: an expected first-install state (not configured, runtime missing). Not a failure.
- user_choice: a decision the user made (prefix, excluded case, zero submissions).
- authorization / scope_revision: approvals and changes of approved scope.
- operator_error: a mistake by the assistant or operator (for example a wrong command flag).
- package_defect: the package itself behaved wrongly.
- execution_failure: a live or local step failed for another reason.
- assistance: extra help that was needed to make the workflow work.
"""
from collections import defaultdict

SETUP_STATUSES = {'configuration_required', 'runtime_not_installed', 'playwright_not_installed',
                  'account_configuration_required', 'account_profile_unavailable', 'profile_pending',
                  'group_selection_pending', 'target_configuration_required', 'group_discovery_required'}
BLOCKED_STATUSES = {'unresolved_access_marker'}
KINDS = {'blocked_state', 'setup_state', 'user_choice', 'authorization', 'scope_revision', 'operator_error', 'package_defect',
         'execution_failure', 'assistance'}


def classification_statuses(entry):
    raw = entry.get('status') or []
    statuses = {raw} if isinstance(raw, str) else set(raw)
    # Progress describes the entry's lifecycle and can accompany any kind.
    return statuses - {'open', 'pending', 'resolved', 'closed', 'done'}


def classify(entry):
    kind = entry.get('kind')
    if kind == 'failure':
        return 'execution_failure'
    if kind in KINDS:
        return kind
    statuses = classification_statuses(entry)
    if statuses and statuses <= SETUP_STATUSES:
        return 'setup_state'
    if statuses and statuses <= BLOCKED_STATUSES:
        return 'blocked_state'
    return 'unclassified'


def review(entries):
    """Return classified entries, counts, and conflicts between records about the same claim."""
    out, claims = [], defaultdict(list)
    for e in entries:
        kind = classify(e)
        out.append({**e, 'kind': kind, 'is_failure': kind in ('operator_error', 'package_defect',
                                                              'execution_failure')})
        for key, value in (e.get('claims') or {}).items():
            claims[key].append({'entry': e['id'], 'value': value, 'source': e.get('source')})
    conflicts = []
    for e in out:
        statuses = classification_statuses(e)
        if statuses and statuses<=SETUP_STATUSES and e['kind']!='setup_state':
            conflicts.append({'claim':'classification','entry':e['id'],'given_kind':e['kind'],
                              'reading':'All statuses describe setup state; preserve the recorded choice and reconcile its classification.'})
        elif statuses and statuses<=BLOCKED_STATUSES and e['kind']!='blocked_state':
            conflicts.append({'claim':'classification','entry':e['id'],'given_kind':e['kind'],
                              'reading':'An unresolved access marker establishes a blocked state, not a failed action in this run. Preserve the original classification and reconcile its evidence.'})
        elif e['kind']=='setup_state' and statuses and not statuses<=SETUP_STATUSES:
            conflicts.append({'claim':'classification','entry':e['id'],'reading':'The setup-state label includes other statuses; review it.'})
    for key, items in sorted(claims.items()):
        values = {repr(i['value']) for i in items}
        if len(values) > 1:
            conflicts.append({'claim': key, 'records': items,
                              'reading': 'Records disagree. Cite both and the corroborating evidence; do not '
                                         'repeat either as established.'})
    counts = defaultdict(int)
    for e in out:
        counts[e['kind']] += 1
    return {'entries': out, 'counts': dict(counts), 'conflicts': conflicts,
            'failures': [e['id'] for e in out if e['is_failure']],
            'setup_states': [e['id'] for e in out if e['kind'] == 'setup_state']}


def load_entries(path):
    import json
    from pathlib import Path
    path=Path(path)
    text=path.read_text(encoding='utf-8-sig')
    # add and from-setup always write one JSON document ({"entries": [...], ...}) whatever the
    # suffix; a file of one JSON entry per line (an older form) is still read.
    try:data=json.loads(text)
    except ValueError:data=None
    if not (isinstance(data,list) or isinstance(data,dict) and ('entries' in data or 'records' in data)):
        data=[json.loads(line) for line in text.splitlines() if line.strip()]
        data=[{**entry,'id':entry.get('id','legacy-line-%d'%n),
               'what':entry.get('what',entry.get('note')),
               'source':entry.get('source',path.name+':line '+str(n))} for n,entry in enumerate(data,1)]
    entries=data.get('entries',data.get('records')) if isinstance(data,dict) else data
    if not isinstance(entries,list) or any(not isinstance(e,dict) or not e.get('id') or not e.get('what') for e in entries):
        raise ValueError('assistance_entry_list_required')
    return entries


def run(argv=None):
    import argparse,json,datetime
    from pathlib import Path
    import sys
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    from durable_state import write_json
    from iso_time import iso_datetime
    from deployment import append_journal
    p=argparse.ArgumentParser(description='Preserve assistance, classification conflicts and stage times')
    sub=p.add_subparsers(dest='operation',required=True)
    for name in ('add','from-setup','review'):
        cmd=sub.add_parser(name);cmd.add_argument('--record',required=True)
        if name=='review':cmd.add_argument('--out',required=True)
        elif name=='from-setup':cmd.add_argument('setup_json')
        else:
            for flag in ('stage','what','source'):cmd.add_argument('--'+flag,required=True)
            cmd.add_argument('--kind',choices=sorted(KINDS));cmd.add_argument('--status',action='append')
    stage=sub.add_parser('stage');stage.add_argument('--run',required=True);stage.add_argument('--stage',required=True)
    stage.add_argument('--time');stage.add_argument('--timezone', help='Zone for a supplied approximate local time');stage.add_argument('--source');stage.add_argument('--approximate',action='store_true')
    a=p.parse_args(argv)
    if a.operation=='stage':
        if a.time:
            try:
                try:
                    stamp=iso_datetime(a.time.replace('Z','+00:00'))
                except ValueError:
                    if not a.approximate or not a.timezone:
                        raise
                    # Keep a clock time without fabricating its calendar date.
                    for fmt in ('%I:%M %p','%H:%M','%H:%M:%S'):
                        try:
                            datetime.datetime.strptime(a.time.upper(),fmt)
                            stamp = None
                            break
                        except ValueError:
                            continue
                    else:
                        raise ValueError
                if (stamp is None or stamp.tzinfo is None) and not (a.approximate and a.timezone):
                    raise ValueError
            except ValueError: p.error('Supply ISO time with offset or --approximate --time CLOCK --timezone ZONE.')
        result={'stage':a.stage,'basis':'approximate' if a.approximate else ('supplied_source' if a.source else 'supplied_without_source') if a.time else 'recorded_now',
                'time':a.time or datetime.datetime.now(datetime.timezone.utc).isoformat(),'source':a.source}
        if a.approximate and a.timezone: result['timezone'] = a.timezone
        append_journal(Path(a.run)/'stage-times.jsonl',result)
    else:
        path=Path(a.record);entries=load_entries(path) if path.exists() else []
        if a.operation=='review':result=review(entries);write_json(a.out,result,exclusive=True)
        else:
            if a.operation=='add':new=[{'stage':a.stage,'what':a.what,'source':a.source,'kind':a.kind,'status':a.status}]
            else:
                setup=json.loads(Path(a.setup_json).read_text(encoding='utf-8-sig'))
                new=[{'stage':'setup','what':name,'source':a.setup_json,'status':check.get('status'),
                      'kind':classify({'status':check.get('status')}) if check.get('status') in SETUP_STATUSES | BLOCKED_STATUSES else 'assistance'}
                     for name,check in setup.get('checks',{}).items() if check.get('status') not in ('verified','not_checked','not_included')]
            for entry in new:entry.update(id='A%03d'%(len(entries)+1),when=datetime.datetime.now(datetime.timezone.utc).isoformat());entries.append(entry)
            result=review(entries);write_json(path,result)
    print(json.dumps(result,indent=2));return 0


def main(argv=None):
    import sys
    try:
        return run(argv)
    except FileExistsError:
        print('This assistance output already exists. Use a new --out path and retain the previous review.',file=sys.stderr)
    except (ValueError, KeyError, OSError, TypeError, AttributeError) as exc:
        print(f'Could not process assistance evidence ({exc}). Supply a readable record with entries containing id and what.',file=sys.stderr)
    return 2


if __name__=='__main__':raise SystemExit(main())
