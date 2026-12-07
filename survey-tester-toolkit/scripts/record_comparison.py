"""Local record comparisons shared by both editions. Origin: this project, stable retrieval.py."""
import datetime
import hashlib
import json
from pathlib import Path
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import re

from iso_time import iso_date, iso_datetime
from synthetic_console_wide import wide_column  # the one rule for wide column names

STATEMENTS = {
    'export_permission_denied': ('The account signed in but may not read this form\'s submissions. The submission '
                                 'itself is recorded; saved values stay unverified until someone with export '
                                 'permission retrieves the test records.'),
    'export_scope_wider_than_authorized': ('Only a broader export would work here, and that was not authorized. '
                                           'Nothing was downloaded. Saved values stay unverified.'),
    'authentication_failed': 'Sign-in failed during read-back. Nothing was retried beyond the read-back budget.',
    'retrieval_failed': ('Read-back failed within its retry budget. The submission stays recorded; saved values are '
                         'pending. The interview is not repeated.'),
    'connection_failed': ('The server could not be reached for read-back. The submission stays recorded; saved values '
                          'are pending. The interview is not repeated.'),
}


def instance_of(record):
    for key in ('KEY', 'instanceID', 'submissionId', 'instance_id', 'key'):
        value = record.get(key)
        if value:
            return str(value)
    meta = record.get('meta') or {}
    return str(meta.get('instanceID')) if meta.get('instanceID') else None


def match(attempts, records, *, key_column=None):
    """Match retrieved records to attempts by instance ID only."""
    expected = {a['instance_id']: a for a in attempts if a.get('submission') == 'confirmed' and a.get('instance_id')}
    seen = {}
    for r in records:
        seen.setdefault(r.get(key_column) if key_column else instance_of(r), []).append(r)
    matched, missing, duplicates, unexpected = [], [], [], []
    for iid, a in expected.items():
        got = seen.get(iid, [])
        if not got:
            missing.append({'attempt_id': a['attempt_id'], 'instance_id': iid})
        elif len(got) > 1:
            duplicates.append({'attempt_id': a['attempt_id'], 'instance_id': iid, 'copies': len(got)})
        else:
            matched.append({'attempt_id': a['attempt_id'], 'case_id': a['case_id'], 'instance_id': iid,
                            'record': got[0]})
    for iid, got in seen.items():
        if iid not in expected:
            unexpected.append({'instance_id': iid, 'copies': len(got),
                               'note': 'not one of this run\'s submissions; excluded from findings'})
    return {'matched': matched, 'missing': missing, 'duplicates': duplicates, 'unexpected': unexpected,
            'counts': {'submissions_confirmed': len(expected), 'records_matched': len(matched),
                       'records_missing': len(missing), 'records_duplicated': len(duplicates),
                       'unexpected_records': len(unexpected)}}


def repeat_rows(record, parent_key=None, path=''):
    """Flatten repeat groups, keeping each instance's parent key and 1-based index."""
    key = parent_key or instance_of(record)
    rows = []
    for name, value in record.items():
        if isinstance(value, list) and value and all(isinstance(v, dict) for v in value):
            for n, child in enumerate(value, 1):
                child_key = '%s/%s[%d]' % (key, name, n)
                rows.append({'repeat': (path + '/' + name).lstrip('/'), 'index': n, 'parent_key': key,
                             'key': child_key, 'values': {k: v for k, v in child.items()
                                                          if not isinstance(v, list)}})
                rows += repeat_rows(child, child_key, path + '/' + name)
    return rows


WIDE_SELECTED, WIDE_UNSELECTED = [1, '1'], [0, '0']


def check_path(check):
    """The indexed repeat path of a check, outermost first; None when a nested path is not given."""
    if check.get('repeat_path'):
        return [{'group': part['group'], 'index': int(part['index'])} for part in check['repeat_path']]
    if not check.get('repeat'):
        return []
    if '/' in str(check['repeat']):
        return None
    return [{'group': check['repeat'], 'index': int(check.get('index', 1))}]


def wide_choices(check, record, path=()):
    """Per-choice columns for a select_multiple check in SurveyCTO's wide layout, read as 1 selected
    and 0 unselected; any other value leaves the answer unverified. A check that names its own
    choice_columns, or a record without these columns, is left as given."""
    codes = check.get('choice_codes')
    if check.get('choice_columns') is not None or not codes or path is None:
        return check
    columns = {str(code): {'column': wide_column(check['field'], path, code),
                           'selected_values': WIDE_SELECTED, 'unselected_values': WIDE_UNSELECTED}
               for code in codes}
    if not any(item['column'] in record for item in columns.values()):
        return check
    return dict(check, choice_columns=columns, mapping_source='surveycto_wide_layout')


def mapping_coverage(spec):
    if spec.get('choice_columns') is None:
        return {}
    universe = spec.get('choice_codes')
    complete = (isinstance(universe, (list, tuple)) and bool(universe)
                and set(map(str, universe)) == set(spec['choice_columns'])
                and not spec.get('unverified_codes'))
    return {'mapping': 'complete' if complete else 'partial'}


def multiple_choice(record, column, spec):
    """Interpret only the base answer and indicator encoding described for this source."""
    base = record.get(column)
    selected = None
    if column in record:
        if isinstance(base, str):
            selected = set(base.split(spec.get('separator', ' '))) - {''}
        elif isinstance(base, list) and all(isinstance(code, str) for code in base):
            selected = set(base)
        else:
            return 'unknown_mapping', None

    choices = spec.get('choice_columns')
    if choices is not None:
        columns = [indicator['column'] for indicator in choices.values()]
        if len(set(columns)) != len(columns) or column in columns:
            return 'unknown_mapping', None
        if not any(name in record for name in columns):
            if selected is None:
                return ('column_absent' if columns else 'unknown_mapping'), None
        else:
            indicated = set()
            for code, indicator in choices.items():
                name = indicator['column']
                yes, no = indicator['selected_values'], indicator['unselected_values']
                # Equality includes the type so JSON false/0 and true/1 stay distinct.
                if name not in record and indicator.get('missing_means_unselected') is True:
                    continue
                value = record.get(name)
                marked = any(type(value) is type(candidate) and value == candidate for candidate in yes)
                unmarked = any(type(value) is type(candidate) and value == candidate for candidate in no)
                if name not in record or marked == unmarked:
                    if selected is not None and (name not in record or not marked and not unmarked):
                        continue
                    return 'unknown_mapping', None
                if marked:
                    indicated.add(code)
                if selected is not None and (code in selected) != marked:
                    return 'representation_disagreement', None
            if selected is None:
                if mapping_coverage(spec)['mapping'] != 'complete':
                    return 'unknown_mapping', None
                selected = indicated
    if selected is None:
        return 'column_absent', None
    return ('stored_value' if selected else 'stored_empty'), sorted(selected)


def month_year_equal(saved, expected, source_format):
    """Compare an explicitly mapped month-year answer without adding day or time precision."""
    if saved in ('', None):
        return expected in ('', None)
    if not isinstance(expected, str) or not re.fullmatch(r'[0-9]{4}-(?:0[1-9]|1[0-2])', expected):
        return None
    if not isinstance(source_format, str) or '%Y' not in source_format or not (
            '%m' in source_format or '%b' in source_format or '%B' in source_format):
        return None
    try:
        stored = datetime.datetime.strptime(saved, source_format)
    except (TypeError, ValueError):
        return None
    return (stored.year, stored.month) == (int(expected[:4]), int(expected[5:]))


def export_timezone(name):
    """Resolve the downloader's IANA zone or a stated numeric UTC offset (+02:00, +0200, UTC+2, UTC+05:30)."""
    from zoneinfo import ZoneInfo
    if name in ('UTC', 'Z'):
        return datetime.timezone.utc
    offset = re.fullmatch(r'(?:UTC)?([+-])(\d{2}):?([0-5]\d)|UTC([+-])(\d{1,2})', name)
    if offset:
        sign, hours, mins = offset.groups()[:3] if offset[1] else (offset[4], offset[5], '0')
        minutes = int(hours) * 60 + int(mins)
        return datetime.timezone(datetime.timedelta(minutes=minutes if sign == '+' else -minutes))
    return ZoneInfo(name)


# What a comparison names as its source is what is known, not what the file's extension suggests (v0.4.20).
READBACK = 'filtered API read-back'  # kept so that a comparison saved under this label is still read
SUPPLIED = 'supplied records'  # a JSON file given locally
WIDE_CSV = 'wide CSV export'
RESULT_FORMAT = 'sfc-saved-value-comparison/1'
# The layouts the SurveyCTO server writes in a wide CSV and in the read-back: Nov 28, 2026, Nov 28, 2026 8:52:07 PM.
SERVER_LAYOUTS = {'date': ('%b %d, %Y',), 'datetime': ('%b %d, %Y %I:%M:%S %p',),
                  'time': ('%I:%M:%S %p', '%I:%M %p', '%H:%M:%S', '%H:%M')}
READBACK_CHOICES = ('These records list only the options that were selected, so they cannot confirm that an option '
                    'was not selected. Use the wide CSV export for multiple-choice answers when it is available.')
NO_ZONE = ('The saved time does not say its time zone, and this source does not either. State the zone the export '
           'wrote its times in: "export_timezone" on the check for retrieval.py compare, or "timezone" in the export '
           'input for browser_exchange.py (for example "UTC" or "Africa/Lusaka").')
ENTERED_NO_ZONE = ('The entered time does not say its time zone. Write it with its offset (for example '
                   '%s) or add "timezone" to the check: the zone the tester entered it in.')
NO_SINGLE_OFFSET = ('A time of day has no date, and this zone has daylight saving, so it has no single offset. Give '
                    'the offset as the zone instead (for example "+02:00"), or write the entered time with it (09:30+02:00).')
TIME_OF_DAY = re.compile(r'([01]?[0-9]|2[0-3]):([0-5][0-9])(?::([0-5][0-9])(?:\.[0-9]+)?)?\s*(Z|[+-][0-9]{2}:?[0-9]{2})?')
TWELVE_HOUR = re.compile(r'(1[0-2]|0?[1-9]):([0-5][0-9])(?::([0-5][0-9]))?\s*([AaPp])\.?\s*[Mm]\.?\s*(Z|[+-][0-9]{2}:?[0-9]{2})?')
ENTERED_UNREAD = ('The entered time could not be read as a time of day. Write it as 09:30, 09:30:00 or 9:30 AM, with '
                  'its offset if it has one (09:30+02:00).')
ZONE_UNREAD = ('The time zone "%s" could not be read. Give a zone name such as "Africa/Lusaka" or an offset such as '
               '"+02:00".')


def entered_time_of_day(text):
    """(hour, minute, second or None, offset or None) for an entered time of day, 24-hour or with AM or PM; None when
    it cannot be read."""
    written = TIME_OF_DAY.fullmatch(text.strip())
    if written:
        return int(written[1]), int(written[2]), None if written[3] is None else int(written[3]), written[4]
    written = TWELVE_HOUR.fullmatch(text.strip())
    if written:
        hour = int(written[1]) % 12 + (12 if written[4] in 'Pp' else 0)
        return hour, int(written[2]), None if written[3] is None else int(written[3]), written[5]
    return None


def zone_offset_or_reason(name):
    """(offset in seconds or None for a zone with daylight saving, reason when the zone cannot be read)."""
    try:
        return _zone_offset(name), None
    except (ValueError, TypeError, KeyError, OSError):  # ZoneInfoNotFoundError is a KeyError
        return None, ZONE_UNREAD % name


def with_form(check, fields):
    """Fill in from the form what a check leaves out: the repeat its field sits in (from its instance
    number, a list for nested repeats) and the field's type. A check that names its own repeat,
    column or kind is left as written."""
    info = fields.get(check.get('field')) if isinstance(check, dict) else None
    if not info:
        return check
    check = dict(check)
    groups = info.get('repeats') or []
    index = check.get('index')
    indexes = index if isinstance(index, list) else [] if index is None else [index]
    if (groups and not (check.get('repeat') or check.get('repeat_path') or check.get('column'))
            and len(indexes) == len(groups) and all(re.fullmatch('[1-9][0-9]*', str(i)) for i in indexes)):
        check.update(repeat='/'.join(groups), index=int(indexes[-1]))
        if len(groups) > 1:
            check['repeat_path'] = [{'group': g, 'index': int(i)} for g, i in zip(groups, indexes)]
    if not check.get('kind') and info.get('kind'):
        check['kind'] = info['kind']
        if info['kind'] == 'select_multiple':
            for basis in ('study_expectation', 'coded_prediction', 'expected'):
                if isinstance(check.get(basis), str):
                    check[basis] = check[basis].split()
    if check.get('kind') == 'select_multiple' and not check.get('choice_codes') and info.get('choice_codes'):
        check['choice_codes'] = list(info['choice_codes'])
    return check


def calendar_reading(saved, expected, kind, fmt=None, *, entered_zone=None, saved_zone=None):
    """Read a saved date, date-and-time or time (``kind`` from the form or the check) and compare it with
    the ISO value entered. Returns (True, False or None for unread, facts).

    Without ``fmt`` the server's own layouts are tried. A date is the calendar day as written: it is never
    moved into another zone. A date-and-time compares the moment: a saved value without an offset is read in
    ``saved_zone`` (the zone the source wrote it in), an entered one without an offset in ``entered_zone`` (the
    zone the tester entered it in). Neither stands in for the other: when one is needed and not known, unverified.
    A time of day follows the same rules, with each zone's offset (a zone with daylight saving has none without
    a date, so unverified); it is compared to the minute when the entered time gives no seconds."""
    from zoneinfo import ZoneInfoNotFoundError
    if saved in ('', None) or expected in ('', None):
        return saved in ('', None) and expected in ('', None), {}
    if not isinstance(saved, str) or not isinstance(expected, str):
        return None, {}
    layouts = [fmt] if fmt else list(SERVER_LAYOUTS[kind])
    parsed = None
    for layout in layouts:
        try:
            parsed = datetime.datetime.strptime(saved.strip(), layout)
            break
        except (TypeError, ValueError):
            continue
    saved_offset = None
    if parsed is None and not fmt and kind == 'time':
        written = TIME_OF_DAY.fullmatch(saved.strip())
        if written:
            parsed = datetime.datetime(1900, 1, 1, int(written[1]), int(written[2]), int(written[3] or 0))
            saved_offset = _offset_seconds(written[4])
    if parsed is None and not fmt and kind == 'datetime':
        try:
            parsed = iso_datetime(saved.replace('Z', '+00:00'))
        except (TypeError, ValueError):
            parsed = None
    if parsed is None:
        return None, {'reason': 'The saved value could not be read as a %s. Add its layout as "format".'
                      % {'date': 'date', 'datetime': 'date and time', 'time': 'time'}[kind]}
    try:
        if kind == 'date':
            return parsed.date() == iso_date(expected), {}
        if kind == 'time':
            entered = entered_time_of_day(expected)
            if not entered:
                return None, {'reason': ENTERED_UNREAD}
            entered_offset = _offset_seconds(entered[3])
            for zone, offset in (('saved', saved_offset), ('entered', entered_offset)):
                if offset is not None:
                    continue
                name = saved_zone if zone == 'saved' else entered_zone
                if not name:
                    return None, {'reason': NO_ZONE if zone == 'saved' else ENTERED_NO_ZONE % '09:30+02:00'}
                offset, why = zone_offset_or_reason(name)
                if why or offset is None:
                    return None, {'reason': why or NO_SINGLE_OFFSET}
                if zone == 'saved':
                    saved_offset = offset
                else:
                    entered_offset = offset
            day = 24 * 3600
            saved_utc = (parsed.hour * 3600 + parsed.minute * 60 + parsed.second - saved_offset) % day
            entered_utc = (entered[0] * 3600 + entered[1] * 60 + (entered[2] or 0) - entered_offset) % day
            if entered[2] is None and parsed.second:
                return None, {'written_differently': 'same_minute_when_read'} if (
                    (saved_utc - parsed.second) % day == entered_utc) else {}
            equal = saved_utc == entered_utc
            facts = {}
            if equal and saved_offset == 0 and entered_offset != 0:
                facts['note'] = 'The saved time is in UTC. It is the same moment as the one entered.'
            return equal, facts
        target = iso_datetime(expected.replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            if not saved_zone:
                return None, {'reason': NO_ZONE}
            parsed = _localize(parsed, saved_zone)
        if target.tzinfo is None:
            if not entered_zone:
                return None, {'reason': ENTERED_NO_ZONE % '2026-11-28T22:51:35+02:00'}
            target = _localize(target, entered_zone)
        equal = parsed.astimezone(datetime.timezone.utc) == target.astimezone(datetime.timezone.utc)
        facts = {}
        if equal and parsed.utcoffset() != target.utcoffset() and parsed.utcoffset() == datetime.timedelta(0):
            facts['note'] = 'The saved value is in UTC. It is the same moment as the one entered.'
        return equal, facts
    except (ValueError, TypeError, ZoneInfoNotFoundError):
        return None, {}


def _offset_seconds(written):
    """Seconds east of UTC for Z, +02:00 or +0200; None when no offset is written."""
    if not written:
        return None
    if written == 'Z':
        return 0
    digits = written[1:].replace(':', '')
    seconds = int(digits[:2]) * 3600 + int(digits[2:]) * 60
    return seconds if written[0] == '+' else -seconds


def _zone_offset(name):
    """The one offset of a zone for a time of day without a date: a fixed offset, or a named zone whose
    offset is the same all year. None for a zone with daylight saving."""
    zone = export_timezone(name)
    year = datetime.datetime.now(datetime.timezone.utc).year
    offsets = {datetime.datetime(year, month, 1, 12, tzinfo=zone).utcoffset() for month in range(1, 13)}
    return int(offsets.pop().total_seconds()) if len(offsets) == 1 else None


def _localize(value, zone):
    local = value.replace(tzinfo=export_timezone(zone))
    if local.utcoffset() != local.replace(fold=1).utcoffset():
        raise ValueError('Ambiguous local time')
    return local


def calendar_equal(saved, expected, kind, fmt, zone=None):
    from zoneinfo import ZoneInfoNotFoundError
    if saved in ('', None) or expected in ('', None):
        return saved in ('', None) and expected in ('', None)
    try:
        parsed = datetime.datetime.strptime(saved, fmt)
        if kind == 'date':
            return parsed.date() == iso_date(expected)
        target = iso_datetime(expected.replace('Z', '+00:00'))
        if parsed.tzinfo is None or target.tzinfo is None:
            if not zone:
                return None
            def localize(value):
                if value.tzinfo is not None:
                    return value
                local = value.replace(tzinfo=export_timezone(zone))
                if local.utcoffset() != local.replace(fold=1).utcoffset():
                    raise ValueError('Ambiguous local time')
                return local
            parsed, target = localize(parsed), localize(target)
        return parsed.astimezone(datetime.timezone.utc) == target.astimezone(datetime.timezone.utc)
    except (ValueError, TypeError, ZoneInfoNotFoundError):
        return None


# Layouts seen so far in exports and generated files. Examples only, never the set of valid layouts;
# the session supplies others it has read.
EXAMPLE_LAYOUTS = ('%b %d, %Y %I:%M:%S %p', '%d %b %Y, %I:%M:%S %p', '%b %d, %Y')


def _reading(value, layouts):
    for layout in layouts:
        try:
            if layout == 'iso':
                parsed = iso_datetime(value.replace('Z', '+00:00'))
                has_time = 'T' in value or ':' in value
            else:
                parsed = datetime.datetime.strptime(value, layout)
                has_time = any(code in layout for code in ('%H', '%I', '%M', '%S', '%X', '%c'))
        except (TypeError, ValueError):
            continue
        return parsed, has_time, layout
    return None


def written_relation(prepared, saved, layouts=()):
    """Facts about two unequal values that may be one answer written two ways. No verdict.

    Returns {} when the tool sees no such relation, so the difference stays a difference.
    """
    if not isinstance(prepared, str) or not isinstance(saved, str) or not prepared or not saved or prepared == saved:
        return {}
    numbers = []
    for value in (prepared, saved):
        try:
            number = float(value)
        except ValueError:
            break
        if number != number or number in (float('inf'), float('-inf')):
            break
        numbers.append(number)
    if len(numbers) == 2:
        # Two numbers: 4 against 4.5 is a difference; 4 against 4.0 is the same number written two ways.
        return {'written_differently': 'same_number_when_read'} if numbers[0] == numbers[1] else {}
    for longer, shorter, relation in ((saved, prepared, 'saved_begins_with_prepared'),
                                      (prepared, saved, 'prepared_begins_with_saved')):
        # The extra text must start at a separator, so 4 against 45 stays a difference.
        if longer.startswith(shorter) and not longer[len(shorter)].isalnum() and not longer[len(shorter)].isspace():
            return {'written_differently': relation}
    tried = [*layouts, 'iso', *EXAMPLE_LAYOUTS]
    first, second = _reading(prepared, tried), _reading(saved, tried)
    if first and second and first[1] == second[1]:
        a, b = first[0], second[0]
        if (a.tzinfo is None) == (b.tzinfo is None) and a == b:
            return {'written_differently': 'same_date_and_time_when_read' if first[1] else 'same_date_when_read',
                    'read_with': [first[2], second[2]]}
    return {}


def repeat_record(parent_key, path, child_tables):
    """Find a single ordered child at each level. A missing/duplicate index stays unverified."""
    record = None
    group_path = []
    for part in path:
        group = part['group']
        group_path.append(group)
        rows = child_tables.get('/'.join(group_path), child_tables.get(group, []))
        found = []
        for child in rows:
            if child.get('PARENT_KEY') != parent_key:
                continue
            key = child.get('KEY') or ''
            if not parent_key or not key.startswith(parent_key + '/'):
                continue
            match = re.search(r'(?:^|/)' + re.escape(group) + r'\[([1-9]\d*)\]$', key)
            if match and int(match[1]) == int(part['index']):
                found.append(child)
        if len(found) != 1:
            return None
        record = found[0]
        parent_key = record['KEY']
    return record


def compare(matched, expectations, *, source=READBACK, form=None):
    """Compare selected saved values with expectations, per matched record and field.

    ``expectations``: {case_id: [{'field', 'repeat'?, 'index'?, 'study_expectation'?, 'coded_prediction'?}]}.
    Each result says which expectation it is compared against. Only the listed fields are checked.
    ``form``: workbook.form_fields(...) output; it supplies a check's repeat and type when the check leaves them out.
    A records JSON file (``READBACK`` or ``SUPPLIED``) is read as holding times in UTC; a check's ``timezone`` is the zone the value was
    entered in and ``export_timezone`` the zone a CSV export wrote its times in.
    """
    results = []
    for m in matched:
        record = m['record']
        reps = repeat_rows(record)
        for exp in expectations.get(m['case_id'], []):
            if form:
                exp = with_form(exp, form)
            path = []
            if exp.get('repeat'):
                row = next((r for r in reps if r['repeat'] == exp['repeat'] and r['index'] == exp.get('index', 1)), None)
                if exp.get('repeat_path') and len(exp['repeat_path']) > 1:
                    wanted = '/'.join([str(instance_of(record))] + ['%s[%d]' % (part['group'], int(part['index']))
                                                                     for part in exp['repeat_path']])
                    row = next((r for r in reps if r['key'] == wanted), None)
                where = '%s[%d]/%s' % (exp['repeat'], exp.get('index', 1), exp['field'])
                if exp.get('repeat_path') and len(exp['repeat_path']) > 1:
                    # Name every enclosing instance, so members[1]/visits[2] and members[2]/visits[2] differ.
                    where = '/'.join('%s[%d]' % (part['group'], int(part['index'])) for part in exp['repeat_path'])
                    where += '/' + exp['field']
                if row is not None:
                    fields = row['values']
                    column = exp.get('column', exp['field'])
                else:
                    # SurveyCTO's wide layout keeps repeat answers in the parent record as field_1, field_1_2.
                    path = check_path(exp)
                    fields = record if path is not None else {}
                    column = exp.get('column') or (wide_column(exp['field'], path) if path is not None else exp['field'])
            else:
                fields = record
                where = exp['field']
                column = exp.get('column', exp['field'])
            saved = fields.get(column)
            state = ('column_absent' if column not in fields else
                     'stored_empty' if saved in ('', None) else 'stored_value')
            multiple = exp.get('kind') == 'select_multiple'
            if multiple:
                exp = wide_choices(exp, fields, path)
            if exp.get('encrypted') or m.get('encrypted'):
                state, saved = 'encrypted', None
            elif multiple:
                state, saved = multiple_choice(fields, column, exp)
            for basis in ('study_expectation', 'coded_prediction'):
                if basis not in exp:
                    continue
                wanted = exp[basis]
                relation = {}
                status = {
                    'column_absent': 'saved_unverified',
                    'unknown_mapping': 'saved_unverified',
                    'encrypted': 'saved_unverified',
                    'representation_disagreement': 'saved_unverified',
                }.get(state)
                if status is None:
                    if exp.get('kind') == 'month_year':
                        equal = month_year_equal(saved, wanted, exp.get('format'))
                    elif exp.get('kind') in ('date', 'datetime', 'time'):
                        equal, relation = calendar_reading(saved, wanted, exp['kind'], exp.get('format'),
                                                           entered_zone=exp.get('timezone'),
                                                           saved_zone='UTC' if source != WIDE_CSV else exp.get('export_timezone'))
                    else:
                        equal = set(saved) == set(wanted) if multiple else str(saved) == str(wanted)
                        if equal is False and not multiple and state == 'stored_value':
                            # Written differently: give both values and the plain relation; the session judges.
                            relation = written_relation(str(wanted), str(saved))
                            equal = None if relation else equal
                    status = 'saved_unverified' if equal is None else 'saved_matches' if equal else 'saved_differs'
                elif multiple and source != WIDE_CSV and state in ('unknown_mapping', 'column_absent') and column not in fields:
                    relation = {'reason': READBACK_CHOICES}
                results.append({'case_id': m['case_id'], 'attempt_id': m['attempt_id'],
                                'instance_id': m['instance_id'], 'field': where, 'basis': basis,
                                'expected': wanted, 'saved': saved, 'status': status, 'state': state, **relation,
                                **(mapping_coverage(exp) if multiple else {}),
                                **({'column': column} if column != exp['field'] else {}),
                                **({'mapping_source': exp['mapping_source']} if exp.get('mapping_source') else {}),
                                'source': source})
    return results


def sanitized_copy(records, keep_fields, destination):
    """A sharing copy holding only selected fields; everything else is replaced by a marker.

    It is written next to, never over, the private original, and labelled as sanitized.
    """
    out = []
    for r in records:
        out.append({k: (v if k in keep_fields else '[removed for sharing]') for k, v in r.items()
                    if not isinstance(v, list)})
    destination = Path(destination)
    destination.write_text(json.dumps({'label': 'SANITIZED SHARING COPY: selected fields only',
                                       'kept_fields': sorted(keep_fields), 'records': out},
                                      indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    return destination


def after_failure(attempt):
    """What a retrieval failure means for the attempt: the submission stands; no new interview."""
    return {'attempt_id': attempt['attempt_id'], 'submission': attempt.get('submission'),
            'instance_id': attempt.get('instance_id'), 'saved_values': 'pending',
            'resubmission': 'not_permitted',
            'next': 'retry read-back only within the approved read-back budget, or report saved values as unverified'}


def expectations_from_cases(case_inputs, field_map, *, basis):
    """Project prepared inputs without retyping; the model supplies the expectation basis."""
    import csv
    if isinstance(basis, str) and basis not in ('study_expectation', 'coded_prediction'):
        if basis.lstrip().startswith('{'):
            basis = json.loads(basis)
        elif Path(basis).is_file():
            basis = json.loads(Path(basis).read_text(encoding='utf-8-sig'))
        else:
            raise ValueError('explicit_expectation_basis_required: supply a basis or a JSON case-to-basis mapping')
        if not isinstance(basis, dict):
            raise ValueError('The basis JSON must map case IDs to expectation bases')
    fields = field_map.get('fields', field_map)
    if isinstance(fields, list): fields = {f.get('name', f.get('field')): f for f in fields}
    result = {}
    with Path(case_inputs).open(newline='', encoding='utf-8-sig') as stream:
        reader = csv.DictReader(stream)
        for line, row in enumerate(reader, 2):
            field = row['field_path']; leaf = re.sub(r'\[\d+\]', '', field).rsplit('/', 1)[-1]
            info = fields.get(field, fields.get(leaf, {}))
            if info.get('type') == 'calculate': continue
            selected_basis = basis.get(row['case_id']) if isinstance(basis, dict) else basis
            if selected_basis not in ('study_expectation', 'coded_prediction'):
                raise ValueError('explicit_expectation_basis_required')
            value = row['value']
            item = {'field': leaf, selected_basis: value,
                    'input_reference': {'file': str(case_inputs), 'line': line},
                    'source_reference': info.get('source_reference', info.get('source'))}
            if field_map.get('encrypted') or (field_map.get('settings') or {}).get('public_key'):
                item['encrypted'] = True
            if info.get('type', '').startswith('select_multiple'):
                item.update(kind='select_multiple', choice_codes=info.get('choices', []), **{selected_basis: value.split()})
            parts = re.findall(r'([^/\[\]]+)\[(\d+)\]', field)
            if parts:
                item.update(repeat='/'.join(p[0] for p in parts), index=int(parts[-1][1]),
                            repeat_path=[{'group': name, 'index': int(index)} for name,index in parts])
            elif row.get('instance'):
                item.update(index=int(row['instance']), repeat=info.get('repeat'))
            result.setdefault(row['case_id'], []).append(item)
    return result


def choice_columns_from_sample(records, field, codes):
    """Only propose encodings established in preserved records, never from names alone."""
    codes = list(codes)
    columns, gaps = {}, []
    for code in codes:
        name = wide_column(field, (), code)
        present = [record[name] for record in records if name in record]
        values = {str(v) for v in present}
        absent = len(present) != len(records)
        # An absent column is ambiguous unless a combined representation independently says unselected.
        absent_proven = absent and all(field in record and str(code) not in str(record[field]).split()
                                       for record in records if name not in record)
        base_proven = bool(present and records and all(isinstance(r.get(field), str) for r in records)
                           and not values - {'0','1'}
                           and all((str(r.get(name,'0')) == '1') == (str(code) in r[field].split()) for r in records))
        inconsistent = any(isinstance(r.get(field), str) and name in r and
                           (str(r[name]) == '1') != (str(code) in r[field].split()) for r in records)
        if inconsistent or (not base_proven and ('1' not in values or not ('0' in values or '' in values or absent_proven) or values - {'1','0',''})):
            gaps.append(str(code)); continue
        columns[str(code)] = {'column': name, 'selected_values': list({(type(v).__name__, str(v)):v for v in present if str(v)=='1'}.values()),
                              'unselected_values': list({(type(v).__name__, str(v)):v for v in present if str(v) in ('0','')}.values()),
                              'missing_means_unselected': absent_proven}
    return {'status': 'unknown_mapping' if gaps else 'proposal_requires_confirmation',
            'choice_codes': [str(code) for code in codes], 'choice_columns': columns, 'unverified_codes': gaps,
            'basis': 'observed indicator values and independently represented absences in preserved records'}

def written_by_retrieval(path):
    """Whether the retrieval step of an edition that has one wrote this records file, says so beside it
    (retrieval.json) and the file is unchanged since."""
    import paths
    if not paths.EDITION_INFO.get('direct_server', True):
        return False
    try:
        receipt = json.loads(path.with_name('retrieval.json').read_text(encoding='utf-8-sig'))
        return (receipt.get('format') == 'sfc-retrieved-records/1' and receipt.get('source') == 'surveycto_filtered_api'
                and receipt.get('sha256') == hashlib.sha256(path.read_bytes()).hexdigest())
    except (OSError, ValueError, AttributeError):
        return False


def compare_records(records, attempts, expectations, *, form=None):
    """The compare command: a records JSON file or a wide CSV export,
    matched by record key. ``form`` is the form workbook. The result names its source for the counts."""
    import csv
    from attempts import AttemptLedger
    path = Path(records)
    if path.suffix.lower() == '.csv':
        with path.open(encoding='utf-8-sig', newline='') as stream:
            rows, source = list(csv.DictReader(stream)), WIDE_CSV
    else:
        rows, source = json.loads(path.read_text(encoding='utf-8-sig')), READBACK if written_by_retrieval(path) else SUPPLIED
    fields = None
    if form:
        from workbook import form_fields
        fields = form_fields(form)
    matched = match(list(AttemptLedger(attempts, {}).attempts().values()), rows)
    checks = json.loads(Path(expectations).read_text(encoding='utf-8-sig'))
    return {'format': RESULT_FORMAT, 'source': source,
            'matching': {k: v for k, v in matched.items() if k != 'matched'},
            'saved_value_comparison': compare(matched['matched'], checks, source=source, form=fields),
            'records_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
            **({'form_sha256': hashlib.sha256(Path(form).read_bytes()).hexdigest()} if form else {})}


def compare_arguments(parser):
    for n in ('records', 'attempts', 'expectations', 'out'):
        parser.add_argument('--' + n, required=True)
    parser.add_argument('--form', help='the form workbook: it gives each field its repeat and its type')


def main(argv=None):
    import argparse
    from durable_state import write_json
    parser=argparse.ArgumentParser(description='Compare supplied records locally; no server connection.')
    sub=parser.add_subparsers(dest='operation',required=True)
    e=sub.add_parser('expectations')
    for n in ('case-inputs','field-map','basis','out'):e.add_argument('--'+n,required=True)
    compare_arguments(sub.add_parser('compare'))
    a=parser.parse_args(argv);load=lambda p:json.loads(Path(p).read_text(encoding='utf-8-sig'))
    if a.operation=='expectations':result=expectations_from_cases(a.case_inputs,load(a.field_map),basis=a.basis)
    else:
        result=compare_records(a.records,a.attempts,a.expectations,form=a.form)
    write_json(a.out,result,exclusive=True);print(json.dumps(result,indent=2));return 0

if __name__=='__main__':raise SystemExit(main())
