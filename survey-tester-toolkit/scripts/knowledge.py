"""SurveyCTO knowledge consultation: MCP first where applicable, local skill references as fallback.

Classifies MCP operations, refuses an unconsented file upload, and keeps a record of
which sources were actually consulted. MCP answers are a source to weigh, not a
guarantee; conflicting sources are kept side by side.
"""
from datetime import date
import json
from pathlib import Path, PureWindowsPath, PurePosixPath

# Operation classes. Unknown operations need review before use.
OPERATIONS = {
    'get_surveycto_mcp_capabilities': 'credential_free_query',
    'kb_search': 'credential_free_query',
    'get_surveycto_primer': 'credential_free_query',
    'start_xlsform_session': 'file_upload',
    'get_xlsform_summary': 'uploaded_file_session',
    'xls_get_row': 'uploaded_file_session',
    'xls_get_rows': 'uploaded_file_session',
    'xls_apply_patches': 'uploaded_file_session',
    'export_xlsform': 'uploaded_file_session',
    'end_xlsform_session': 'uploaded_file_session',
}
SOURCES = {'surveycto_mcp', 'surveycto_skill_local', 'surveycto_documentation', 'study_materials'}
OUTCOMES = {'answered', 'no_relevant_result', 'unavailable', 'failed', 'declined', 'not_needed'}
# v0.4.4: what an outcome means for the next step. An empty search is never "unsupported".
NEXT = {
    'answered': 'weigh the answer with its source; it is not proof',
    'no_relevant_result': 'continue to the SurveyCTO skill references and the official documentation; an empty '
                          'search says nothing about whether SurveyCTO supports the feature',
    'unavailable': 'continue with the next source and disclose the gap',
    'failed': 'continue with the next source and disclose the failure',
    'declined': 'continue locally and disclose the choice',
    'not_needed': 'nothing further',
}
SKILL_STATES = ('available', 'missing', 'load_failed')


class KnowledgeError(ValueError):
    pass


def classify(tool):
    name = tool.rsplit('__', 1)[-1]
    return OPERATIONS.get(name, 'unknown')


def plan(mcp, skill, upload_permission='not_asked'):
    """Consultation order and disclosures. Never blocks local preparation.

    mcp: available | unavailable | failed. skill: available | missing.
    upload_permission: granted | declined | not_asked.
    """
    if mcp not in ('available', 'unavailable', 'failed') or skill not in SKILL_STATES:
        raise KnowledgeError('unknown_state')
    order, disclosures = [], []
    if mcp == 'available':
        order.append('surveycto_mcp:credential_free_query')
    else:
        disclosures.append('SurveyCTO MCP %s; local references used instead.' % mcp)
    if skill == 'available':
        order.append('surveycto_skill_local')
    elif skill == 'load_failed':
        disclosures.append('The SurveyCTO skill was found but could not be loaded through the host skill mechanism. '
                           'This run uses the documented fallback (the official documentation, the MCP knowledge '
                           'tools where available, and the form) and is not a full-skill consultation.')
    else:
        disclosures.append('The public SurveyCTO skill is not installed. Install it from the official SurveyCTO '
                           'source through the host skill mechanism; until then interpretation relies on the '
                           'form, study materials and any MCP answers, and is disclosed as such.')
    upload = mcp == 'available' and upload_permission == 'granted'
    if mcp == 'available' and upload_permission == 'not_asked':
        disclosures.append('Workbook inspection through the MCP uploads the file to SurveyCTO\'s assistant '
                           'service; ask before any upload.')
    if upload_permission == 'declined':
        disclosures.append('Remote workbook inspection declined; the workbook was read locally only.')
    if upload:
        order.append('surveycto_mcp:file_upload')
    return {'order': order, 'upload_allowed': upload, 'disclosures': disclosures,
            'local_preparation_blocked': False}


class KnowledgeLog:
    """Append-only consultation record for the report's knowledge-sources section."""

    def __init__(self, path, upload_permission='not_asked'):
        self.path = Path(path)
        self.upload_permission = upload_permission

    def record(self, source, outcome, *, operation=None, query=None, version=None, note=None, when=None):
        if source not in SOURCES or outcome not in OUTCOMES:
            raise KnowledgeError('unknown_source_or_outcome: sources = %s; outcomes = %s' %
                                 (', '.join(sorted(SOURCES)), ', '.join(sorted(OUTCOMES))))
        kind = classify(operation) if operation else None
        warning = None
        if source == 'surveycto_mcp':
            if kind == 'unknown':
                warning = 'Unclassified consultation. Record the source and what was read. Obtain permission before transferring any file.'
                if any(word in (operation or '').lower() for word in ('upload','send_file','import_file')):
                    kind = 'file_upload'
            if kind in ('file_upload', 'uploaded_file_session') and self.upload_permission != 'granted' \
                    and outcome not in ('declined', 'not_needed'):
                raise KnowledgeError('upload_permission_required')
        if source == 'surveycto_skill_local' and operation and ('/' in operation or '\\' in operation):
            path = PurePosixPath(operation.replace(chr(92), '/'))
            if path.is_absolute() or PureWindowsPath(operation).drive or '..' in path.parts:
                raise KnowledgeError('Use a skill-relative reference, for example references/field-types.md.')
            if path.parts[0] == 'references':
                operation = 'references:' + '/'.join(path.parts[1:])
        entry = {'source': source, 'operation': operation, 'operation_class': kind, 'query': query,
                 'outcome': outcome, 'version': version, 'date': when or date.today().isoformat(), 'note': note,
                 'next': NEXT[outcome]}
        if warning:
            entry['warning'] = warning
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(entry, sort_keys=True) + '\n')
        return entry

    def entries(self):
        if not self.path.exists():
            return []
        return [json.loads(x) for x in self.path.read_text(encoding='utf-8-sig').splitlines() if x.strip()]

    def consultation_status(self):
        """'full_skill' only when the SurveyCTO skill itself was loaded and answered; else 'fallback'."""
        entries = self.entries()
        skill = [e for e in entries if e['source'] == 'surveycto_skill_local']
        if any(e['outcome'] == 'answered' and
               (e.get('operation') or '').lower().startswith('references:') and
               (e['operation'].partition(':')[2]).strip() for e in skill):
            status = 'full_skill'
        elif skill or entries:
            status = 'fallback'
        else:
            status = 'not_consulted'
        open_questions = [e for e in entries if e['outcome'] in ('no_relevant_result', 'unavailable', 'failed')
                          and not any(x['outcome'] == 'answered' and x.get('query') == e.get('query')
                                      for x in entries)]
        return {'status': status, 'sources_consulted': sorted({e['source'] for e in entries
                                                               if e['outcome'] == 'answered'}),
                'unanswered_queries': [e.get('query') for e in open_questions],
                'statement': {'full_skill': 'A named SurveyCTO skill reference answered a recorded question.',
                              'fallback': 'The SurveyCTO skill was not consulted in full; the sources listed were '
                                          'used instead (fallback).',
                              'not_consulted': 'No SurveyCTO knowledge source was consulted.'}[status]}

    def summary_markdown(self):
        rows = ['| Source | Operation | Query | Outcome | Version / date | Note |', '| --- | --- | --- | --- | --- | --- |']
        for e in self.entries():
            cell = lambda v: str(v or '').replace('|', '/').replace('\n', ' ')
            rows.append('| %s | %s | %s | %s | %s | %s |' % (cell(e['source']), cell(e['operation']), cell(e['query']),
                        cell(e['outcome']), cell(' '.join(x for x in (e.get('version') or '', e['date']) if x)),
                        cell(e['note'])))
        return '\n'.join(rows) + '\n'


def preserve_worker(run, prompt, materials, reply, *, worker=None):
    """Optional worker provenance is private, never copied into a return pack."""
    import hashlib,os
    from durable_state import write_json
    destination=Path(run)/'knowledge-private/expectation-worker'
    destination.mkdir(parents=True,exist_ok=False,mode=0o700)
    inventory=[]
    for material in materials:
        path=Path(material)
        inventory.append({'file':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
    for name,source in (('prompt.md',prompt),('reply.md',reply)):
        fd=os.open(destination/name,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'wb') as stream:stream.write(Path(source).read_bytes())
    record={'format':'sfc-private-expectation-worker/1','worker':worker,'materials':inventory,'private':True,
            'isolation':'only supplied materials; verify that the prompt and reply did not expose the form'}
    write_json(destination/'materials.json',record,exclusive=True)
    return {'status':'private_record_present','files':['prompt.md','materials.json','reply.md']}


if __name__=='__main__':
    import argparse,sys
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    p=argparse.ArgumentParser(description='Preserve knowledge consultations without retyping records')
    sub=p.add_subparsers(dest='operation',required=True)
    rec=sub.add_parser('record');rec.add_argument('--log',required=True)
    for name in ('source','outcome'):rec.add_argument('--'+name,required=True)
    for name in ('operation','query','version','note'):rec.add_argument('--'+name,dest='knowledge_'+name)
    rec.add_argument('--upload-permission',choices=('not_asked','granted','declined'),default='not_asked')
    summary=sub.add_parser('summary');summary.add_argument('--log',required=True)
    worker=sub.add_parser('worker')
    for name in ('run','prompt','reply'):worker.add_argument('--'+name,required=True)
    worker.add_argument('--material',action='append',default=[]);worker.add_argument('--worker')
    a=p.parse_args()
    if a.operation=='worker':result=preserve_worker(a.run,a.prompt,a.material,a.reply,worker=a.worker)
    elif a.operation=='summary':result=KnowledgeLog(a.log).consultation_status()
    else:result=KnowledgeLog(a.log,a.upload_permission).record(a.source,a.outcome,operation=a.knowledge_operation,
               query=a.knowledge_query,version=a.knowledge_version,note=a.knowledge_note)
    print(json.dumps(result,indent=2))
