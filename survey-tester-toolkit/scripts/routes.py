"""Propose a browser route per case for the tester to review."""

import re
import sys as _sys
from pathlib import Path as _Path

_sys.path.insert(0, str(_Path(__file__).resolve().parent))
import paths as _paths  # noqa: E402

ROUTES = {route: 'Browser' for route in _paths.ROUTES_INCLUDED}
MODES = {'probe', 'rehearsal', 'submission'}


def included(route):
    """Whether this edition contains the route (Browser only)."""
    return _paths.route_included(route)


def not_included(cid):
    return {'case_id': cid, 'status': 'route_not_included', 'reason_type': 'edition', 'routes': [],
            'edition': _paths.EDITION, 'reason': 'This edition tests through the browser only.',
            'next': 'Plan the case on the Browser route, or record it as untested on this route.'}

# Interactions that need evidence from the real web form in a browser.
BROWSER_EVIDENCE = {
    'barcode': 'Observe the displayed control. Enter the code if a text field is offered; record camera scanning as untested.',
    'controlled_random_draw': 'Observe the random outcome on this attempt and record it; a requested particular draw is unverified.',
    'visual_display': 'Label text as drawn needs the rendered page.',
    'widget_input_restriction': 'Browser widgets can refuse input before the engine sees it.',
    'end_screen_text': 'Observe the end screen in the browser.',
    'note_text_display': 'The note text as drawn needs the rendered page.',
    'field_plugin_rendering': 'Inspect the plug-in as displayed in the configured browser.',
    'field_plugin_interaction': 'Use the visible plug-in on the case path. Check its bundle and form logic '
                                'to understand the control and any metadata it produces.',
}
UNSUPPORTED = {'collect_only': 'SurveyCTO Collect behaviour is outside browser testing.'}
BROWSER_NOTES = {
    'answer_change_on_screen': 'Browser: preserve the planned answer-change test.',
    'answer_change_after_advance': 'Browser: use the visible controls to perform the planned answer-change test.',
    'language_switch': 'Browser: the model uses the form\'s language control when the case specifies the language.',
    'start_over_or_navigation': 'Browser: use the visible navigation within the case.',
}
# Interactions whose support depends on details this table cannot settle. Assess them with the
# SurveyCTO skill and the component notes before promising coverage.
NEEDS_ASSESSMENT = {
    'media_capture_browser': 'Real file selection needs a host browser tool that can attach a file; check the '
                             'host capability before promising it.',
}
READY = {'locally_ready', 'ready', 'authorized'}


def _available(capabilities, route, setup_route):
    browser = capabilities.get('browser')
    if setup_route != 'client_assisted' and browser != 'disabled':
        host = capabilities.get('configured_browser')
        if host in READY:
            return host
    return browser


def propose(case, capabilities):
    """Return a route proposal with its reason."""
    cid = case['id']
    if case.get('cross_check') or case.get('requested_route') not in (None, *ROUTES):
        return not_included(cid)
    from paths import EDITION_INFO
    if case.get('setup_route') == 'client_assisted' and not EDITION_INFO.get('direct_server', True):
        return {'case_id':cid,'status':'not_included','routes':[],
                'reason':'Client-assisted setup is not included in this edition. Use a browser setup option.'}
    needs = set(case.get('interactions', ()))
    if 'media_capture' in needs:
        needs = (needs - {'media_capture'}) | {'media_capture_browser'}
    unsupported = sorted(needs & set(UNSUPPORTED))
    if unsupported:
        return {'case_id': cid, 'status': 'scope_revision_required', 'reason_type': 'unsupported_interaction',
                'routes': [], 'reason': '; '.join(UNSUPPORTED[u] for u in unsupported)}
    wanted = ['browser']
    notes = {**BROWSER_EVIDENCE, **BROWSER_NOTES, **NEEDS_ASSESSMENT}
    explanations = [notes[need] for need in sorted(needs & notes.keys())]
    if case.get('requested_route'):
        reason = 'Requested route.'
    else:
        reason = '; '.join(explanations) or 'This edition tests through the browser only.'
    setup_route = case.get('setup_route', 'browser_assisted')
    missing = [r for r in wanted if _available(capabilities, r, setup_route) not in READY]
    if ('browser' in missing and setup_route != 'client_assisted'
            and capabilities.get('configured_browser') == 'check_via_host'
            and capabilities.get('browser') in ('pending','check_via_host')):
        return {'case_id': cid, 'status': 'needs_assessment', 'reason_type': 'host_browser',
                'routes': [], 'requested': wanted,
                'reason': 'Check the available browser tools for the planned interaction and private sign-in. '
                          'Set configured_browser to ready when the observed host capability covers the task.'}
    if missing:
        alternative = None
        return {'case_id': cid, 'status': 'scope_revision_required', 'reason_type': 'missing_setup',
                'routes': [], 'requested': wanted,
                'unavailable': {r: _available(capabilities, r, setup_route) for r in missing},
                'possible_revision': alternative,
                'reason': 'Requested route is not ready; no route was substituted. Propose a scope revision.'}
    mode = case.get('mode') or 'rehearsal'
    if mode not in MODES:
        raise ValueError('unknown_mode')
    caveats = [NEEDS_ASSESSMENT[n] for n in sorted(needs & set(NEEDS_ASSESSMENT))]
    return {'case_id': cid, 'status': 'proposed', 'routes': wanted, 'labels': [ROUTES[r] for r in wanted],
            'setup_route': setup_route,
            'mode': mode, 'reason': reason, 'caveats': caveats,
            'submission': mode == 'submission'}



PACKAGED = {
    'browser': {
        'component': 'configured browser and local case recorder (scripts/browser_session.py)',
        'cases_per_window': 1,
        'client_assisted_requires': _paths.EDITION_INFO.get('client_browser_requires', {}),
        'establishes': ['what the model entered, field by field and repeat instance by instance, and how',
                        'what the page showed: labels, validation messages, navigation and the end screen',
                        'the evidence the model saved (page snapshots, screenshots) for each recorded step',
                        'whether the path reached the end screen (rehearsal mode never submits)',
                        'qualified submission receipts and matched saved values under the scoped Browser host'],
        'cannot_establish': ['whether a refusal came from the page or from the server, unless captured traffic '
                             'shows the request', 'saved values without an authorized matched read', 'the final server disposition of the '
                             'abandoned interview', 'behaviour in SurveyCTO Collect'],
        'requires_host': ['open the approved URL in an isolated browser context with the selected access mode',
                          'read the page (DOM or accessibility tree) and act on it (click, type, choose, key)',
                          'retain the evidence needed for the case'],
        'client_assisted_requires_host': _paths.EDITION_INFO.get('client_browser_host', []),
    },
}


def _alternatives(value):
    """Prepared inputs that hold several alternatives, e.g. '4.5 / abc' or ['4.5', 'abc']."""
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value]
    if isinstance(value, str) and ' / ' in value:
        return [v.strip() for v in value.split(' / ') if v.strip()]
    return None


def _base(field_type):
    """First word of a field type, or None when it is missing or blank (v0.4.4: no IndexError)."""
    words = str(field_type or '').split()
    return words[0] if words else None


def browser_delivery(field_type, value, choices=None):
    """What a model-directed browser case can enter for a prepared value (v0.4.4).

    There is no per-type entry rule: any control the model can identify on the page may be used.
    Static choices can guide inspection, but the actual page establishes what was offered.
    """
    text = '' if value is None else str(value)
    base = _base(field_type)
    if text and base in ('select_one', 'select_multiple') and choices:
        values = text.split() if base == 'select_multiple' else [text]
        bad = [v for v in values if v not in choices]
        if bad:
            return {'entry': 'inspect the control and record whether it offers the planned choice',
                    'unsupported': None, 'note': 'The static list lacks a prepared code. Inspect the actual choices.'}
    note = None
    if base in ('integer', 'decimal'):
        note = 'Typing shows what the page does with this text.'
    if base is None:
        note = 'Field type not in the field map: the model identifies the control on the page.'
    return {'entry': 'model-directed: the model finds the control on the page and enters "%s"' % text,
            'unsupported': None, 'note': note}


def check_profile_inputs(case, path_fields, fields=None):
    """Inputs a case needs for its intended path, without filling anything in (v0.4.4).

    ``path_fields``: [{'field', 'required': bool, 'instance': optional}] on the intended path, from the form.
    ``case``: {'id', 'inputs': {field: value}, 'deliberate_omissions': {field: reason}}.
    Returns missing required inputs (to fix in preparation), deliberate omissions (kept) and
    inputs absent from the field map (a diagnostic, never an invented type).
    """
    inputs = case.get('inputs') or {}
    deliberate = case.get('deliberate_omissions') or {}
    defaults = case.get('untouched_defaults') or {}
    missing, kept, observed_defaults = [], [], []
    for f in path_fields:
        name = f['field']
        if name in deliberate:
            kept.append({'field': name, 'reason': deliberate[name]})
        elif name in defaults:
            observed_defaults.append({'field': name, 'reason': defaults[name], 'value_status': 'inspect_at_execution'})
        elif f.get('required') and str(inputs.get(name, '')).strip() == '':
            missing.append({'field': name, 'instance': f.get('instance'),
                            'note': 'required on the intended path and not prepared'})
    unmapped = sorted(n for n in inputs if fields is not None and n not in fields)
    return {'case_id': case.get('id'), 'ready': not missing and not unmapped, 'missing_required': missing,
            'deliberate_omissions_kept': kept, 'untouched_defaults': observed_defaults, 'not_in_field_map': unmapped,
            'classification': 'preparation gap (operator), not a form finding' if missing else None}


# Plug-in arguments can contain quoted text and nested expressions.
_APPEARANCE_TOKEN = re.compile(
    r""" "(?:\\.|[^"\\])*" | '(?:\\.|[^'\\])*' | [()] |
         (?<!\S)custom-(?P<name>[A-Za-z][A-Za-z0-9_.-]*)(?=\s|\(|$) """, re.VERBOSE)


def plugin_dependencies(fields):
    """List attachments named by top-level appearance tokens, retaining the original parameters."""
    dependencies = []
    for field, definition in fields.items():
        appearance = definition.get('appearance')
        if not isinstance(appearance, str):
            continue
        depth = 0
        for token in _APPEARANCE_TOKEN.finditer(appearance):
            if token.group() == '(':
                depth += 1
            elif token.group() == ')':
                depth = max(0, depth - 1)
            elif depth == 0 and token.group('name'):
                dependencies.append({'field': field, 'attachment': token.group('name') + '.fieldplugin.zip',
                                     'appearance': appearance})
    return dependencies


def assess(case, capabilities, fields=None):
    """Capability-aware plan record for one case.

    ``fields``: optional {name: {'type', 'choices': [...], 'appearance'}} from the form.
    Include case path_fields (the same field records as in check_profile_inputs)
    for controls on the respondent's path that have no prepared input of their own.
    Returns the intended interaction, proposed route and mode, whether the packaged route supports it,
    input conversions and local rejections, what the route can and cannot establish, and any
    variants that must be split out. Requested coverage is never dropped: unsupported cases stay
    in the plan with status ``unsupported`` and are reported as unattempted.
    """
    fields = fields or {}
    inputs = case.get('inputs') or {}
    path_names = set(inputs) | {part['field'] for part in case.get('path_fields') or ()}
    plugins = plugin_dependencies({name: definition for name, definition in fields.items() if name in path_names})
    proposed_case = {k: case[k] for k in ('id', 'requested_route', 'mode', 'cross_check', 'setup_route') if k in case}
    interactions = list(case.get('interactions', ()))
    if plugins and 'field_plugin_interaction' not in interactions:
        interactions.append('field_plugin_interaction')
    proposal = propose({**proposed_case, 'interactions': interactions}, capabilities)
    record = {'case_id': case['id'], 'intended_interaction': case.get('title') or case.get('purpose'),
              'interactions': interactions, 'plugin_dependencies': plugins, 'proposal': proposal,
              'routes': proposal.get('routes', []), 'mode': proposal.get('mode'),
              'supported': {'proposed': 'yes', 'scope_revision_required': 'no',
                            'needs_assessment': 'unknown'}.get(proposal['status'], 'no'),
              'conversions': [], 'local_rejections': [], 'variants': [],
              'establishes': [], 'cannot_establish': [], 'status': None}
    if proposal['status'] == 'scope_revision_required' and proposal.get('reason_type') == 'unsupported_interaction':
        record['status'] = 'unsupported'
        record['cannot_establish'] = ['this interaction, with the packaged routes: ' + proposal['reason']]
        record['keep_in_report'] = 'unsupported and unattempted; coverage still requested'
        return record
    if proposal['status'] == 'needs_assessment':
        record['status'] = 'needs_assessment'
        record['keep_in_report'] = ('pending host browser capability check' if proposal.get('reason_type') == 'host_browser'
                                    else 'pending assessment with the SurveyCTO skill')
        return record
    if proposal['status'] != 'proposed':
        record['status'] = 'pending_setup'
        return record
    split = {name: _alternatives(v) for name, v in inputs.items() if _alternatives(v)}
    if split:
        name, values = next(iter(split.items()))
        record['variants'] = [{'variant_id': '%s%s' % (case['id'], chr(ord('a') + i)),
                               'inputs': {**inputs, name: v}} for i, v in enumerate(values)]
        record['variant_note'] = ('%s holds %d alternatives; each needs its own attempt%s.' % (
            name, len(values), ' and its own access window' if 'browser' in proposal['routes']
            and proposal['setup_route'] == 'client_assisted' else ''))
    variants = record['variants'] or [{'variant_id': case['id'], 'inputs': inputs}]
    record['diagnostics'] = []
    for name in sorted(inputs):
        if fields and name not in fields:
            record['diagnostics'].append({'field': name, 'diagnostic': 'not_in_field_map',
                                          'note': 'no type was assumed; add the field from the form or correct '
                                                  'the name (an operator input issue, not a form finding)'})
        elif name in fields and _base(fields[name].get('type')) is None:
            record['diagnostics'].append({'field': name, 'diagnostic': 'field_type_unknown',
                                          'note': 'the field map has no type for this field; none was assumed'})
    for variant in variants:
        for name, value in variant['inputs'].items():
            f = fields.get(name, {})
            if 'browser' in proposal['routes']:
                d = browser_delivery(f.get('type'), value, f.get('choices'))
                if d.get('note'):
                    record['conversions'].append({'variant': variant['variant_id'], 'field': name,
                                                  'note': d['note']})
    for route in proposal['routes']:
        record['establishes'] += PACKAGED[route]['establishes']
        record['cannot_establish'] += PACKAGED[route]['cannot_establish']
    record['status'] = 'proposed'
    return record


def windows_needed(assessments):
    """Count windows only for the explicitly selected client-assisted setup."""
    n = 0
    for a in assessments:
        if (a['status'] == 'proposed' and 'browser' in a['routes']
                and a['proposal'].get('setup_route') == 'client_assisted'):
            n += max(1, len(a['variants']))
    return n * PACKAGED['browser']['cases_per_window']


def coverage(assessment, delivered_values):
    """Which planned variants were actually delivered. Untested variants stay untested.

    ``delivered_values``: {variant_id or case_id: {field: value}} from attributable evidence.
    """
    variants = assessment['variants'] or [{'variant_id': assessment['case_id'], 'inputs': {}}]
    tested, untested = [], []
    for v in variants:
        got = delivered_values.get(v['variant_id'])
        if got is None and len(variants) > 1:
            # A case-level record counts for a variant only if its delivered values equal that variant's.
            got_case = delivered_values.get(assessment['case_id'])
            if got_case is not None and all(str(got_case.get(k)) == str(val) for k, val in v['inputs'].items()):
                got = got_case
        (tested if got is not None else untested).append(v['variant_id'])
    return {'tested': tested, 'untested': untested,
            'statement': None if not untested else 'Not tested: %s. Nothing is inferred about them from the tested '
                                                   'variants.' % ', '.join(untested)}


def attachment_inventory(occupied, folder, attachment_dirs):
    """Keep all literal attachment references, even outside the planned path."""
    from form_resources import lookup_sources
    supplied = {p.name for p in folder.iterdir() if p.is_file()}
    for directory in attachment_dirs:
        supplied.update(p.name for p in _Path(directory).rglob('*') if p.is_file())
    sources = {}
    for sheet, rows in occupied.items():
        for number, cells in rows.items():
            for column, value in cells.items():
                files = []
                header = column.strip().lower()
                if re.match(r'^(?:media:)?(?:image|audio|video)(?::|$)', header):
                    files.append(value.strip())
                if header == 'type':
                    external = re.fullmatch(r'select_(?:one|multiple)_from_file\s+(.+)', value.strip())
                    if external:
                        files.append(external[1])
                if header == 'appearance':
                    files.extend(p['attachment'] for p in plugin_dependencies({'field': cells}))
                if header in ('appearance', 'calculation', 'relevance', 'constraint',
                              'default', 'repeat_count', 'choice_filter', 'required',
                              'read_only', 'readonly', 'trigger') or header.startswith('calculation'):
                    for source in lookup_sources(value):
                        files.append(source if source.lower().endswith('.csv') else source + '.csv')
                for filename in files:
                    location = f'{sheet}!{number} ({column})'
                    refs = sources.setdefault(filename, [])
                    if location not in refs:
                        refs.append(location)
    return [{'name': name, 'present_in_folder': name in supplied, 'references': refs}
            for name, refs in sorted(sources.items())]


def wide_column_conflicts(fields):
    """Compare header templates, including the numeric suffixes of repeat instances."""
    from synthetic_console_wide import TRAILING, wide_column
    templates = {}
    concrete = set()
    for name in ('SubmissionDate', *TRAILING):
        templates.setdefault((name, 0), []).append(('console metadata '+name, None))
        concrete.add(name)
    for field in fields.values():
        kind = field['kind']
        if kind in ('group', 'note') or kind == 'repeat' and not field.get('repeat_count'):
            continue
        parents = field['path'].split('/')[2:-1]
        depth = sum(fields.get(p, {}).get('kind') == 'repeat' for p in parents)
        base = field['name'] + ('_count' if kind == 'repeat' else '')
        names = [base]
        if kind == 'select_multiple':
            names.extend(wide_column(base, (), code) for code in field['choices'])
        for name in names:
            templates.setdefault((name,depth), []).append((field['path'], field['source_reference']))
            concrete.add(name+'_1'*depth)
    findings = []
    for column in sorted(concrete):
        matches = list(templates.get((column,0), ()))
        stem = column
        for depth in range(1, column.count('_') + 1):
            stem, _, index = stem.rpartition('_')
            if not index.isdecimal() or index.startswith('0'):
                break
            matches.extend(templates.get((stem,depth), ()))
        if len(matches) > 1:
            names = ' and '.join(path for path, _ in matches)
            findings.append({'basis':'file_fact', 'fact':f'{names} can both export as {column}. Rename a conflicting field.',
                             'source_references':[ref for _, ref in matches if ref]})
    return findings


def workbook_facts(workbook, attachment_dirs=()):
    """Reuse the installed reader and retain physical coordinates, including blank rows."""
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter
    from verify_definition import fields as read_fields, rows
    import hashlib
    book = load_workbook(workbook, read_only=True, data_only=False)
    try:
        stray = {'settings': [], 'choices': [], 'survey': []}
        settings = next(rows(book,'settings',stray['settings']), (0, {}))[1]
        if not settings:
            raise ValueError('The settings sheet has no data row. Supply the form workbook with its settings.')
        form_id = settings.get('form_id','form')
        headers = list(next(book['survey'].values, ()))
        result, choices, facts = {}, {}, []
        for sheet, needed in [('survey', ('type','name')), ('choices', ('list_name',))]:
            seen = [str(k).strip() for k in next(book[sheet].values, ()) if k is not None and str(k).strip()]
            for h in seen:
                stem, colon, language = h.partition(':')
                key = stem.lower()
                standard = {'list name':'list_name','relevant':'relevance'}.get(key, key) + colon + language
                if h != standard:
                    facts.append({'basis':'file_fact','fact':f'Check unrecognised header {h!r} on {sheet}; expected {standard!r}.'})
            for h in needed:
                if h not in seen:
                    facts.append({'basis':'file_fact','fact':f'{sheet} has no {h!r} header.'})
        for number,cells in rows(book,'choices',stray['choices']):
            group=cells.get('list_name'); code=cells.get('value',cells.get('name'))
            if group and code is not None:
                item={'value':code,'label':cells.get('label'),'row':number,
                      'source_reference':{'file':_Path(workbook).name,'location':'choices!'+str(number)}}
                choices.setdefault(group,[]).append(item)
        unnamed_notes = []
        survey_fields = read_fields(book,form_id,strict_end_names=False,unnamed_notes=unnamed_notes,stray_whitespace=stray['survey']) if {'name','type'} <= set(headers) else ()
        for path,number,kind,cells,group in survey_fields:
            name=cells['name']
            source={'file':_Path(workbook).name,'location':'survey!'+str(number),'field':name}
            info={**cells,'name':name,'path':path,'row':number,'kind':kind,'choice_list':group,
                  'source_reference':source,'identity_list':kind=='enumerator',
                  'cells':{h:'survey!'+get_column_letter(n)+str(number) for n,h in enumerate(headers,1) if isinstance(h,str)},
                  'choices':[c['value'] for c in choices.get(group,[])]}
            if name in result:
                raise ValueError(f'Duplicate field {name!r} at survey rows {result[name]["row"]} and {number}. Resolve the field paths before attributing a case.')
            result[name]=info
        for group,items in choices.items():
            by_code={}
            for item in items:by_code.setdefault(item['value'],[]).append(item)
            for code,duplicates in by_code.items():
                if len(duplicates)>1:
                    facts.append({'basis':'file_fact','fact':'Duplicate code within one choice list',
                                  'list':group,'code':code,'source_references':[d['source_reference'] for d in duplicates],
                                  'respondent_effect':'unverified; upload/selection evidence needed separately'})
        if unnamed_notes:
            facts.append({'basis':'file_fact','fact':'Skipped %d note row%s with no name (survey rows %s). A note without a name stores nothing, so there is no field to read.'
                          % (len(unnamed_notes), '' if len(unnamed_notes) == 1 else 's', ', '.join(map(str, unnamed_notes))),
                          'skipped_unnamed_notes':['survey!%d' % n for n in unnamed_notes]})
        cells_with_whitespace = ['%s!%d' % (sheet, number) for sheet in ('survey', 'choices', 'settings')
                                 for number in sorted({n for n, _ in stray[sheet]})]
        if cells_with_whitespace:
            facts.append({'basis':'file_fact','fact':'Read %d name%s without the stray whitespace around %s (%s). Spaces, tabs or line breaks at either end of a name cell are not part of the name.'
                          % (len(cells_with_whitespace), '' if len(cells_with_whitespace) == 1 else 's',
                             'it' if len(cells_with_whitespace) == 1 else 'them', ', '.join(cells_with_whitespace)),
                          'stray_whitespace':cells_with_whitespace})
        facts.extend(wide_column_conflicts(result))
        occupied = {sheet.title: {str(n): cells for n,cells in rows(book,sheet.title) if cells} for sheet in book}
        return {'format':'sfc-workbook-facts/1','workbook_sha256':hashlib.sha256(_Path(workbook).read_bytes()).hexdigest(),
                'workbook_file': _Path(workbook).name, 'occupied_rows': occupied,
                'encrypted': bool(settings.get('public_key')),
                'attachment_inventory': attachment_inventory(occupied, _Path(workbook).parent, attachment_dirs),
                'fields':result,'choices':choices,'file_facts':facts,
                'sheet_rows':{sheet: max(map(int, contents),default=1) for sheet,contents in occupied.items()}}
    finally:book.close()


def check_source_reference(facts, reference):
    """Validate an explicit workbook location and its optional named field."""
    location=reference.get('location','')
    match=re.fullmatch(r'(survey|choices|settings)!([A-Z]*)([1-9][0-9]*)',location)
    if not match or int(match[3])>facts['sheet_rows'].get(match[1],0):return {'valid':False,'error':'workbook_coordinate_out_of_range'}
    if reference.get('file') and reference['file'] != facts['workbook_file']:
        return {'valid':False,'error':'workbook_file_mismatch'}
    cells = facts['occupied_rows'].get(match[1],{}).get(match[3])
    if not cells: return {'valid':False,'error':'workbook_row_has_no_data'}
    field=reference.get('field')
    if field and (field not in facts['fields'] or facts['fields'][field]['row']!=int(match[3]) or match[1]!='survey'):
        return {'valid':False,'error':'workbook_coordinate_names_different_field'}
    group = reference.get('list', reference.get('list_name'))
    code = reference.get('code', reference.get('value'))
    if group is not None or code is not None:
        if match[1] != 'choices' or (group is not None and cells.get('list_name') != group) or (
                code is not None and cells.get('value',cells.get('name')) != str(code)):
            return {'valid':False,'error':'workbook_coordinate_names_different_choice'}
    return {'valid':True}


def device_fields(field_map):
    """Required fields whose type may need a camera, location, drawing or recording, as the workbook writes them.

    The types are examples. A field plug-in, or a field this does not list, can need a device too, and the
    control the browser shows decides whether a listed field can be filled."""
    types = ('image', 'audio', 'video', 'geopoint', 'geotrace', 'geoshape', 'barcode')
    found = []
    for name, info in field_map.items():
        kind = info.get('type', '').split()
        required = info.get('required', '').strip()
        if (not kind or kind[0] not in types or kind[1:] or required.lower() in ('', 'no', 'false', 'false()')
                or info.get('disabled', '').strip().lower() in ('yes', 'true', 'true()')):
            continue
        appearance = info.get('appearance', '')
        words = appearance.split()
        if kind[0].startswith('geo'):
            control = 'location'
        elif kind[0] == 'barcode' or 'new' in words:
            control = 'live_capture'
        elif {'signature', 'draw', 'annotate'} & set(words):
            control = 'drawing'
        else:
            control = 'file_chooser'
        found.append({'field': name, 'type': kind[0], 'appearance': appearance, 'required': required,
                      'appearance_asks_for_live_capture': 'new' in words, 'control': control,
                      'source_reference': info['source_reference']})
    return found


# What a device question needs from the host's browser tools. capabilities.host_controls says, from the tools this
# session has, which of them are supported or unavailable; anything else is not yet known (v0.4.17).
HOST_CONTROLS = {'file_chooser': 'a file chooser', 'live_capture': 'a live capture', 'drawing': 'drawing on the page',
                 'location': 'a location'}


def host_answer(capabilities, control):
    value = (capabilities.get('host_controls') or {}).get(control)
    return value if value in ('supported', 'unavailable') else 'not_yet_known'


BROWSER_ROUTES = {'connected_browser': 'a browser already connected to the assistant',
                  'packaged_window': 'the packaged browser window', 'by_hand': 'entry by hand by the tester',
                  'none': 'none: the cases are prepared and not run'}


def plan_materials(workbook, cases, capabilities, *, findings=(), attachment_dirs=()):
    """Enrich model-planned cases; do not interpret questionnaires or predict relevance in code."""
    from form_resources import dependencies_from_form
    facts=workbook_facts(workbook, attachment_dirs); field_map=facts['fields']; assessments=[]
    ids={c['id'] for c in cases}; devices=device_fields(field_map)
    reviewed = []
    for finding in findings:
        advice = []
        if finding.get('basis') not in ('file_fact','prediction','owner_question'):
            advice.append('Clarify the source of this expectation.')
        if finding.get('basis') == 'prediction' and finding.get('case_id') not in ids:
            advice.append('Identify the case that could check this prediction.')
        refs = finding.get('source_references', []) + ([finding['source_reference']] if finding.get('source_reference') else [])
        for ref in refs:
            check = check_source_reference(facts, ref)
            if not check['valid']:
                advice.append(check['error'])
        reviewed.append({**finding, 'evidence_advice': advice} if advice else finding)
    for case in cases:
        path=case.get('path_fields')
        if path is None:
            # Conservative inventory exposes intervening controls to the model; it claims no route reachability.
            last=max((field_map[name]['row'] for name in case.get('inputs',{}) if name in field_map),default=0)
            path=[{'field':name,'required':False,'path_status':'possible_intervening_control; model must trace'}
                  for name,info in field_map.items() if info['row']<=last]
        try:
            assessment=assess({**case,'path_fields':path},capabilities,field_map)
        except ValueError as exc:
            messages = {'unknown_mode': 'Choose probe, rehearsal or submission for this case.'}
            if str(exc) not in messages:
                raise
            assessment={'case_id':case['id'],'routes':[], 'plugin_dependencies':[],
                        'proposal':{'status':'case_plan_needs_correction','reason':messages[str(exc)]}}

        assessment['path_status']='model_supplied' if case.get('path_fields') is not None else 'requires_model_trace'
        relevant={p['field'] for p in path}|set(case.get('inputs',{}))
        assessment['dataset_dependencies']=dependencies_from_form([f for n,f in field_map.items() if n in relevant],details=True)
        traced={p['field'] for p in path} if case.get('path_fields') is not None else set()
        reached=[f for f in devices if f['field'] in traced]
        if reached:
            assessment['device_fields']=reached
            assessment['device_host']=[{'field':f['field'],'type':f['type'],'control':f['control'],
                                        'host':host_answer(capabilities,f['control'])} for f in reached]
        readiness=check_profile_inputs(case,path,field_map)
        readiness['path_traced']=case.get('path_fields') is not None
        if not readiness['path_traced']:
            # Inputs were checked only against the fields up to the last prepared one.
            readiness['ready']=None
            readiness['note']=('Readiness is not established: the path has not been traced. Trace the questions this case '
                               'passes, add them as path_fields and run the plan again.')
        assessment['input_readiness']=readiness
        assessment['source_references']=[field_map[name]['source_reference'] for name in sorted(relevant) if name in field_map]
        assessments.append(assessment)
    entry=capabilities.get('browser_route')
    result={'format':'sfc-plan-materials/1','browser_route':entry if entry in BROWSER_ROUTES else 'not_stated','workbook':facts,'assessments':assessments,'findings':reviewed,**({'device_fields':devices} if devices else {}),
            'interpretation':'The model supplies profiles, expectations, predicted effects and route tracing. Workbook coordinates and dependencies are extracted facts.'}
    return result




def browser_route_line(data):
    route=data.get('browser_route')
    if route in BROWSER_ROUTES:
        # What is known before approval, and what is first seen when the form is opened after it (v0.4.17).
        known={'connected_browser':" Known now: a browser can be driven from this session. Not yet known: whether it can "
                                   "open the form's website. That is first seen after approval, when the form is opened.",
               'by_hand':" Not yet known: whether the tester's browser can open the form's website. That is first seen "
                         "after approval, when the form is opened."}
        known['packaged_window']=known['connected_browser']
        return 'Browser cases will be entered through: **'+BROWSER_ROUTES[route]+'**.'+(
            ' The cases will not be run in the web form unless a browser route becomes available. Until then the report rests on '
            "the plan and the form's rules, and every finding is marked as not tested in the web form." if route=='none' else known[route])
    return ('Browser cases will be entered through: **not stated**. Work out which browser routes are usable on this '
            'computer, tell the tester, and set browser_route in CAPABILITIES.json before asking for approval.')


def plan_markdown(data):
    lines=['# Plan for review','','The model must finish the expectations, cases and route trace before approval. No execution is authorized by this file.','',
           browser_route_line(data),'']
    if any(a.get('mode')=='submission' and 'browser' in a.get('routes',()) and a['proposal'].get('setup_route')=='browser_assisted'
           for a in data['assessments']):
        lines+=["Records saved from the signed-in browser carry the signed-in account's name.",'']
    lines+=['| Case | Proposed routes | Path basis | Resource dependencies |','| --- | --- | --- | --- |']
    for a in data['assessments']:
        dependencies=', '.join(sorted({str(d.get('dataset') or d['kind']) for d in a['dataset_dependencies']})) or 'none identified on supplied path'
        lines.append('| %s | %s | %s | %s |' % (a['case_id'],', '.join(a['routes']) or a['proposal'].get('status','unavailable'),a['path_status'],dependencies))
    if data['workbook'].get('attachment_inventory'):
        lines += ['', '### Files named by the workbook']
        for item in data['workbook']['attachment_inventory']:
            status = 'present in folder' if item['present_in_folder'] else 'absent from folder'
            lines.append(f"- {item['name']} — {status} ({', '.join(item['references'])})")
    if data.get('device_fields'):
        lines += ['', '### Device fields', '', 'Required fields that may need a camera, location, drawing or recording. '
                  'The browser may not be able to fill them; that is a coverage limit, never a form finding. '
                  'Say in the plan which cases reach them; when one does, the tester chooses how to go on (references/browser-execution.md, Fields the browser cannot fill). Check field plug-ins and other controls as well.', '']
        for f in data['device_fields']:
            cases = [a['case_id'] for a in data['assessments'] if f in a.get('device_fields', ())]
            untraced = [a['case_id'] for a in data['assessments'] if a['path_status'] != 'model_supplied']
            reach = 'reached by ' + ', '.join(cases) if cases else 'reached by no traced case'
            if untraced:
                reach += '; path not traced for ' + ', '.join(untraced)
            lines.append('- %s (%s%s%s), %s: %s' % (
                f['field'], f['type'], ', appearance ' + f['appearance'] if f['appearance'] else '',
                ', asks for a new capture' if f['appearance_asks_for_live_capture'] else '',
                f['source_reference']['location'], reach))
    for a in data['assessments']:
        lines+=['','### '+a['case_id']]
        lines.append('- Route proposal: ' + str(a['proposal']))
        if (a.get('input_readiness') or {}).get('note'):
            lines.append('- ' + a['input_readiness']['note'])
        for d in a.get('device_host',()):
            lines.append('- %s (%s) needs %s: %s on this host.' % (d['field'],d['type'],HOST_CONTROLS[d['control']],
                                                                    d['host'].replace('_',' ')))
        for plugin in a['plugin_dependencies']:
            lines.append('- Intervening plug-in: %s (%s). Name the widget check case and how the model will operate it.' % (plugin['field'],plugin['attachment']))
        for caveat in a['proposal'].get('caveats',[]):lines.append('- '+caveat)
        for key in ('diagnostics','local_rejections','conversions'):
            for item in a.get(key,[]):lines.append('- '+key.replace('_',' ')+': '+str(item))
        lines.append('- Workbook references: '+', '.join(r['location'] for r in a['source_references']))
    lines+=['','## Findings before execution','','Use file_fact, prediction with a named confirmation case, or owner_question. A duplicate code is a file fact; its respondent effect is not established by that fact.']
    for f in data['workbook']['file_facts']+data['findings']:lines.append('- '+str(f))
    lines+=['','Missing resources block their dependent path only. Continue unrelated feasible cases within scope.']
    return '\n'.join(lines)+'\n'


if __name__=='__main__':
    import argparse,json
    from durable_state import write_json
    parser=argparse.ArgumentParser(description='Enrich model-planned cases from the exact workbook')
    parser.add_argument('operation',choices=('plan','inventory','check-reference'))
    parser.add_argument('--workbook',required=True);parser.add_argument('--cases');parser.add_argument('--capabilities')
    parser.add_argument('--attachment-dir', action='append', default=[], help='Additional supplied attachment folder (including subfolders)')
    parser.add_argument('--findings');parser.add_argument('--out',required=True);parser.add_argument('--reference')
    args=parser.parse_args();load=lambda path:json.loads(_Path(path).read_text(encoding='utf-8-sig'))
    from zipfile import BadZipFile
    from openpyxl.utils.exceptions import InvalidFileException
    try:
        if args.operation=='inventory':
            result=workbook_facts(args.workbook, args.attachment_dir)
            devices=device_fields(result['fields'])
            if devices:result['device_fields']=devices
        elif args.operation=='check-reference':result=check_source_reference(workbook_facts(args.workbook),load(args.reference))
        else:
            result=plan_materials(args.workbook,load(args.cases),load(args.capabilities),findings=load(args.findings) if args.findings else (), attachment_dirs=args.attachment_dir)
            result['command']=_sys.argv
        destination=_Path(args.out)
        if args.operation in ('plan','inventory'):
            seq=1
            while destination.exists() or (args.operation=='plan' and destination.with_suffix('.md').exists()):
                seq+=1
                original=_Path(args.out)
                destination=original.with_name(f'{original.stem}-{seq}{original.suffix}')
        write_json(destination,result,exclusive=True)
        if args.operation=='plan':
            with destination.with_suffix('.md').open('x',encoding='utf-8') as stream:stream.write(plan_markdown(result))
        unavailable = [a['proposal'] for a in result.get('assessments', [])
                       if a['proposal'].get('status') in ('not_included', 'route_not_included')]
        print(json.dumps({'written': str(destination), 'not_included': unavailable}))
    except (OSError, ValueError, KeyError, TypeError, StopIteration, BadZipFile, InvalidFileException) as exc:
        parser.exit(2, f'Cannot {args.operation}: {exc}. Check the workbook, case inputs and output path, then rerun. Existing evidence is retained.\n')
