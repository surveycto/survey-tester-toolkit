"""Render a local owner report with the installed, self-contained HTML design."""
import sys
sys.dont_write_bytecode = True

import argparse
import hashlib
import json
import re
from html import escape
from pathlib import Path
from string import Template
import tempfile



BASES = {'file_fact': "Read from the files", 'prediction': "Predicted from the form's rules", 'owner_question': 'Question for the owner'}
NOT_RUN = 'No case was run in SurveyCTO'


def check_not_run(text, findings, cases=()):
    """A report of prepared cases opens by saying so, and every structured finding names its basis."""
    # The sentence opens the Summary; a title and the tester's own note may come first.
    parts = re.split(r'^## +Summary[^\n]*\n', text, maxsplit=1, flags=re.M | re.I)
    body = re.sub(r'\A\s*(?:# [^\n]*\n)?(?:\s*>[^\n]*\n)*', '', parts[-1])
    if not re.match(r'[\s*_]*' + NOT_RUN, body, re.I):
        raise ValueError('report_must_open_with: "%s." as the first sentence of the Summary, because the browser stage did '
                         'not run in this run' % NOT_RUN)
    unlisted = [c for c in cases if not re.search(r'(?<!\w)' + re.escape(str(c)) + r'(?!\w)', text)]
    if unlisted:
        raise ValueError('cases_still_to_run_not_listed: ' + ', '.join(unlisted))
    missing = [str(f.get('id', '?')) for f in findings or [] if f.get('basis') not in BASES]
    if missing:
        raise ValueError('finding_basis_required: give basis file_fact, prediction or owner_question for ' + ', '.join(missing))
    for f in findings or []:
        if f.get('observation_ids'):
            raise ValueError('finding_cites_an_observation_but_no_case_was_run: ' + str(f.get('id', '?')))
    claims = sorted({m.group(0).lower() for m in re.finditer(r'\b(?:confirmed|observed|tested)\b', text, re.I)})
    if claims:
        print('No case was run. Read each use of these words; nothing in this report may be described as %s.'
              % ', '.join(claims), file=sys.stderr)


def finding_warnings(finding, rule, facts=None):
    """Warnings for the author to read; none stops the report (v0.4.15, R11; v0.4.17, I-063, I-088)."""
    fid = str(finding.get('id', '?'))
    refs = [r for r in (rule.get('source_reference'), finding.get('source_reference')) if isinstance(r, dict)]
    found = []
    if not any(r.get('field') or r.get('location') for r in refs):
        found.append('Finding %s names no field and no form row. Give the coded rule a source_reference with the field '
                     'and its row, for example {"file":"FORM.xlsx","location":"survey!42","field":"age"}, so the owner '
                     'can find it.' % fid)
    elif not any(r.get('location') for r in refs):
        # A field alone cannot be found in a long form; a cross-field finding may give the sheet and row instead.
        field = str(next(r['field'] for r in refs if r.get('field')))
        known = (facts or {}).get('fields', {}).get(field) if facts else None
        where = ('%s is not a field in %s: check the name, then give its row' % (field, facts.get('workbook_file', 'the workbook'))
                 if facts and not known else 'it is on survey row %d: add "location":"survey!%d"' % (known['row'], known['row'])
                 if known else 'give its row, for example "location":"survey!42", and pass --workbook to check it')
        found.append('Finding %s names the field %s but no form row; %s, so the owner can find it.' % (fid, field, where))
    if 'change the form' in str(finding.get('action', '')).casefold():
        src = (finding.get('expectation') or {}).get('source')
        kind = (finding.get('expectation') or {}).get('source_kind')
        cited = (kind == 'study_document' and isinstance(src, dict)
                 and bool(str(src.get('file') or '').strip()) and bool(str(src.get('location') or '').strip()))
        if kind == 'tester_statement':
            cited = isinstance(src, str) and bool(src.strip())
        if not cited:
            given = ' (source given: "%s")' % src if isinstance(src, str) and src.strip() else ''
            found.append('Finding %s says "Change the form" but its expectation cites no documented requirement%s. Cite '
                         'the requirement and set expectation.source_kind to study_document (source.file and source.location) '
                         'or tester_statement (the tester\'s own words); use inferred_from_form for an inference. Otherwise '
                         'give the status "Your decision" and word it as a question for the owner.' % (fid, given))
    return found


def findings_markdown(findings, observations=(), workbook=None, *, not_run=False):
    """Render model-written interpretations with their separate, attributable evidence."""
    if isinstance(observations, dict): observations = observations.get('observations', [])
    indexed = {o['id']: o for o in observations}
    facts = None
    if workbook:
        from routes import workbook_facts
        facts = workbook_facts(workbook)
    lines = ['## Findings', '', '| Finding | Expectation and source | Coded rule | What the files show | Basis |' if not_run else
             '| Finding | Expectation and source | Coded rule | Observed | Route / case / step |',
             '| --- | --- | --- | --- | --- |']
    details = []
    def cell(value): return str(value).replace('|', '\\|').replace('\n', '<br>')
    def source(value):
        if isinstance(value, dict): return ' — '.join(str(value.get(k, '')) for k in ('file', 'location') if value.get(k))
        return str(value or 'Source not supplied')
    for f in findings:
        for key in ('id', 'question', 'expectation', 'coded_rule', 'observed', 'action'):
            if key not in f: raise ValueError('finding_missing_' + key)
        expectation, rule = f['expectation'], f['coded_rule']
        if not isinstance(expectation, dict) or not expectation.get('source'):
            raise ValueError('finding_expectation_source_required')
        if isinstance(rule, str):
            rule = {'text':rule}
        if not isinstance(rule, dict) or (not rule.get('source_reference') and
                str(rule.get('text', '')).strip().rstrip('.').casefold() not in ('not coded', 'not applicable')):
            raise ValueError('finding_coded_rule_source_required')
        for ref in (rule.get('source_reference'), f.get('source_reference')):
            if not_run and isinstance(ref, dict) and not str(ref.get('file', '')).lower().endswith(('.xlsx', '.xlsm', '.xls')):
                continue  # a study document has no cells to check
            if isinstance(ref,dict) and ref.get('location'):
                from routes import check_source_reference
                if not facts or not check_source_reference(facts,ref)['valid']:
                    raise ValueError('finding_workbook_reference_requires_matching_workbook')
        for warning in finding_warnings(f, rule, facts):
            print(warning, file=sys.stderr)
        evidence = []
        for oid in f.get('observation_ids', []):
            if oid not in indexed: raise ValueError('finding_observation_missing')
            o = indexed[oid]
            source_ref = o.get('source_reference') or {}
            support = o.get('evidence') or source_ref.get('file')
            if not o.get('route') or not support: raise ValueError('finding_route_and_evidence_required')
            if any(f.get(key) and f[key] != o.get(key) for key in ('case_id','attempt_id')):
                raise ValueError('finding_observation_names_different_case_or_attempt')
            if f.get('claim_phase') and f['claim_phase'] != o.get('screen_stage'):
                raise ValueError('finding_claim_phase_not_observed')
            label = ', '.join(str(o[k]) for k in ('route', 'case_id', 'attempt_id') if o.get(k))
            step = o.get('step',source_ref.get('step'))
            if step is not None: label += ', step ' + str(step)
            evidence.append('%s ([evidence](%s))' % (label, support))
        if not evidence:
            ref = f.get('source_reference')
            if not isinstance(ref, dict) or not all(str(ref.get(key) or '').strip() for key in ('file', 'location')):
                raise ValueError('finding_needs_observation_or_workbook_source')
            evidence = ['Workbook inspection only; respondent effect unverified — ' + source(ref)]
        if not_run:
            evidence = [BASES[f['basis']] + '. Not tested in the web form: no case was run. Source: ' + '; '.join(evidence).split(' — ', 1)[-1]]
        ex = str(expectation.get('text', 'Unknown expectation')) + ' (' + source(expectation['source']) + ')'
        coded = str(rule.get('text', 'Unknown rule')) + (' (' + source(rule['source_reference']) + ')' if rule.get('source_reference') else '')
        phase_label = {'before_save':'before Save','after_save':'after Save','form_end':'at form end'}.get(f.get('claim_phase'))
        observed = f['observed'] + (' — observed ' + phase_label if phase_label else '')
        lines.append('| %s | %s | %s | %s | %s |' % tuple(map(cell, (f['id'] + ': ' + f['question'], ex, coded,
                                                                 observed, '; '.join(evidence)))))
        details += ['### %s — %s {#%s}' % (f['id'], f['question'], f['id'].lower()), '', '**Expectation:** ' + ex,
                    '', '**Coded as:** ' + coded, '', '**What we found:** ' + observed,
                    '', ('**Basis:** ' if not_run else '**Route and support:** ') + '; '.join(evidence),
                    '', '**What this means:** ' + f.get('meaning', 'The result is limited to the evidence above.'),
                    '', '**Your action:** ' + f['action'],
                    '', '**Still to check:** ' + f.get('still_to_check', 'No further claim is established by this check.'), '']
    return '\n'.join(lines + [''] + details)


def build(source, output, *, subtitle='', title=None, findings=None, observations=(), workbook=None, run=None):
    from markdown import Markdown
    from markdown.treeprocessors import Treeprocessor
    from xml.etree.ElementTree import Element, SubElement

    assets = Path(__file__).resolve().parent.parent/'assets'
    source_bytes = source.read_bytes()
    original_text = source_bytes.decode('utf-8').replace('\r\n', '\n').replace('\r', '\n')
    text = original_text
    if findings is None:
        auto = source.with_suffix('.findings.json')
        if auto.is_file(): findings = json.loads(auto.read_text(encoding='utf-8-sig'))
    if not observations and source.with_suffix('.observations.json').is_file():
        observations = json.loads(source.with_suffix('.observations.json').read_text(encoding='utf-8-sig'))
    if isinstance(observations, dict): observations = observations.get('observations', [])
    from run_record import BEGIN, IDENTITY, record_folder, not_run as finished_without_browser
    folder = record_folder(source, run)
    record = finished_without_browser(folder)
    if record is not None:
        check_not_run(text, findings, record.get('cases_still_to_run') or ())
    if (Path(folder) / IDENTITY).is_file() and BEGIN not in text:
        print('Run details are not in this report. Run run_record.py insert --run RUN --report REPORT.md, then render again.', file=sys.stderr)
    if findings is not None:
        section = re.search(r'^## Findings[^\n]*\n(.*?)(?=^## |\Z)', text, re.M | re.S)
        # Existing prose may include evidence and anchor links absent from the sidecar.
        marker = '<!-- owner-findings -->'
        if marker not in text and section and section.group(1).strip():
            ids = ', '.join(str(f.get('id', '?')) for f in findings)
            print('Authored Findings retained. Structured entries not incorporated: ' + ids, file=sys.stderr)
        else:
            blocks = []
            for finding in findings:
                try:
                    blocks.append(findings_markdown([finding], observations, workbook, not_run=record is not None))
                except ValueError as exc:
                    print(f"Finding {finding.get('id', '?')}: {exc}. Review the cited evidence.", file=sys.stderr)
                    ident = str(finding.get('id', '?'))
                    blocks.append('## Findings\n\n### ' + ident + ' — evidence incomplete\n\n' +
                                  str(finding.get('question', '')) + (' — ' + BASES.get(finding.get('basis'), '') + '; source not checked ('
                                  if record is not None else ' — observation unverified (') + str(exc) + ').')
            block = '\n\n'.join(part if i == 0 else part.removeprefix('## Findings\n')
                                   for i, part in enumerate(blocks))
            if marker in text:
                text = text.replace(marker, block)
            elif section:
                text = text[:section.start()] + block + '\n\n' + text[section.end():]
            else:
                text += '\n\n' + block
    from owner_language import closing_advice, closing_context, saved_claims, CLOSING_NOTICE
    context = closing_context(run or source.parent, workbook=workbook)
    advice = closing_advice(text, context=context)
    for item in advice:
        print(item['text'], file=sys.stderr)
    if not advice: print(CLOSING_NOTICE, file=sys.stderr)
    for item in saved_claims(text, context=context):
        print(item['text'], file=sys.stderr)
    rendered_markdown = text
    text = re.sub(r'<details(?![^>]*\bmarkdown=)([^>]*)>', r'<details markdown="1"\1>', text, flags=re.I)
    lines = text.splitlines(keepends=True)
    if lines and lines[0].startswith('# '):
        title = title or lines.pop(0)[2:].strip()
    if not title:
        raise ValueError('report_title_required')
    preferred = {'summary': 'Summary', 'findings': 'Findings', 'profiles': 'Profiles',
                 'coverage': 'Coverage / Evidence', 'history': 'History'}
    sections = {}

    class Layout(Treeprocessor):
        def run(self, root):
            children = list(root)
            root.clear()
            # An opening quotation carries the tester's handoff through to the HTML.
            if children and children[0].tag == 'blockquote':
                root.append(children.pop(0))
            summary = SubElement(root, 'section', id='summary', attrib={'class': 'decision'})
            sections['summary'] = section = summary
            explicit_summary = any(child.tag == 'h2' and child.get('id') == 'summary' for child in children)
            preamble = []
            for child in children:
                if child.tag == 'h2':
                    ident = child.attrib.pop('id', None)
                    if ident == 'summary':
                        section = summary
                    else:
                        section = SubElement(root, 'section', **({'id': ident} if ident else {}))
                        if ident:
                            sections[ident] = section
                    section.append(child)
                elif explicit_summary and section is summary and not len(summary):
                    preamble.append(child)
                elif child.tag == 'table':
                    wrap_table(section, child)
                else:
                    section.append(child)

            if preamble:
                coverage = sections.get('coverage')
                if coverage is None:
                    coverage = sections['coverage'] = SubElement(root, 'section', id='coverage')
                    SubElement(coverage, 'h2').text = 'Coverage / Evidence'
                SubElement(coverage, 'h3').text = 'Run context'
                for child in preamble:
                    if child.tag == 'table':
                        wrap_table(coverage, child)
                    else:
                        coverage.append(child)
            return root

    def wrap_table(section, table):
        name = section.get('id', 'report').replace('-', ' ').capitalize()
        wrapped = SubElement(section, 'div', attrib={'class': 'table-wrap', 'role': 'region',
                              'tabindex': '0', 'aria-label': name + ' table, scroll horizontally if needed'})
        for th in table.findall('./thead/tr/th'):
            th.set('scope', 'col')
        wrapped.append(table)

    md = Markdown(extensions=['tables','attr_list','toc','md_in_html'], output_format='html5')
    md.treeprocessors.register(Layout(md),'owner-layout',0)
    content = md.convert(''.join(lines))
    content = re.sub(r'<p>\s*(<summary>.*?</summary>)\s*</p>', r'\1', content, flags=re.S)
    navigation = ''.join(f'<a href="#{ident}">{label}</a>' for ident, label in preferred.items() if ident in sections)
    rendered_bytes = source_bytes if rendered_markdown == original_text else rendered_markdown.encode('utf-8')
    html = Template((assets/'report.html').read_text(encoding='utf-8')).substitute(
        source_sha256=hashlib.sha256(source_bytes).hexdigest(), rendered_sha256=hashlib.sha256(rendered_bytes).hexdigest(),
        title=escape(title),subtitle=escape(subtitle),style=(assets/'report.css').read_text(encoding='utf-8'),
        navigation=navigation,content=content)
    if output.resolve() == source.resolve():
        raise ValueError('report_output_must_differ_from_source')
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=output.parent,delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(html)
            stream.close()
            temp.replace(output)
        finally:
            temp.unlink(missing_ok=True)
    if findings is not None:
        companion = output.with_suffix('.md')
        sequence = 0
        while True:
            try:
                with companion.open('xb') as stream:
                    stream.write(rendered_bytes)
                break
            except FileExistsError:
                if companion.read_bytes() == rendered_bytes:
                    break
                sequence += 1
                companion = output.with_suffix('.rendered%s.md' % ('' if sequence == 1 else '-' + str(sequence)))
        if sequence:
            print('Rendered Markdown companion: ' + str(companion), file=sys.stderr)


if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--subtitle',default='')
    parser.add_argument('--findings', type=Path)
    parser.add_argument('--observations', type=Path)
    parser.add_argument('--workbook', type=Path)
    parser.add_argument('--run', type=Path)
    args = parser.parse_args()
    try:
        build(args.source.resolve(),args.output.resolve(),subtitle=args.subtitle,
              findings=json.loads(args.findings.read_text(encoding='utf-8-sig')) if args.findings else None,
              observations=json.loads(args.observations.read_text(encoding='utf-8-sig')) if args.observations else (), workbook=args.workbook, run=args.run)
    except (ValueError, OSError) as error:
        parser.exit(2, str(error) + '\n')
