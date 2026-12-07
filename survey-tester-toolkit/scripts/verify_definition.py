"""OPTIONAL DIAGNOSTIC (v0.4.4): compare a frozen XLSForm and a supplied XForm without contacting a server.

This is not part of deployment acceptance. Normal deployment acceptance is identity and version
verification (deployment_identity.py). Many rows here describe ordinary compilation differences
(for example choice codes written 1.0 in the workbook and 1 in the XForm, or lookups that read a
server dataset instead of a local attachment); a "differing" or "unverified" row is not, by
itself, a form defect or a failed test. Use it only when a specific question calls for it.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import sys
sys.dont_write_bytecode = True  # keep the installed package byte-identical
sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling modules, also under python -I
from choice_codes import choice_code
from workbook import _settings, _rewrite_id

XF = 'http://www.w3.org/2002/xforms'
JR_COUNT = '{http://openrosa.org/javarosa}count'
NAME = r'[A-Za-z_][A-Za-z0-9_.-]*'
PATH = rf'/{NAME}(?:/{NAME})*'
RELATIVE = rf'current\(\)/(?:\.\./)+{NAME}(?:/{NAME})*'
TOKEN = re.compile(rf"""\s*(\$\{{{NAME}\}}|{RELATIVE}|{PATH}|'[^']*'|"[^"]*"|[0-9]+(?:\.[0-9]+)?|{NAME}|!=|<=|>=|[().,+*<>=-])""")
FUNCTIONS = set('abs boolean ceiling coalesce concat contains count count-selected date date-time decimal device-info duration false floor format-date if index indexed-repeat int max min not now number once position pulldata regex round selected string string-length substr sum today true'.split())
TYPES = {'integer':'int','decimal':'decimal','text':'string','note':'string','date':'date','time':'time',
         'datetime':'dateTime','geopoint':'geopoint','acknowledge':'string','calculate':'string',
         'select_one':'select1','select_multiple':'select','start':'dateTime','end':'dateTime',
         'deviceid':'string','hidden':'string'}
LIMITS = ['Checks supplied local bytes only. No fresh server observation or engine execution.',
          'Attachment inventory and local hashes do not establish remote attachment or workbook bytes.',
          'Expression comparison is limited to explicit token and reference transformations.']


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def local(node):
    return node.tag.rsplit('}', 1)[-1]


def xforms(node, name):
    return node.tag in (name, f'{{{XF}}}{name}')


# Cells that hold a name. SurveyCTO deploys a form whose name cell has whitespace around the name,
# so the name is read without it. Whitespace inside a name is left for the name check to refuse.
NAME_CELLS = {'survey': ('name',), 'choices': ('list_name', 'list name', 'value', 'name'), 'settings': ('form_id',)}


def rows(book, name, stray_whitespace=None):
    """Yield (sheet row, cells). Pass a list as ``stray_whitespace`` to receive (row, column) for
    each name cell that had spaces, tabs, line breaks or non-breaking spaces around its name."""
    values = iter(book[name].values)
    headers = next(values, ())
    for number, row in enumerate(values, 2):
        # Excel numeric whole numbers are stored codes, not display formatting. Text
        # such as '08' or '8.0' remains text and must not lose its meaningful spelling.
        def value(v):
            return str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)
        cells = {k: value(v) for k, v in zip(headers, row)
                 if isinstance(k, str) and v is not None and str(v).strip()}
        for column in NAME_CELLS.get(name, ()):
            text = cells.get(column)
            if text is not None and text != text.strip():
                cells[column] = text.strip()
                if stray_whitespace is not None:
                    stray_whitespace.append((number, column))
        yield number, cells


class BlockStructureError(ValueError):
    pass


def fields(book, form_id, *, strict_end_names=True, unnamed_notes=None, end_name_mismatches=None,
           stray_whitespace=None):
    """Yield each named survey row. A note row with no name is skipped, never refused.

    Pass a list as ``unnamed_notes`` to receive the sheet row numbers of the notes skipped, and a
    list as ``stray_whitespace`` to receive (row, column) for each name read without the whitespace
    around it."""
    stack = []
    for row, cells in rows(book, 'survey', stray_whitespace):
        parts = cells.get('type', '').strip().split()
        if not parts:
            continue
        if parts[0] in ('begin_group','begin_repeat','end_group','end_repeat'):
            parts = parts[0].split('_')
        if parts[0] == 'end' and len(parts) == 2:
            if not stack or stack[-1][1] != parts[1] or strict_end_names and cells.get('name', stack[-1][0]) != stack[-1][0]:
                opened = '/'.join(name for name, _ in stack) or '(none)'
                raise BlockStructureError(f"survey row {row}: {cells.get('type')} {cells.get('name', '')}; "
                                          f"open path {opened}")
            if cells.get('name', stack[-1][0]) != stack[-1][0] and end_name_mismatches is not None:
                end_name_mismatches.append((row, stack[-1][0], cells['name']))
            stack.pop()
            continue
        name = cells.get('name', '')
        if not name and parts[0] == 'note':
            # A note shows text and stores nothing, so a row without a name has no field to read.
            if unnamed_notes is not None:
                unnamed_notes.append(row)
            continue
        if not re.fullmatch(NAME, name):
            raise ValueError(f'Invalid or missing field name {name!r} at survey row {row}. Use a unique XLSForm field name.')
        path = '/'+ '/'.join([form_id, *(n for n, _ in stack), name])
        kind = parts[1] if parts[0] == 'begin' else parts[0]
        yield path, row, kind, cells, parts[1] if parts[0].startswith('select_') and len(parts) >= 2 else None
        if kind in ('group','repeat'):
            stack.append((name,kind))
    if stack:
        raise BlockStructureError('survey ends with unclosed block: ' + '/'.join(name for name, _ in stack))


def expression(value, names, paths, *, itemset_context=None):
    tokens = []
    value = value.strip()
    while value:
        match = TOKEN.match(value)
        if not match:
            return None
        token = match[1]
        value = value[match.end():]
        if token.startswith('${'):
            candidates = names.get(token[2:-1], ())
            if len(candidates) != 1:
                return None
            token = candidates[0]
        elif token.startswith('current()/'):
            if not itemset_context:
                return None
            steps = token.removeprefix('current()/').split('/')
            parents = steps.count('..')
            base = itemset_context.split('/')[:-1]
            if not 0 < parents < len(base):
                return None
            token = '/'.join(base[:-parents]+steps[parents:])
        if token.startswith('/') and token not in paths:
            return None
        if token[0] in "'\"":
            token = ('literal', token[1:-1])
        elif re.fullmatch(NAME, token) and value.lstrip().startswith('(') and token not in FUNCTIONS:
            return None
        tokens.append(token)
    return tokens


def compare(source, compiled, names, paths, *, itemset_context=None):
    if not source or not compiled:
        return 'matched' if not source and not compiled else 'differing'
    a = expression(source,names,paths)
    b = expression(compiled,names,paths,itemset_context=itemset_context)
    if a is None or b is None:
        return 'unverified'
    return 'matched' if a == b else 'differing'


def copy_structure(source, copy, source_id, target_id, coord):
    if source_id == target_id:
        return 'matched' if source.read_bytes() == copy.read_bytes() else 'differing'
    with ZipFile(source) as original, ZipFile(copy) as prepared:
        if set(original.namelist()) != set(prepared.namelist()) or len(set(prepared.namelist())) != len(prepared.namelist()):
            return 'differing'
        settings = _settings(original)
        for member in original.namelist():
            before, after = original.read(member), prepared.read(member)
            if member != settings and before != after:
                return 'differing'
            if member == settings and _rewrite_id(before, coord, 'placeholder') != _rewrite_id(after, coord, 'placeholder'):
                return 'differing'
    return 'matched'


def verify(source, copy, manifest, compiled, recorded, attachments=()):
    from openpyxl import load_workbook
    inputs = {name:sha(path) for name,path in [('source',source),('copy',copy),('compiled_xml',compiled)]}
    items = []
    def add(check, status, path=None, row=None, expected=None, observed=None):
        items.append(dict(check=check,status=status,path=path,workbook_row=row,expected=expected,observed=observed))
    def equal(check, expected, observed, path=None, row=None):
        add(check,'matched' if expected == observed else 'differing',path,row,expected,observed)
    def receipt():
        return {'method':'local-compiled-definition/1','role':'optional_diagnostic_not_a_deployment_gate','input_sha256':inputs,
                'counts':dict(Counter(i['status'] for i in items)), 'items':items, 'limitations':LIMITS}
    for key, expected in [('source',manifest.get('source_sha256')),('copy',manifest.get('copy_sha256')),
                          ('compiled_xml',recorded.get('compiled_sha256'))]:
        if not isinstance(expected,str) or not re.fullmatch('[0-9a-f]{64}',expected):
            add(key+'_sha256','unverified',observed=inputs[key])
        else:
            equal(key+'_sha256',expected,inputs[key])
    for key in ('server','group_id','form_id'):
        expected = manifest.get('target_form_id' if key=='form_id' else key)
        actual = recorded.get('target',{}).get(key)
        if expected is not None and actual is not None:
            equal('recorded_target_'+key,expected,actual)
    attached = {path.name:sha(path) for path in attachments}
    inputs['local_attachments'] = attached
    expected_files = {a.get('name',a.get('upload_name')):a['sha256'] for a in manifest.get('attachments',[])}
    equal('local_attachment_hashes',expected_files,attached)
    listed = recorded.get('attachments')
    if isinstance(listed,list):
        equal('recorded_attachment_inventory',sorted(expected_files),sorted(listed))
    else:
        add('recorded_attachment_inventory','unverified',expected=sorted(expected_files))
    add('remote_workbook_bytes','unverified')
    add('remote_attachment_bytes','unverified')
    if any(i['status']=='differing' and i['check'].endswith('_sha256') for i in items):
        return receipt()

    original = load_workbook(source,read_only=True,data_only=True)
    book = load_workbook(copy,read_only=True,data_only=True)
    try:
        form_id = manifest['target_form_id']
        settings = next(rows(book,'settings'))[1]
        origin = next(rows(original,'settings'))[1]
        headers = [c.value for c in book['settings'][1]]
        coord = book['settings'].cell(2,headers.index('form_id')+1).coordinate
        equal('copy_form_id',form_id,settings.get('form_id'))
        equal('source_form_id',manifest.get('source_form_id'),origin.get('form_id'))
        equal('copy_version',str(manifest.get('cached_version')),settings.get('version'))
        try:
            add('id_only_workbook_copy',copy_structure(source,copy,origin['form_id'],form_id,coord))
        except (ValueError, KeyError, StopIteration):
            add('id_only_workbook_copy','unverified')
        unnamed_notes, end_name_mismatches = [], []
        try:
            entries = list(fields(book,form_id,strict_end_names=False,unnamed_notes=unnamed_notes,
                                  end_name_mismatches=end_name_mismatches))
            for end_row, opening, closing in end_name_mismatches:
                add('end_name_mismatch','unverified',row=end_row,expected=opening,observed=closing)
            for skipped_row in unnamed_notes:
                add('unnamed_note_skipped','unverified',row=skipped_row)
        except BlockStructureError as error:
            add('workbook_block_structure', 'unverified', observed=str(error))
            return receipt()
        choices = defaultdict(list)
        if 'choices' in book.sheetnames:
            for _, row in rows(book,'choices'):
                if 'list_name' in row and ('value' in row or 'name' in row):
                    choices[row['list_name']].append(row)
    finally:
        book.close()
        original.close()

    root = ET.parse(compiled).getroot()
    models = [node for node in root.iter() if xforms(node,'model')]
    if len(models) != 1:
        add('primary_model','unverified')
        return receipt()
    model, = models
    instances = [node for node in model if xforms(node,'instance')]
    primary = [node[0] for node in instances if not node.get('id') and len(node)==1 and not node.get('src')]
    if not primary and len(instances) and len(instances[0]) == 1 and instances[0][0].get('id') == form_id:
        primary = [instances[0][0]]
    if len(primary) != 1:
        add('primary_instance','unverified')
        return receipt()
    data, = primary
    equal('compiled_form_id',form_id,data.get('id'))
    equal('compiled_version',settings.get('version'),data.get('version'))
    if recorded.get('version') is not None:
        equal('recorded_version',str(recorded['version']),data.get('version'))
    lookup = defaultdict(list)
    def walk(node,path):
        lookup[path].append(node)
        for child in node:
            walk(child,path+'/'+local(child))
    walk(data,'/'+local(data))
    paths = {path for path,*_ in entries}
    names = defaultdict(list)
    for path in sorted(paths):
        names[path.rsplit('/',1)[-1]].append(path)
    binds = defaultdict(list)
    controls = defaultdict(list)
    repeats = defaultdict(list)
    groups = defaultdict(list)
    for node in root.iter():
        if xforms(node,'bind'):
            binds[node.get('nodeset',node.get('ref'))].append(node)
        elif xforms(node,'select') or xforms(node,'select1'):
            controls[node.get('ref',node.get('nodeset'))].append(node)
        elif xforms(node,'repeat'):
            repeats[node.get('nodeset',node.get('ref'))].append(node)
        elif xforms(node,'group'):
            groups[node.get('ref',node.get('nodeset'))].append(node)
    secondary = defaultdict(list)
    for obj in instances:
        if obj.get('id'):
            secondary[obj.get('id')].append(obj)
    for extra_path in sorted(p for p in binds if p not in paths and p):
        for bind in binds[extra_path]:
            rules = {k: bind.get(k) for k in ('constraint','relevant','calculate','required') if bind.get(k)}
            if rules:
                add('compiler_generated_or_unmapped_bind','unverified',extra_path,observed=rules)
    for path, row, kind, cell, choice_list in entries:
        parent, name = path.rsplit('/',1)
        parents = lookup.get(parent, ())
        with_child = sum(any(local(child)==name for child in node) for node in parents)
        add('instance_path','matched' if parents and with_child==len(parents) else 'differing',
            path,row,len(parents) or 1,with_child)
        if kind == 'repeat':
            repeat = repeats[path]
            equal('repeat_path',1,len(repeat),path,row)
            if len(repeat)==1 and cell.get('repeat_count'):
                want, have = cell['repeat_count'], repeat[0].get(JR_COUNT,'')
                add('repeat_count',compare(want,have,names,paths),path,row,want,have)
        elif kind == 'group':
            add('group_path','matched' if groups[path] else 'unverified',path,row)
        bind = binds[path]
        relevant = any(cell.get(key) for key in ('constraint','relevance','calculation','required'))
        if len(bind) != 1:
            if len(bind)>1:
                add('unique_bind','unverified',path,row,1,len(bind))
            elif relevant or (kind not in ('group','repeat') and path in lookup):
                add('bind_path','differing',path,row)
        else:
            bind, = bind
            actual_type = bind.get('type')
            expected_type = TYPES.get(kind)
            if actual_type and ':' in actual_type:
                add('type','unverified',path,row,expected_type,actual_type)
            elif expected_type:
                equal('type',expected_type,actual_type,path,row)
            elif kind not in ('group','repeat'):
                add('type','unverified',path,row,kind,actual_type)
            for key, attr in [('constraint','constraint'),('relevance','relevant'),('calculation','calculate'),('required','required')]:
                want, have = cell.get(key,''),bind.get(attr,'')
                if key == 'required':
                    want = {'yes':'true()','true':'true()','1':'true()','no':'','false':'','0':''}.get(want.lower(),want)
                    if have == 'false()':
                        have = ''
                if want or have:
                    add(key,compare(want,have,names,paths),path,row,want,have)
            calc = cell.get('calculation','')
            for name in re.findall(r"""pulldata\(\s*['"]([^'"]+)['"]""",calc):
                equal('lookup_attachment_name',True,any(Path(f).stem==name for f in expected_files),path,row)
        if not choice_list:
            continue
        control = controls[path]
        if len(control)!=1:
            add('choice_control','differing',path,row,1,len(control))
            continue
        control, = control
        equal('choice_control_type',TYPES[kind],local(control),path,row)
        selection(control,path,row,cell,choice_list,choices,secondary,names,paths,add,equal)
    return receipt()


def selection(control,path,row,cell,choice_list,choices,secondary,names,paths,add,equal):
    def values(nodes, name, namespace=True):
        return [child.text for n in nodes for child in n if (xforms(child,name) if namespace else local(child)==name)]
    wanted = choices[choice_list]
    expected = [r.get('value',r.get('name')) for r in wanted]
    inventory = {(choice_list, code) for code in expected if code is not None}

    def compare_codes(actual):
        # Preserve the raw spellings in the diagnostic and compare in the original order.
        projected = [choice_code(choice_list, code, inventory) for code in actual]
        matched = projected == expected and None not in projected
        add('choice_codes', 'matched' if matched else 'differing', path, row, expected, actual)

    itemsets = [node for node in control if xforms(node,'itemset')]
    if not itemsets:
        actual = values([node for node in control if xforms(node,'item')],'value')
        compare_codes([v for v in actual if v is not None])
        add('static_choice_list_association','unverified',path,row,choice_list,'inline codes only')
        if cell.get('choice_filter'):
            add('choice_filter','differing',path,row,cell['choice_filter'],None)
        return
    nodeset = itemsets[0].get('nodeset','') if len(itemsets)==1 else ''
    shape = re.fullmatch(r"""instance\(\s*(['"])([\w.-]+)\1\s*\)/root/item(?:\[(.*)\])?""",nodeset,re.S)
    if not shape:
        add('itemset_representation','unverified',path,row,choice_list,nodeset)
        return
    instance_id, predicate = shape[2],shape[3] or ''
    equal('choice_list_association',choice_list,instance_id,path,row)
    children = secondary[instance_id]
    value_refs = [n.get('ref') for n in itemsets[0] if xforms(n,'value')]
    if len(children)!=1 or value_refs!=['name'] or len(children[0])!=1 or local(children[0][0])!='root':
        add('itemset_values','unverified',path,row,expected,nodeset)
    else:
        options = [node for node in children[0][0] if local(node)=='item']
        actual = values(options,'name',namespace=False)
        compare_codes([v for v in actual if v is not None])
        if any('filter' in option for option in wanted):
            expected_filters = [[r.get('value',r.get('name')),r.get('filter','')] for r in wanted]
            actual_filters = [[(values([o],key,False) or [''])[0] for key in ('name','filter')] for o in options]
            projected = [[choice_code(choice_list, code, inventory), value] for code, value in actual_filters]
            add('choice_filter_inputs', 'matched' if projected == expected_filters else 'differing',
                path, row, expected_filters, actual_filters)
    want = cell.get('choice_filter','')
    if want or predicate:
        add('choice_filter',compare(want,predicate,names,paths,itemset_context=path),path,row,want,predicate)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('source','copy','manifest','compiled','recorded'):
        p.add_argument(name,type=Path)
    p.add_argument('--attachment',action='append',default=[],type=Path)
    args = p.parse_args()
    try:
        result = verify(args.source,args.copy,json.loads(args.manifest.read_text(encoding='utf-8-sig')),args.compiled,
                        json.loads(args.recorded.read_text(encoding='utf-8-sig')),args.attachment)
        result['input_sha256'].update(manifest=sha(args.manifest),recorded=sha(args.recorded))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, ET.ParseError) as error:
        p.exit(2,f'local_definition_check_unavailable: {type(error).__name__}\n')
    print(json.dumps(result,indent=2))
    return int(bool(result['counts'].get('differing')))


if __name__ == '__main__':
    raise SystemExit(main())
