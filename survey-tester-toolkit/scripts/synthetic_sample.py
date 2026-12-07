"""Prepare fixed generated-record cases and compare attributable submitted rows locally.

No browser or server requests. The model chooses branches and supplies the form-derived
entry mapping; the helper copies cells without substitutions or relevance inference.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import sys
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))

DOMAINS = ('randomised_fields', 'gps', 'media')
def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def read_csv(path, delimiter=','):
    from browser_exchange import csv_document
    raw = Path(path).read_bytes()
    return csv_document(raw, delimiter=delimiter, max_bytes=None)


def write_json(path,value):
    with Path(path).open('x',encoding='utf-8') as stream:
        stream.write(json.dumps(value,indent=2,ensure_ascii=False)+'\n')

def prepare(generated, spec, output):
    headers,rows=read_csv(generated)
    for name in ('entry_fields', 'records'):
        if name not in spec:
            raise ValueError('Missing sample spec key '+name+'; add it to the selection spec before preparing cases')
    fields=spec['entry_fields'];selected=spec['records']
    if not fields or not selected:raise ValueError('Choose records and form-derived entry fields')
    identities=[(f['field_path'],str(f.get('instance',''))) for f in fields]
    if len(set(identities))!=len(identities) or any(not field for field,_ in identities):
        raise ValueError('Entry field/instance identities must be nonempty and unique')
    for field in fields:
        if field['column'] not in headers:
            raise ValueError(f"Unknown generated entry column {field['column']}; check the CSV header")
    cases=[r['case_id'] for r in selected];numbers=[r['row_number'] for r in selected]
    from setup_handoff import FORM_ID
    if len(set(cases))!=len(cases) or any(not isinstance(c,str) or not FORM_ID.fullmatch(c) for c in cases):
        raise ValueError('Choose unique case IDs using letters, digits, underscores or hyphens')
    if len(set(numbers))!=len(numbers) or any(type(n) is not int or not 1<=n<=len(rows) for n in numbers):
        raise ValueError('Choose distinct one-based generated row numbers')
    exclusions = spec.get('not_confirmed', {})
    if not isinstance(exclusions, dict) or any(not isinstance(v, list) or
            any(not isinstance(c, str) for c in v) for v in exclusions.values()):
        raise ValueError('not_confirmed must map domain names to lists of column names')
    domains = {**dict.fromkeys(DOMAINS, []), **exclusions}
    overrides = spec.get('enumerator_overrides', {})
    entry_columns = {field['column'] for field in fields}
    if not isinstance(overrides, dict) or any(col not in entry_columns or not isinstance(value, str)
            or not value.strip() for col, value in overrides.items()):
        raise ValueError('enumerator_overrides must map entry columns to tester-named enumerator values')
    # v0.4.17 (I-086): an override is used, and its column kept out of the comparison, only where the entered value
    # really differs from the generated one in a selected row; a made-up lookup listed with its own value is compared.
    overrides = {col: value for col, value in overrides.items()
                 if any(rows[r['row_number']-1][col] not in ('', value) for r in selected
                        if type(r.get('row_number')) is int and 1 <= r['row_number'] <= len(rows))}
    if overrides:
        domains['enumerator'] = sorted(set(domains.get('enumerator', [])) | set(overrides))
    # Read the old spelling in existing sample specs; emit the case-table vocabulary.
    normalized = []
    for record in selected:
        record = dict(record)
        if 'shown_blank' in record:
            legacy = record.pop('shown_blank')
            if 'deliberate_blank' in record and record['deliberate_blank'] != legacy:
                raise ValueError('Conflicting deliberate_blank and legacy shown_blank columns')
            record['deliberate_blank'] = legacy
        normalized.append(record)
        for name in ('not_shown', 'deliberate_blank', 'absent_instances'):
            columns = record.get(name, [])
            if not isinstance(columns, list) or any(c not in [f['column'] for f in fields] for c in columns):
                raise ValueError(f'{name} must name entry columns for the selected row')
            for column in columns:
                if rows[record['row_number']-1][column] != '':
                    raise ValueError(f"Row {record['row_number']}, column {column} marked {name} has a generated answer")
                if name == 'absent_instances' and not any(f['column'] == column and f.get('instance') for f in fields):
                    raise ValueError(f"Column {column} needs a repeat instance to classify as absent")
        if set(record.get('absent_instances', [])) & (set(record.get('not_shown', [])) | set(record.get('deliberate_blank', []))):
            raise ValueError('An absent instance cannot also be a hidden field or deliberate blank')
        if set(record.get('not_shown', [])) & set(record.get('deliberate_blank', [])):
            raise ValueError('An entry cannot be both hidden and shown blank')
    selected = normalized
    key=spec.get('generated_key','KEY')
    if key not in headers or any(not r[key] for r in rows) or len({r[key] for r in rows})!=len(rows):
        raise ValueError('Generated records need unique keys')
    # Keys are attribution, never answer cells.
    if any(f['column'] in (key,'KEY','instanceID','PARENT_KEY') for f in fields):
        raise ValueError('Do not enter generated record keys as answers')
    output=Path(output);output.mkdir(parents=True,exist_ok=False);(output/'cases').mkdir()
    manifest={'format':'sfc-generated-sample/1','generated_sha256':digest(generated),
              'encrypted':bool(spec.get('encrypted') or spec.get('public_key')),
              'generated_key':key,'columns':headers,'entry_fields':fields,
              'not_confirmed':domains, 'private_entry_columns':list(overrides),
              'records':[{**r,'generated_key':rows[r['row_number']-1][key]} for r in selected],
              'status':'not_confirmed_by_submission',
              # v0.4.17 (I-086): the tester's own words on where each lookup came from, carried unchanged; nothing is judged.
              **({'lookup_provenance': spec['lookup_provenance']} if 'lookup_provenance' in spec else {})}
    case_path=output/'cases/case-inputs.csv'
    with case_path.open('x',encoding='utf-8',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=['case_id','field_path','value','instance','relevance','intent','private_identity'])
        writer.writeheader()
        for selected_row in selected:
            row=rows[selected_row['row_number']-1]
            for field in fields:
                column = field['column']
                if column in selected_row.get('absent_instances', []):
                    continue
                value=row[column]
                hidden = field['column'] in selected_row.get('not_shown', [])
                intent = 'answer'
                if not value:
                    intent = 'unspecified_blank'
                    if hidden:
                        intent = 'not_shown'
                    elif field['column'] in selected_row.get('deliberate_blank', []):
                        intent = 'deliberate_blank'
                writer.writerow({'case_id':selected_row['case_id'],'field_path':field['field_path'],
                                 'value':value,'instance':field.get('instance',''),'relevance':'not_shown' if hidden else 'scenario',
                                 'intent':intent, 'private_identity':'yes' if value not in ('', overrides.get(column, value)) else '',
                                 **({'value':overrides[column]} if value not in ('', overrides.get(column, value)) else {})})
    manifest['case_inputs_sha256']=digest(case_path)
    write_json(output/'sample-manifest.json',manifest)
    return manifest

def compare(generated, manifest, exported, attempts, *, export_key='KEY', delimiter=',',
            case_inputs=None, receipt=None, time_formats=()):
    """List raw evidence, including format-only differences. Interpretation belongs to the reader.

    Where two unequal cells may be one value written two ways, the difference also carries the plain
    relation the tool sees (``written_differently``), read with any ``time_formats`` the session supplies.
    """
    from record_comparison import written_relation
    if digest(generated) != manifest['generated_sha256']:
        raise ValueError('Generated file changed since sample selection; use the originally selected CSV with SHA-256 ' + manifest['generated_sha256'][:12])
    from setup_handoff import exact_link_hash
    headers, generated_rows = read_csv(generated)
    export_headers, export_rows = read_csv(exported, delimiter)
    if export_key not in export_headers:
        raise ValueError('Export key column is absent; specify the observed key with --export-key')
    inputs_match = bool(case_inputs and Path(case_inputs).is_file()
                        and digest(case_inputs) == manifest['case_inputs_sha256'])
    common = [c for c in headers if c in export_headers]
    generated_only = [c for c in headers if c not in export_headers]
    export_only = [c for c in export_headers if c not in headers]
    private_columns = set(manifest.get('private_entry_columns', ()))
    columns = [c for c in [*headers, *export_only] if c not in private_columns]
    confirmed = [a for a in attempts if a.get('route') == 'browser' and a.get('mode') == 'submission'
                 and a.get('submission') == 'confirmed' and a.get('instance_id')]
    receipts = receipt if isinstance(receipt, list) else ([receipt] if receipt else [])
    records, differences, used = [], [], set()
    for selected in manifest['records']:
        case = selected['case_id']
        expected = generated_rows[selected['row_number'] - 1]
        if expected[manifest['generated_key']] != selected['generated_key']:
            raise ValueError('Sample record binding changed')
        saves = [a for a in confirmed if a['case_id'] == case]
        item = {'case_id':case, 'generated_row':selected['row_number'],
                'confirmed_attempts':[a['attempt_id'] for a in saves], 'record_status':'submission_not_confirmed'}
        records.append(item)
        receipt = next((r for r in receipts if case in r['scope'].get('submission_cases', [])
                        and len(saves) == 1 and saves[0].get('setup_link', {}).get('sha256') ==
                        (exact_link_hash(r) if r.get('form_url') else None)),
                       receipts[0] if len(receipts) == 1 else None)
        expected_target = {**receipt['target'], 'version':receipt['bound_version']} if receipt else None
        checks = {'prepared_case_inputs_fingerprint':inputs_match,
                  'explicit_setup_supplied':bool(receipts),
                  'applicable_setup_identified':receipt is not None,
                  'one_confirmed_attempt':len(saves) == 1}
        if len(saves) == 1:
            attempt = saves[0]
            checks['reserved_case_inputs_fingerprint'] = attempt.get('case_inputs_sha256') == manifest['case_inputs_sha256']
            if receipt:
                checks.update(case_in_submission_scope=case in receipt['scope'].get('submission_cases', []),
                              approved_plan=attempt.get('authorization') == receipt['authorization'],
                              deployed_target=attempt.get('target') == expected_target,
                              deployed_version=attempt.get('deployed_version') == receipt['bound_version'])
                link = attempt.get('setup_link')
                if link:
                    checks['setup_link'] = bool(receipt.get('form_url')) and link['sha256'] == exact_link_hash(receipt)
        item['attribution_gaps'] = [name for name, passed in checks.items() if not passed]
        item['submission_attributed'] = not item['attribution_gaps']
        keys = {a['instance_id'] for a in saves}
        keyed = [i for i,r in enumerate(export_rows,1) if r[export_key] in keys]
        item['candidate_export_rows'] = keyed
        if not saves:
            item['record_status'] = 'submission_not_confirmed'
        elif len(saves) != 1:
            item['record_status'] = 'ambiguous_submission_history'
        elif not keyed:
            item['record_status'] = 'missing_record'
        elif len(keyed) > 1 or sum(a['instance_id'] in keys for a in confirmed) != 1:
            item['record_status'] = 'ambiguous_record'
        else:
            item['export_row'] = keyed[0]
            item['instance_id'] = export_rows[keyed[0]-1][export_key]
            item['record_status'] = 'matched' if item['submission_attributed'] else 'key_matched_sample_attribution_unverified'
        used.update(keyed)
        # Unclaimed rows can explain a missing key, but even identical answers
        # cannot promote one to an attributed match.
        diagnostic = []
        if not keyed:
            known_keys = {a['instance_id'] for a in confirmed}
            diagnostic = [i for i,r in enumerate(export_rows,1) if r[export_key] not in known_keys]
        item['unbound_rows_examined'] = diagnostic
        if manifest.get('encrypted') or any(r.get('encrypted') for r in ([receipt] if receipt else receipts)):
            item['saved_values'] = 'unverified_encrypted'
            continue
        for index in keyed or diagnostic:
            actual = export_rows[index-1]
            for column in columns:
                if column in expected and column in actual and expected[column] == actual[column]:
                    continue
                differences.append({'case_id':case,'generated_row':selected['row_number'],'export_row':index,
                                    'row_basis':item['record_status'] if keyed else 'unbound_diagnostic_only',
                                    'column':column,'generated':expected.get(column),'exported':actual.get(column),
                                    'presence':'both' if column in common else
                                               'generated_only' if column in generated_only else 'export_only',
                                    **(written_relation(expected[column], actual[column], time_formats)
                                       if column in common else {})})
    return {'format':'sfc-generated-sample-comparison/2',
            'generated_sha256':digest(generated), 'export_sha256':digest(exported),
            'prepared_input_fingerprint_matches':inputs_match,
            'records_selected':len(records),
            'records_with_confirmed_attempts':sum(bool(r['confirmed_attempts']) for r in records),
            'records_submitted_confirmed':sum(bool(r.get('submission_attributed')) for r in records),
            'records_matched':sum(1 for r in records if r['record_status']=='matched'),
            'records':records,'columns_compared':[c for c in common if c not in private_columns],'generated_only_columns':generated_only,
            'export_only_columns':export_only,'differences':differences,
            'other_export_rows':[i for i in range(1,len(export_rows)+1) if i not in used],
            'not_confirmed':manifest.get('not_confirmed',{d:[] for d in DOMAINS}),
            **({'lookup_provenance': manifest['lookup_provenance']} if 'lookup_provenance' in manifest else {})}


def summary(result):
    lines = ['# Generated sample comparison', '',
             f"Selected {result['records_selected']}; attributable confirmed submissions {result['records_submitted_confirmed']}; attributable matched rows {result['records_matched']}.",
             'Shared columns: ' + ', '.join(result['columns_compared']),
             'Generated only: ' + ', '.join(result['generated_only_columns']),
             'Export only: ' + ', '.join(result['export_only_columns']), '',
             'Extra export rows: ' + str(result['other_export_rows']), '',
             'Randomised fields, GPS and media are not confirmed.', '', '## Row associations']
    # v0.4.17 (I-086): the tester's own words on where each lookup came from, beside the compared columns.
    provenance = result.get('lookup_provenance')
    said = ([] if provenance is None else
            ['Where lookup %s came from, as the tester said: %s' % (column, words) for column, words in provenance.items()]
            if isinstance(provenance, dict) else ['Where the lookups came from, as the tester said: %s' % (provenance,)])
    lines[6:6] = said
    written = sum(bool(diff.get('written_differently')) for diff in result['differences'])
    for error in result.get('setup_errors', []):
        lines.append('Setup recheck ' + str(error['input']) + ': ' + error['reason'])
    for domain, columns in result['not_confirmed'].items():
        lines.append('Not confirmed (' + domain + '): ' + (', '.join(columns) or 'no columns specified'))
    for row in result['records']:
        lines.append(f"- {row['case_id']}: generated row {row['generated_row']}, export row {row.get('export_row', 'unknown')}, {row['record_status']}.")
        lines.append(f"  Key candidates {row['candidate_export_rows']}; unbound diagnostic rows {row.get('unbound_rows_examined', [])}; attribution gaps {row['attribution_gaps']}.")
        if row.get('saved_values') == 'unverified_encrypted':
            lines.append('  Saved answers remain unverified because the form is encrypted.')
    lines += ['', '## Raw cell differences']
    if written:
        lines.append(f'{written} of these cells may hold one value written two ways (see written_differently); '
                     'the tool did not judge whether they are the same.')
    # JSON quoting preserves multiline cells, whitespace and the distinction between absent and empty.
    for diff in result['differences']:
        lines.append('- ' + json.dumps(diff, ensure_ascii=False))
    return '\n'.join(lines)+'\n'

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='command',required=True)
    a=sub.add_parser('prepare');a.add_argument('--generated',required=True);a.add_argument('--spec',required=True);a.add_argument('--out',required=True)
    a=sub.add_parser('compare');a.add_argument('--generated',required=True);a.add_argument('--manifest',required=True)
    a.add_argument('--export',dest='exported',required=True);a.add_argument('--attempts')
    a.add_argument('--export-key',default='KEY');a.add_argument('--delimiter',default=',');a.add_argument('--out',required=True)
    a.add_argument('--setup', action='append', help='Private setup request for the approved sample run')
    a.add_argument('--time-format', action='append', default=[], dest='time_formats',
                   help='strptime pattern for dates or times read from the export or generated file; repeatable')
    args=p.parse_args(argv);load=lambda path:json.loads(Path(path).read_text(encoding='utf-8-sig'))
    try:
        if args.command == 'prepare':
            result = prepare(args.generated,load(args.spec),args.out)
        else:
            from attempts import AttemptLedger
            from setup_handoff import handoff
            manifest_path = Path(args.manifest)
            receipt, errors = [], []
            for index, path in enumerate(args.setup or [], 1):
                try:
                    setup = handoff(load(path))
                    if setup.get('field_map'):
                        folder = (Path(args.attempts).resolve().parent if args.attempts else manifest_path.resolve().parent)
                        field_path = (folder / setup['field_map']).resolve()
                        if not field_path.is_relative_to(folder):
                            raise ValueError('Field map must be inside the sample run')
                        field_map = load(field_path)
                        setup['encrypted'] |= bool(field_map.get('encrypted') or field_map.get('workbook', {}).get('encrypted'))
                    receipt.append(setup)
                except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
                    reason = str(exc) if isinstance(exc, (ValueError, KeyError)) else type(exc).__name__
                    errors.append({'input':index, 'reason':reason})
            history = []
            if args.attempts:
                if not Path(args.attempts).is_file():
                    raise ValueError('Attempt ledger not found; supply the existing ledger from the sample run or omit --attempts to inspect differences only')
                history = list(AttemptLedger(args.attempts,{}).attempts().values())
            result = compare(args.generated,load(manifest_path),args.exported,history,
                             case_inputs=manifest_path.parent/'cases/case-inputs.csv',receipt=receipt,
                             export_key=args.export_key,delimiter=args.delimiter,time_formats=args.time_formats)
            result['setup_errors'] = errors
            if errors:
                for item in result['records']:
                    if not item['submission_attributed']:
                        item['attribution_gaps'].append('setup_recheck_failed')
            report = Path(args.out).with_suffix('.md')
            if report.exists() or Path(args.out).exists() or report == Path(args.out):
                raise ValueError('Choose unused JSON and Markdown output paths')
            write_json(args.out,result)
            with report.open('x',encoding='utf-8') as stream:
                stream.write(summary(result))
    except (OSError,ValueError,TypeError,KeyError,IndexError,csv.Error) as exc:
        action = ('Prepare a new sample only before any submission.' if str(exc).startswith('Generated file changed')
                  else 'Check the input files and choose a new output path before retrying.')
        print('Could not ' + args.command + ': ' + ' '.join(str(exc).splitlines()) +
              '. ' + action,file=sys.stderr)
        return 2
    print(json.dumps(result,indent=2))
    return 0

if __name__=='__main__':raise SystemExit(main())
