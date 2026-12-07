"""Deployment acceptance by identity and version (v0.4.4).

The normal deployment gate confirms four things and nothing more:

1. the intended server (and group),
2. the intended form ID,
3. the version of the exact prepared deployment copy (resolved without recalculating, assigning
   or freezing a version formula), and
4. the form ID and version read back from the deployed form.

Wrong server, group or form ID, an unreadable or inconsistent deployed version, an uncertain
upload and a version change during execution are **stops**. A known, stable difference between
the prepared version and the deployed version, discovered before testing, is a **recorded
warning**: testing continues within the already authorized scope and every later attempt and
result is bound to the *observed deployed* version. The report says
"Prepared version X; tested deployed version Y."

This gate does not compare the workbook with the compiled XML and does not require remote byte
equality. ``verify_definition.py`` remains an optional diagnostic only; nothing here imports it.
Local hashes are kept for provenance, input preservation and package integrity.

All functions in this module evaluate local files and supplied evidence records.
Internal direct read-back is implemented separately.
"""
import argparse
import datetime
import hashlib
import json
import os
from io import BytesIO
from pathlib import Path

FORMAT = 'sfc-deployment-identity/1'
VERIFIED = 'deployed form identity and version verified'
VERSION_LIMIT = 9999999999
VERSION_LIMIT_REASON = 'The version string must be a number less than or equal to 9999999999.'
REFUSAL_CODES = {'upload_refused', 'upload_validation_unexplained'}

LIMITATION = ('This confirms the deployed form identity and version. It is not an independent verification of '
              'every compiled rule, attachment or file byte.')

STOPS = {
    'wrong_server': 'The deployed form was read from a different server than the one authorized.',
    'wrong_group': 'The deployed form is in a different group than the one authorized.',
    'wrong_form_id': 'The deployed form ID differs from the intended form ID.',
    'form_not_found': 'The intended form ID was not found on the authorized server.',
    'not_deployed': 'The form exists but is not in a deployed state.',
    'deployed_version_unverifiable': 'The deployed version could not be read, or the server reported two '
                                     'different versions for the same form.',
    'readback_unavailable': 'No read-back of the deployed form is available, so identity cannot be verified.',
    'upload_refused': 'SurveyCTO refused the upload. Use the recorded reason to diagnose it.',
    'upload_validation_unexplained': 'SurveyCTO refused the upload without an identified cause.',
    'upload_outcome_uncertain': 'The upload outcome is uncertain. Do not retry automatically; reconcile with '
                                'authorized reads only and ask the user before any further write.',
    'upload_not_attempted': 'The record shows the upload stopped before it was sent; nothing was deployed.',
    'intended_version_unresolved': 'The version of the prepared copy could not be established.',
    'version_changed_during_execution': 'The deployed version changed after testing started; attempts are bound '
                                        'to the version observed before testing.',
    'identity_changed_during_execution': 'The deployed server, group or form ID changed after testing started.',
}


class IdentityStop(ValueError):
    """A planned stop with a fixed reason code (keys of STOPS)."""

    def __init__(self, code, detail=None):
        super().__init__(code)
        self.code = code
        self.detail = detail


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def normalise_version(value):
    """Text form of a version value as SurveyCTO shows it. ``None`` and blanks stay ``None``."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, float):
        if value != value or not value.is_integer():  # NaN or fractional: keep the literal text
            return str(value)
        value = int(value)
    text = str(value).strip()
    return text or None


# ----------------------------------------------------------------------------- intended version

def resolve_version(workbook):
    """Version of the exact prepared workbook, without recalculating or rewriting anything.

    * literal value -> that value;
    * formula with a cached result saved by the spreadsheet application -> the cached result
      (SurveyCTO uses the saved result; the formula itself is left in place, never frozen);
    * formula without a cached result, blank or missing column -> ``IdentityStop`` before upload.
    """
    from openpyxl import load_workbook
    data = workbook if isinstance(workbook, bytes) else Path(workbook).read_bytes()
    formulas = load_workbook(BytesIO(data), read_only=True)
    try:
        if 'settings' not in formulas.sheetnames:
            raise IdentityStop('intended_version_unresolved', 'the workbook has no settings sheet')
        sheet = formulas['settings']
        headers = [c.value for c in next(sheet.iter_rows(min_row=1, max_row=1))]
        if headers.count('version') > 1:
            raise IdentityStop('intended_version_unresolved', 'the settings sheet needs exactly one version column')
        from openpyxl.utils import get_column_letter
        coordinate = get_column_letter(headers.index('version') + 1) + '2' if 'version' in headers else None
        raw = sheet[coordinate].value if coordinate else None
        is_formula = isinstance(raw, str) and raw.startswith('=')
        form_id = None
        if headers.count('form_id') == 1:
            form_id = normalise_version(sheet.cell(2, headers.index('form_id') + 1).value)
    finally:
        formulas.close()
    if not is_formula:
        version = normalise_version(raw)
        return {'version': version, 'source': 'none' if version is None else 'literal', 'cell': coordinate, 'formula': None,
                'workbook_sha256': hashlib.sha256(data).hexdigest(), 'form_id': form_id}
    cached = load_workbook(BytesIO(data), read_only=True, data_only=True)
    try:
        value = normalise_version(cached['settings'][coordinate].value)
    finally:
        cached.close()
    if value is None:
        raise IdentityStop('intended_version_unresolved',
                           'the version cell holds a formula with no saved result; open and save the workbook in a '
                           'spreadsheet application, or ask the user for the intended version. The formula is not '
                           'recalculated or replaced by this tool.')
    return {'version': value, 'source': 'cached_formula_result', 'cell': coordinate, 'formula': raw,
            'workbook_sha256': hashlib.sha256(data).hexdigest(), 'form_id': form_id,
            'note': 'The saved result of the version formula was read; the formula stays in the copy unchanged.'}


def prepared_version_check(workbook):
    """Inspect the saved version using the existing identity reader; do not recalculate it."""
    try:
        resolved = resolve_version(workbook)
    except IdentityStop as stop:
        return {'status': 'unknown', 'reason': stop.detail}
    version = resolved['version']
    if version is None:
        return {'status': 'no_version', 'version': None, 'version_source': 'none', 'cell': resolved['cell']}
    if not version.isascii() or not version.isdecimal():
        return {'status': 'unknown', 'reason': 'The saved version is not an unsigned decimal.',
                'version_source': resolved['source'], 'cell': resolved['cell']}
    exceeds_limit = len(version.lstrip('0')) > len(str(VERSION_LIMIT))
    return {'status': 'above_observed_limit' if exceeds_limit else 'within_observed_limit',
            'version': version, 'version_source': resolved['source'], 'cell': resolved['cell'],
            'check': 'saved version against the console-reported numeric limit'}


def upload_diagnostic(outcome, *, reason=None, evidence=None, http_status=None, application_code=None):
    """Project an observed upload failure into an evidence state without performing any write."""
    if outcome == 'refused':
        code = 'upload_refused' if reason else 'upload_validation_unexplained'
        next_step = ('record the refusal and address the evidenced cause within scope' if reason else
                     'inspect the exact input and available diagnostics; label proposed causes as hypotheses')
    elif outcome == 'interrupted':
        code = 'upload_outcome_uncertain'
        reason = None
        next_step = 'reconcile the target and version with authorized read-back before another write'
    else:
        raise ValueError('unknown_upload_observation')
    result = {'error': code, 'next': next_step, 'retry': 'no_automatic_retry',
              'independent_work': 'continue within scope'}
    result.update(http_status=http_status, application_code=application_code,
                  outcome='uncertain' if outcome == 'interrupted' else 'refused')
    if reason:
        result['reason'] = reason
    if evidence:
        result['evidence'] = evidence
    return result


def expected_identity(*, server, group_id, form_id, copy_path, copy_manifest=None):
    """The intended identity, from the authorized target and the exact prepared copy."""
    resolved = resolve_version(copy_path)
    if not resolved.get('form_id') or resolved['form_id'] != form_id:
        raise IdentityStop('wrong_form_id', 'the prepared copy declares %r, not the intended %r'
                           % (resolved['form_id'], form_id))
    record = {'server': server, 'group_id': group_id, 'form_id': form_id, 'version': resolved['version'],
              'version_source': resolved['source'], 'version_cell': resolved['cell'],
              'version_formula': resolved['formula'], 'copy_sha256': resolved['workbook_sha256'],
              'prepared_version_check': prepared_version_check(copy_path)}
    if copy_manifest:
        manifest = json.loads(Path(copy_manifest).read_text(encoding='utf-8-sig')) if not isinstance(copy_manifest, dict) \
            else copy_manifest
        if manifest.get('copy_sha256') and manifest['copy_sha256'] != record['copy_sha256']:
            raise IdentityStop('intended_version_unresolved',
                               'the prepared copy no longer matches its recorded hash; prepare it again')
        record['source_sha256'] = manifest.get('source_sha256')
        if manifest.get('cached_version') is not None and normalise_version(manifest['cached_version']) != record['version']:
            raise IdentityStop('intended_version_unresolved', 'the copy record and the copy disagree on the version')
    return record


# ----------------------------------------------------------------------------- read-back



def _observed_version(readback):
    versions = {normalise_version(readback.get(k)) for k in ('console_version', 'files_version', 'version')
                if k in readback}
    versions.discard(None)
    if len(versions) != 1:
        return None
    return versions.pop()


def _reported_blank(readback):
    values = [readback[k] for k in ('console_version','files_version','version') if k in readback]
    return bool(values) and all(v is None or isinstance(v, str) and not v.strip() for v in values)


# ----------------------------------------------------------------------------- the gate

def verify(expected, readback, upload=None, *, mode='new'):
    """Evaluate the deployment gate. Returns a receipt; never raises for a planned stop.

    ``expected``: from ``expected_identity`` (server, group_id, form_id, version).
    ``readback``: from ``read_back`` (or an equivalent preserved record).
    ``upload``: the guarded upload outcome for a new deployment: ``{'write_attempted': True, ...}``
    on an acknowledged single POST, or ``{'error': 'upload_outcome_uncertain' | 'upload_stopped_before_post' | ...}``.
    ``mode``: ``new`` (uploaded in this run) or ``existing`` (explicit existing target, no upload).
    """
    checks, warnings = [], []
    receipt = {'format': FORMAT, 'time': _now(), 'mode': mode, 'expected': expected, 'observed': readback,
               'checks': checks, 'warnings': warnings, 'limitations': [LIMITATION],
               'semantic_definition_check': 'not part of this gate (optional diagnostic only)'}

    def stop(code, detail=None):
        receipt.update(status='stopped', stop_reason=code, stop_explanation=STOPS[code], detail=detail,
                       bound=None, statement=None, report_line=None)
        return receipt

    if mode == 'new':
        if not upload:
            return stop('upload_outcome_uncertain', 'no upload outcome was recorded')
        if upload.get('error') in REFUSAL_CODES:
            return stop(upload['error'], upload.get('reason'))
        if upload.get('error') in ('upload_stopped_before_post',):
            return stop('upload_not_attempted')
        if upload.get('error') or upload.get('write_attempted') is not True:
            return stop('upload_outcome_uncertain', upload.get('error'))
        checks.append({'check': 'upload', 'status': 'acknowledged',
                       'note': 'an acknowledgement alone does not establish the deployment; read-back follows'})
    if not readback:
        return stop('readback_unavailable')
    if readback.get('server') != expected['server']:
        checks.append({'check': 'server', 'status': 'differs'})
        return stop('wrong_server')
    checks.append({'check': 'server', 'status': 'matched', 'value': expected['server']})
    if readback.get('form_found') is False:
        return stop('form_not_found')
    if readback.get('form_id') != expected['form_id']:
        checks.append({'check': 'form_id', 'status': 'differs', 'expected': expected['form_id'],
                       'observed': readback.get('form_id')})
        return stop('wrong_form_id')
    checks.append({'check': 'form_id', 'status': 'matched', 'value': expected['form_id']})
    if expected.get('group_id') is not None:
        if readback.get('group_id') != expected['group_id']:
            checks.append({'check': 'group', 'status': 'differs'})
            return stop('wrong_group')
        checks.append({'check': 'group', 'status': 'matched', 'value': expected['group_id']})
    if readback.get('deployed') is not True:
        return stop('not_deployed')
    observed = _observed_version(readback)
    if observed is None and not (expected.get('version') is None and _reported_blank(readback)):
        checks.append({'check': 'deployed_version', 'status': 'unverifiable'})
        return stop('deployed_version_unverifiable')
    prepared = normalise_version(expected.get('version'))
    bound = {k: expected[k] for k in ('server', 'group_id', 'form_id')}
    bound['version'] = observed
    if 'compiled_sha256' in readback:
        bound['compiled_sha256'] = readback['compiled_sha256']  # provenance only; never compared with the workbook
    if isinstance(readback.get('attachments'), list):
        # Recorded observed names (the guarded browser window re-reads and compares them). Not a gate here.
        bound['attachments'] = readback['attachments']
    if observed is None:
        checks.append({'check':'version','status':'observed_blank'})
        receipt.update(status='verified_with_version_warning', bound=bound,
                       statement='The deployed form identity was verified. The reported version is blank.',
                       report_line='The deployed form reported a blank version. Updating it later may require a numeric version.')
    elif observed == prepared:
        checks.append({'check': 'version', 'status': 'matched', 'value': observed})
        receipt.update(status='verified', bound=bound, statement=VERIFIED.capitalize() + '.',
                       report_line='Deployed form identity and version verified: `%s` version %s.'
                                   % (expected['form_id'], observed))
    else:
        checks.append({'check': 'version', 'status': 'differs_recorded_warning', 'prepared': prepared,
                       'deployed': observed})
        warnings.append({'warning': 'version_mismatch', 'prepared_version': prepared, 'deployed_version': observed,
                         'handling': 'continued within the authorized scope; attempts and results are bound to the '
                                     'observed deployed version',
                         'text': 'Prepared version %s; tested deployed version %s.' % (prepared, observed)})
        receipt.update(status='verified_with_version_warning', bound=bound,
                       statement='Deployed form identity verified; the deployed version differs from the prepared '
                                 'copy and is recorded as a warning.',
                       report_line=('Prepared version %s; tested deployed version %s. The results describe the '
                                    'deployed version %s. Findings about the supplied workbook or questionnaire '
                                    'keep that distinction.' % (prepared, observed, observed)))
    return receipt


def proceed(receipt):
    """True when dependent work may run within the already authorized scope."""
    return receipt.get('status') in ('verified', 'verified_with_version_warning')


def check_stable(receipt, readback):
    """Before (and after) each attempt batch: the deployment must still be the bound one.

    Raises ``IdentityStop`` for a changed identity or version, or an unreadable version.
    """
    if not proceed(receipt):
        raise IdentityStop(receipt.get('stop_reason') or 'readback_unavailable')
    bound = receipt['bound']
    if not readback or readback.get('form_found') is False:
        raise IdentityStop('readback_unavailable')
    for key in ('server', 'form_id', 'group_id'):
        if bound.get(key) is not None and readback.get(key) != bound[key]:
            raise IdentityStop('identity_changed_during_execution', key)
    observed = _observed_version(readback)
    if observed is None and not _reported_blank(readback):
        raise IdentityStop('deployed_version_unverifiable')
    return {'stable': observed == bound['version'], 'version': observed, 'previous_version': bound['version'],
            'time': _now(), 'next': 'Bind subsequent attempts to the observed version.'}



def report_summary(receipt):
    """Owner-facing sentences for the report's deployment line (Markdown)."""
    if receipt.get('status') == 'stopped':
        return 'Deployment not accepted: %s' % receipt['stop_explanation']
    return receipt['report_line'] + ' ' + LIMITATION


def write(path, receipt):
    path = Path(path)
    temp = path.with_name(path.name + '.tmp')
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as stream:
        stream.write(json.dumps(receipt, indent=2, sort_keys=True) + '\n')
        stream.flush()
        os.fsync(stream.fileno())
    temp.replace(path)
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(description='Deployment identity and version gate. No server contact.')
    sub = parser.add_subparsers(dest='command', required=True)
    e = sub.add_parser('expected', help='intended identity from the authorized target and the prepared copy')
    e.add_argument('--server', required=True)
    e.add_argument('--group-id', type=int)
    e.add_argument('--form-id', required=True)
    e.add_argument('--copy', required=True)
    e.add_argument('--copy-manifest')
    v = sub.add_parser('verify', help='evaluate a preserved read-back against the intended identity')
    v.add_argument('--expected', required=True)
    v.add_argument('--readback', required=True)
    v.add_argument('--upload')
    v.add_argument('--mode', choices=('new', 'existing'), default='new')
    v.add_argument('--out')
    s = sub.add_parser('check', help='confirm a later read-back still matches the bound deployment')
    s.add_argument('--receipt', required=True)
    s.add_argument('--readback', required=True)
    p = sub.add_parser('check-prepared-version', help='inspect the exact workbook’s saved version')
    p.add_argument('workbook')
    d = sub.add_parser('diagnose-upload', help='classify preserved browser upload evidence')
    d.add_argument('observation', help='JSON with outcome, redacted reason if known, and evidence reference')
    args = parser.parse_args(argv)
    load = lambda p: json.loads(Path(p).read_text(encoding='utf-8-sig'))
    try:
        if args.command == 'expected':
            out = expected_identity(server=args.server, group_id=args.group_id, form_id=args.form_id,
                                    copy_path=args.copy, copy_manifest=args.copy_manifest)
        elif args.command == 'verify':
            out = verify(load(args.expected), load(args.readback), load(args.upload) if args.upload else None,
                         mode=args.mode)
            if args.out:
                write(args.out, out)
        elif args.command == 'check-prepared-version':
            out = prepared_version_check(args.workbook)
        elif args.command == 'diagnose-upload':
            observation = load(args.observation)
            out = upload_diagnostic(observation['outcome'], reason=observation.get('redacted_reason'),
                                    evidence=observation['evidence'])
        else:
            out = check_stable(load(args.receipt), load(args.readback))
    except IdentityStop as stop:
        print(json.dumps({'status': 'stopped', 'stop_reason': stop.code, 'explanation': STOPS[stop.code],
                          'detail': stop.detail}, indent=2))
        return 1
    print(json.dumps(out, indent=2))
    return 0 if args.command != 'verify' or proceed(out) else 1


if __name__ == '__main__':
    raise SystemExit(main())
