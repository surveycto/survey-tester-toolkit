"""Read ISO 8601 stamps the same way on every supported Python.

``datetime.fromisoformat`` before Python 3.11 refuses ``Z``, offsets without a colon, fractions that are
not 3 or 6 digits and the basic layout, all of which can occur in the package's stamps or in an export.
"""
import datetime
import re

STAMP = re.compile(r'(\d{4})-?(\d\d)-?(\d\d)(?:.(\d\d)(?::?(\d\d)(?::?(\d\d)(?:[.,](\d+))?)?)?'
                   r'(Z|[+-]\d\d(?::?\d\d(?::?\d\d)?)?)?)?', re.ASCII)


def iso_datetime(value):
    """A datetime; ValueError when the text is not an ISO date or date-time."""
    match = STAMP.fullmatch(value)
    if not match or ('-' in value[:8]) and not re.match(r'\d{4}-\d\d-\d\d', value):
        raise ValueError('not an ISO date-time: %r' % value)
    year, month, day, hour, minute, second, fraction, offset = match.groups()
    text = '%s-%s-%s' % (year, month, day)
    if hour is None:
        return datetime.datetime.fromisoformat(text)
    text += 'T%s:%s:%s' % (hour, minute or '00', second or '00')
    if fraction:
        text += '.' + fraction[:6].ljust(6, '0')
    if offset == 'Z':
        text += '+00:00'
    elif offset:
        digits = re.sub(r'\D', '', offset).ljust(4, '0')
        text += offset[0] + ':'.join(digits[i:i + 2] for i in range(0, len(digits), 2))
    return datetime.datetime.fromisoformat(text)


def iso_date(value):
    """A calendar date; ValueError when the text is not exactly an ISO date."""
    if not re.fullmatch(r'\d{4}-\d\d-\d\d|\d{8}', value, re.ASCII):
        raise ValueError('not an ISO date: %r' % value)
    return iso_datetime(value).date()
