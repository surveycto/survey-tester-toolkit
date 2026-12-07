"""Local workbook preparation and edits, shared by both editions. Origin: this project, stable 6a001bc deployment.py."""
import argparse
import hashlib
from datetime import datetime
from io import BytesIO
import json
from pathlib import Path
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import posixpath
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile
from deployment_identity import prepared_version_check
MAIN = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
REL = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
ID = re.compile(r'[a-zA-Z0-9_-]+')

def sha(data):
    return hashlib.sha256(data).hexdigest()


def proposal(mode, source_id, target_id=None, prefix=None):
    if mode is None:
        return {'decision_required': 'Create a new test deployment or bind an existing deployment?'}
    if mode not in ('new', 'existing') or not target_id or not ID.fullmatch(target_id):
        raise ValueError('valid_mode_and_target_required')
    if mode == 'new' and (target_id == source_id or not prefix or not target_id.startswith(prefix)):
        raise ValueError('new_target_must_differ_and_match_configured_prefix')
    return {'mode': mode, 'source_form_id': source_id, 'target_form_id': target_id,
            'availability': 'unverified' if mode == 'new' else None,
            'binding': 'unverified'}


def attachment_manifest(paths):
    records = [{'name': p.name, 'sha256': sha(p.read_bytes())} for p in map(Path, paths)]
    if len({record['name'] for record in records}) != len(records):
        raise ValueError('duplicate_attachment_name')
    return records


def _settings(source, sheet_name="settings"):
    workbook = ET.fromstring(source.read('xl/workbook.xml'))
    settings = next(s for s in workbook.iter(MAIN+'sheet') if s.get('name') == sheet_name)
    rel_id = settings.attrib[REL+'id']
    rels = ET.fromstring(source.read('xl/_rels/workbook.xml.rels'))
    dest = next(r.attrib['Target'] for r in rels if r.get('Id') == rel_id)
    member = dest[1:] if dest.startswith('/') else posixpath.normpath('xl/'+dest)
    if not member.startswith('xl/worksheets/'):
        raise ValueError('unsupported_settings_relationship')
    return member


def _rewrite_id(xml, coordinate, target_id):
    coord = re.escape(coordinate.encode())
    cell_pattern = rb'(<c\b(?=[^>]*\br=(?:"'+coord+rb'"|\x27'+coord+rb'\x27))[^>]*>)(.*?)</c>'
    def replace(match):
        tag, body = match.groups()
        if not re.fullmatch(rb'\s*(?:<is>.*?</is>|<v>[^<]*</v>)\s*', body, re.DOTALL):
            raise ValueError('unsupported_form_id_cell')
        tag = re.sub(rb'\s+t=(?:"[^"]*"|\x27[^\x27]*\x27)', b'', tag)
        return tag[:-1]+b' t="inlineStr"><is><t>'+target_id.encode()+b'</t></is></c>'
    result, n = re.subn(cell_pattern, replace, xml, flags=re.DOTALL)
    if n != 1:
        raise ValueError('form_id_cell_not_unique')
    return result


def replace_cell(xml, cell, value, *, allow_missing=False):
    """Change a literal in one existing row without rewriting unrelated XML or formula caches."""
    from xml.sax.saxutils import escape
    from openpyxl.utils.cell import coordinate_to_tuple
    row, col = coordinate_to_tuple(cell)
    tag = (f'<c r="{cell}"><v>{value}</v></c>' if type(value) in (int, float) else
           f'<c r="{cell}" t="inlineStr"><is><t xml:space="preserve">{escape(str(value))}</t></is></c>').encode()
    rx = rb'<c\b(?=[^>]*\br="' + cell.encode() + rb'")(?:[^>]*/>|[^>]*>.*?</c>)'
    new, n = re.subn(rx, lambda _: tag, xml, flags=re.S)
    if n == 1:
        return new
    if n or not allow_missing:
        raise ValueError(f'Cannot locate a unique cell {cell} in the worksheet.')
    row_rx = rb'(<row\b(?=[^>]*\br="' + str(row).encode() + rb'")[^>]*>)(.*?)(</row>)'
    def insert(match):
        body = match[2]
        at = next((m.start() for m in re.finditer(rb'<c\b[^>]*\br="([A-Z]+[0-9]+)"', body)
                   if coordinate_to_tuple(m[1].decode())[1] > col), len(body))
        return match[1] + body[:at] + tag + body[at:] + match[3]
    new, n = re.subn(row_rx, insert, xml, flags=re.S)
    if n != 1:
        raise ValueError(f'No existing worksheet row for {cell}. Supply a revised workbook to add rows.')
    return new


def prepare_copy(source, output, target_id, prefix, attachments=()):
    """Change only the literal ID cell. Preserve all other ZIP member content."""
    from openpyxl import load_workbook
    original = Path(source).read_bytes()
    work = load_workbook(BytesIO(original), read_only=True)
    try:
        sheet = work['settings']
        headers = [c.value for c in sheet[1]]
        if headers.count('form_id') != 1 or headers.count('version') > 1:
            raise ValueError('unique_form_id_and_version_headers_required')
        id_cell = sheet.cell(2, headers.index('form_id')+1)
        from openpyxl.utils import get_column_letter
        version_coord = get_column_letter(headers.index('version')+1) + '2' if 'version' in headers else None
        version_cell = sheet[version_coord] if version_coord else None
        if not isinstance(id_cell.value, str) or id_cell.data_type == 'f':
            raise ValueError('literal_source_id_required')
        plan = proposal('new', id_cell.value.strip(), target_id, prefix)  # the ID is read without stray whitespace
        coordinate = id_cell.coordinate
        version_formula = version_cell.value if version_cell and version_cell.data_type == 'f' else None
    finally:
        work.close()
    cached = load_workbook(BytesIO(original), read_only=True, data_only=True)
    try:
        version_value = cached['settings'][version_coord].value if version_coord else None
        if isinstance(version_value, str) and not version_value.strip():
            version_value = None
        materialized = bool(version_formula and version_value is None)
        if materialized:
            version_value = int(datetime.now().strftime('%y%m%d%H%M'))
    finally:
        cached.close()

    parts = attachment_manifest(attachments)
    buffer = BytesIO()
    with ZipFile(BytesIO(original)) as before, ZipFile(buffer, 'w') as after:
        member = _settings(before)
        if len(set(before.namelist())) != len(before.namelist()):
            raise ValueError('duplicate_workbook_members')
        for entry in before.infolist():
            content = before.read(entry)
            if entry.filename == member:
                content = _rewrite_id(content, coordinate, target_id)
                if materialized:
                    content = replace_cell(content, version_coord, version_value)
            after.writestr(entry, content)
    built = buffer.getvalue()
    # Reopen the candidate with the same reader used during preparation.
    check = load_workbook(BytesIO(built), read_only=True)
    try:
        if check['settings'][coordinate].value != target_id:
            raise ValueError('prepared_identity_unverified')
    finally:
        check.close()
    with Path(output).open('xb') as stream:
        stream.write(built)
    return {**plan, 'source_sha256': sha(original), 'copy_sha256': sha(built),
            'edited_cell': coordinate, 'version_formula': version_formula,
            'materialized_version': {'cell': version_coord, 'value': version_value} if materialized else None,
            'version_warning': 'This form has no version. Future updates to this form may need a version.' if version_value is None else None,
            'cached_version': version_value, 'attachments': parts}


def _sheet_bounds(ws):
    """Rows and columns in use; counted from the cells when the workbook stores no sheet size."""
    if ws.max_row is None or ws.max_column is None:
        try:
            ws.calculate_dimension(force=True)
        except UnboundLocalError:  # a sheet with no rows at all
            return 0, 0
    return ws.max_row or 0, ws.max_column or 0


def further_edit(source, output, binding, edits, *, reason, authorization, finding=None):
    """Apply explicitly approved literal cell replacements; preserve other ZIP members."""
    from html import escape
    from openpyxl import load_workbook
    from deployment_identity import resolve_version
    if not reason or not authorization or not edits:
        raise ValueError('edit_reason_and_existing_authorization_required')
    original = Path(source).read_bytes()
    if sha(original) != binding['copy_sha256']: raise ValueError('deployment_binding_mismatch')
    wb = load_workbook(BytesIO(original), read_only=True)
    changes, members = [], {}
    try:
        with ZipFile(BytesIO(original)) as z:
            for edit in edits:
                sheet, cell, value = edit['sheet'], edit['cell'], edit['value']
                if not re.fullmatch(r'[A-Z]+[1-9][0-9]*', cell) or not isinstance(value, (str, int, float)):
                    raise ValueError('literal_cell_edit_required')
                if sheet == 'settings' and re.fullmatch(r'[A-Z]+1', cell):
                    raise ValueError('Settings headers define the target identity. Supply a revised workbook for a header change.')
                old = wb[sheet][cell]
                if old.data_type == 'f' and edit.get('replace_formula') is not True:
                    raise ValueError('explicit_formula_replacement_required')
                if sheet == 'settings' and cell == wb[sheet].cell(2, [c.value for c in wb[sheet][1]].index('form_id') + 1).coordinate:
                    raise ValueError('target_identity_edit_forbidden')
                member = _settings(z, sheet)
                xml = members.get(member, z.read(member))
                from openpyxl.utils.cell import coordinate_to_tuple
                rr, cc = coordinate_to_tuple(cell)
                max_row, max_column = _sheet_bounds(wb[sheet])
                if rr > max_row or cc > max_column:
                    raise ValueError('Adding a row or column requires a revised workbook from the tester.')
                members[member] = replace_cell(xml, cell, value, allow_missing=True)
                changes.append({'sheet': sheet, 'cell': cell, 'before': old.value, 'after': value})
    finally: wb.close()
    buffer = BytesIO()
    with ZipFile(BytesIO(original)) as before, ZipFile(buffer, 'w') as after:
        for entry in before.infolist(): after.writestr(entry, members.get(entry.filename, before.read(entry)))
    built = buffer.getvalue()
    resolved = resolve_version(built)
    if not resolved.get('form_id') or resolved['form_id'] != binding.get('target_form_id'):
        raise ValueError('Corrected workbook form_id differs from the bound target. Check the original copy and its manifest.')
    with Path(output).open('xb') as stream: stream.write(built)
    return {**binding, 'predecessor_copy_sha256': sha(original), 'copy_sha256': sha(built),
            'edited_cells': changes, 'correction': reason, 'authorization': authorization, 'finding_id': finding,
            'cached_version': resolved['version'], 'prepared_version_check': prepared_version_check(output)}


FIELD_KINDS = {'date': 'date', 'datetime': 'datetime', 'start': 'datetime', 'end': 'datetime', 'time': 'time',
               'select_multiple': 'select_multiple'}


def form_fields(path):
    """What the saved-value comparison needs from the form: for each field name, the repeats it sits in
    (outermost first; ordinary groups are left out, as in the wide CSV), its kind when it is a date,
    date-and-time, time or multiple choice, and a multiple choice's codes. A name used twice is left out."""
    from openpyxl import load_workbook
    from verify_definition import fields as read_fields, rows
    book = load_workbook(path, read_only=True, data_only=False)
    try:
        lists = {}
        if 'choices' in book.sheetnames:
            for _, cells in rows(book, 'choices'):
                name = cells.get('list_name', cells.get('list name'))
                code = cells.get('value', cells.get('name'))
                if name and code is not None:
                    lists.setdefault(name, []).append(code)
        repeats, found, seen = set(), {}, {}
        for field_path, _, kind, cells, list_name in read_fields(book, 'form', strict_end_names=False):
            if kind == 'repeat':
                repeats.add(field_path)
            if kind in ('group', 'repeat'):
                continue
            steps = field_path.split('/')
            info = {'repeats': [steps[n] for n in range(2, len(steps) - 1) if '/'.join(steps[:n + 1]) in repeats]}
            if kind in FIELD_KINDS:
                info['kind'] = FIELD_KINDS[kind]
            if kind == 'select_multiple' and list_name in lists:
                info['choice_codes'] = lists[list_name]
            seen[steps[-1]] = seen.get(steps[-1], 0) + 1
            found[steps[-1]] = info
    finally:
        book.close()
    return {name: info for name, info in found.items() if seen[name] == 1}


def append_journal(path, event):
    import os
    import datetime
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    with os.fdopen(fd, 'a', encoding='utf-8') as stream:
        stream.write(json.dumps({'time': datetime.datetime.now(datetime.timezone.utc).isoformat(), **event}) + '\n')
        stream.flush(); os.fsync(stream.fileno())

def _run(argv=None):
    import sys
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == 'further-edit':
        parser = argparse.ArgumentParser(description='Apply approved literal edits to a working workbook copy.')
        parser.add_argument('operation')
        for name in ('copy','manifest','edits','out','reason','authorization'):parser.add_argument('--'+name,required=True)
        parser.add_argument('--finding')
        a=parser.parse_args(argv)
        if Path(a.out+'.manifest.json').exists():
            raise FileExistsError(a.out+'.manifest.json')
        result=further_edit(a.copy,a.out,json.loads(Path(a.manifest).read_text(encoding='utf-8-sig')),json.loads(Path(a.edits).read_text(encoding='utf-8-sig')),reason=a.reason,authorization=a.authorization,finding=a.finding)
        with Path(a.out+'.manifest.json').open('x', encoding='utf-8') as f:f.write(json.dumps(result,indent=2)+'\n')
    else:
        parser=argparse.ArgumentParser(description='Prepare a local test copy and manifest. No server access.')
        for name in ('source','output','target_id','prefix'):parser.add_argument(name)
        parser.add_argument('--attachment',type=Path,action='append',default=[]);parser.add_argument('--manifest',type=Path)
        a=parser.parse_args(argv);manifest=a.manifest or Path(a.output+'.manifest.json')
        with manifest.open('x', encoding='utf-8') as f:
            try:
                result=prepare_copy(a.source,a.output,a.target_id,a.prefix,a.attachment)
                f.write(json.dumps(result,indent=2)+'\n')
            except BaseException:manifest.unlink(missing_ok=True);raise
    print(json.dumps(result,indent=2));return 0

def main(argv=None):
    from zipfile import BadZipFile
    from openpyxl.utils.exceptions import InvalidFileException
    try:
        return _run(argv)
    except FileExistsError as exc:
        print(f'Output already exists: {exc}. Choose a new copy and manifest path.', file=sys.stderr)
    except (OSError, KeyError, ValueError, StopIteration, InvalidFileException, BadZipFile) as exc:
        print(f'Cannot prepare the workbook: {exc}. Check the XLSX file, settings sheet, target and attachments.', file=sys.stderr)
    return 2

if __name__=='__main__':raise SystemExit(main())
