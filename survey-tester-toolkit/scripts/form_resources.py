"""Workbook dependency discovery. Original project code from the stable dependency reader; no server operations."""
import re

LOOKUP = re.compile(r"""\b(?:pulldata|search)\s*\(\s*(['"])([^'"]+)\1""", re.I)


def lookup_sources(expression):
    return (match[2] for match in LOOKUP.finditer(expression))


def dependencies_from_form(calculations, *, details=False):
    """Recognize lookup and enumerator dependencies with their supplied workbook sources."""
    records=[]
    for item in calculations:
        row=item if isinstance(item,dict) else {'expression':item or ''}
        for key,value in row.items():
            if not isinstance(value,str):continue
            for name in lookup_sources(value):
                records.append({'dataset':name,'kind':'DATA','field':row.get('name'), 'expression_column':key,
                                'source_reference':row.get('source_reference')})
        if row.get('type','').split(' ')[0]=='enumerator' or any(
                re.search(r'enumerator-(?:id|name)\s*\(',v) for v in row.values() if isinstance(v,str)):
            records.append({'dataset':None,'kind':'ENUMERATORS','field':row.get('name'),
                            'source_reference':row.get('source_reference'),
                            'note':'Resolve the existing enumerator dataset identity; do not invent a dataset name.'})
    if details:return records
    return sorted({r['dataset'] for r in records if r['dataset']})
