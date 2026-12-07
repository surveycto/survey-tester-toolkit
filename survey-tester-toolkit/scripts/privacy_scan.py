"""Find credentials without revealing them.

  <runtime python> privacy_scan.py PATH... [--json OUT]

Output names the file, the category, the line numbers and a count. It never prints the
matched text.

v0.4.14: the scan does not judge whether data is real or private. It looks only for
credential-like values (passwords, tokens, cookies, private keys, a user name or password
in a link). Whoever shares a file is responsible for what else it holds. Originals are never
modified: ``sanitize`` writes a separate copy, and a file with nothing to remove is copied byte for byte.
"""
import argparse
from bisect import bisect_right
import csv
import io
import hashlib
import html
import traceback
import unicodedata
import zipfile
import zlib
import json
import re
from functools import lru_cache
from urllib.parse import parse_qsl, unquote, urlsplit
import sys
from pathlib import Path

# A home folder on macOS, Linux or Windows (also with JSON-escaped backslashes); it names the person who uses it.
HOME_FOLDER = re.compile(r'/(?P<root>Users|home)/[A-Za-z0-9._-]+/'
                         r'|(?P<drive>\b[A-Za-z]:)(?P<sep>\\\\|\\|/)(?P<users>[Uu]sers)(?P=sep)[^\\/\s"\x27<>:*?|]+(?P=sep)')
PATTERNS = {
    'private_key': re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----', re.I),
    'home_directory_path': HOME_FOLDER,
}
# The unquoted branch respects surrounding JSON, CSV and HTML delimiters.
SECRET = '[secret-removed]'
PASSWORD_NAMES = r'(?:[\w-]+[_-])?(?:password|passwd|pwd)'
TOKEN_NAMES = (r'authorization|cookie|set-cookie|csrf|csrftoken|jsessionid|bearer|session[_-]?id|sid|'
               r'(?:[\w-]+[_-])?(?:token|api[_-]?key|client[_-]?secret)|accesstoken|refreshtoken|authtoken')
SECRET_VALUE = (r'"[^"\n]*"|\x27[^\x27\n]*\x27|`[^`\n]*`|[^\s,;<>\x22\x27`]+')

def assignment_pattern(names):
    # The lookahead with a back-reference is an atomic group, which Python has only from 3.11.
    return re.compile(
        r'(?i)\b(?:' + names + r')\b["\x27]?[ \t]*[:=][ \t]*(?=(?P<scheme>(?:(?:Bearer|Basic)[ \t]+)?))(?P=scheme)'
        r'(?!["\x27`]?(?:\[secret-removed\]|<secret-removed>))'
        # A code literal such as jQuery's ``password:!0`` or ``token = None`` is not a secret value.
        r'(?!(?:!0|!1|true|false|null|undefined|None)(?![\w$.]))'
        # Nor is an empty text, as in the comparison IF(password="",1,0).
        r'(?!(?:""|\x27\x27|``)(?:[\s,;)}\]<>]|$))'
        r'(?P<value>' + SECRET_VALUE + r')')

PATTERNS['password_assignment'] = assignment_pattern(PASSWORD_NAMES)
TOKEN_ASSIGNMENT = assignment_pattern(TOKEN_NAMES)
COOKIE_LINE = re.compile(r'(?i)\b(?:set-cookie|cookie)\s*:\s*(?P<value>[^\r\n]+)')
COOKIE_PAIR = re.compile(r'(?i)\b[\w.-]+[ \t]*=[ \t]*(?!["\x27`]?\[secret-removed\])(?P<value>' + SECRET_VALUE + r')')
PATTERNS['token_or_cookie'] = TOKEN_ASSIGNMENT
PATTERNS['url_userinfo'] = re.compile(r'(?i)\b[a-z][a-z0-9+.-]*://(?P<value>(?!\[secret-removed\]@)[^\s/<>@"\x27]+)@')
PATTERNS['jwt'] = re.compile(r'(?<![\w-])(?P<value>eyJ[\w-]*\.[\w-]+\.[\w-]+)(?![\w-])')
SECRET_CATEGORIES = ('password_assignment', 'token_or_cookie', 'url_userinfo', 'jwt')
TAG = re.compile(r'<!--.*?-->|</?[a-zA-Z][\w:-]*(?:\s+(?:"[^"]*"|\x27[^\x27]*\x27|[^\x22\x27<>])*?)?\s*/?>', re.S)
BLOCK_TAG = re.compile(r'</?(?:address|article|aside|blockquote|body|button|canvas|caption|col|colgroup|dd|details|dialog|div|dl|dt|'
                       r'fieldset|figcaption|figure|footer|form|frame|frameset|h[1-6]|head|header|hr|html|iframe|img|input|legend|'
                       r'li|link|main|menu|meta|nav|object|ol|optgroup|option|p|pre|script|section|select|style|summary|svg|table|'
                       r'tbody|td|template|textarea|tfoot|th|thead|title|tr|ul|video)(?![\w-])', re.I)
LINE_TAG = re.compile(r'</?br(?![\w-])', re.I)  # a new line in one paragraph: white space
# What masking leaves behind is text, although it looks like a tag.
PLACEHOLDER = {'<secret-removed>', '<user>'}


SECRET_KEY = re.compile('(?:' + PASSWORD_NAMES + '|' + TOKEN_NAMES + ')', re.I)
TYPED = re.compile(r'-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?|true|false|null', re.I)


def typed_value(text, match):
    """True for a number, true, false or null written as JSON writes one under a quoted key, as in "authorization": 1
    (a count, not a credential)."""
    return bool(TYPED.fullmatch(match['value'])) and text[match.start() - 1:match.start()] in ('"', "'")


# A bare number (integer or decimal, optional sign) or true or false, as in api_token: 5 or password=123456.
# Sentence punctuation right after it is not part of the value.
BARE_VALUE = re.compile(r'[-+]?(?:\d+(?:\.\d+)?|\.\d+)|true|false', re.I)


def bare_value(value):
    """True for an unquoted number or true or false: a value, never a credential, in any kind of text (I-024)."""
    return bool(BARE_VALUE.fullmatch(value.rstrip('.,:;!?)]}')))


def typed_cell(value):
    """True for a table cell that is a number or true or false: never a secret, whatever its column is called (I-024)."""
    return bool(TYPED.fullmatch(value.strip())) and value.strip().lower() != 'null'


# v0.4.17: the session's own sign-in material. In the files the session itself writes (its report, notes and run
# records), a value under a sign-in name (session_id, JSESSIONID, session_token, a *_session or cookie name, a session
# name inside a Cookie or Set-Cookie line), or after Bearer, is removed even when it is only digits or true or false.
# A plain session or sid name holds a count, a time or a stage number (session: 2, session: 10:30) and is kept, unless
# its value is a long run of digits (6 or more), as a session ID is. The tester's form, attachments, lookups, generated
# data and feedback never go through this.
SIGN_IN_NAMES = (r'(?:[\w-]+[_-])?(?:session[_-]?(?:id|token|key)|cookie)|[\w-]+[_-]session|[a-z]*sess(?:ion)?id'
                 r'|set-cookie')
PLAIN_NAMES = r'session|sid'
SESSION_NAMES = SIGN_IN_NAMES + '|' + PLAIN_NAMES
SESSION_KEY = re.compile('(?:' + SESSION_NAMES + ')', re.I)
SIGN_IN_KEY = re.compile('(?:' + SIGN_IN_NAMES + ')', re.I)
LONG_ID = re.compile(r'\d{6,}')
_BARE = r'(?P<value>[-+]?(?:\d+(?:\.\d+)?|\.\d+)|true|false)(?!\w)'
_NAMED = r'\b["\x27]?[ \t]*[:=][ \t]*["\x27]?'
SESSION_SPANS = (re.compile(r'(?i)\b(?:' + SIGN_IN_NAMES + ')' + _NAMED + _BARE),
                 re.compile(r'(?i)\b(?:' + PLAIN_NAMES + ')' + _NAMED + r'(?P<value>\d{6,})(?![\w:]|\.\d)'),
                 re.compile(r'(?i)\bbearer[ \t]+' + _BARE))
COOKIE_NAMED_PAIR = re.compile(r'(?i)(?<![\w.-])(?P<name>[\w.-]+)[ \t]*=[ \t]*["\x27]?' + _BARE)


def session_text(text):
    """TEXT that the session wrote itself, with every bare value under a sign-in name (JSESSIONID, session_id, a session
    name in a Cookie line, a long session ID) or after Bearer replaced by the removal mark. Other values, such as theme=7
    in a Cookie line or session: 2, are left to the ordinary rules."""
    spans = {m.span('value') for rx in SESSION_SPANS for m in rx.finditer(text)}
    for line in COOKIE_LINE.finditer(text):
        spans |= {pair.span('value') for pair in COOKIE_NAMED_PAIR.finditer(text, *line.span('value'))
                  if SESSION_KEY.fullmatch(pair['name'])}
    for start, end in sorted(spans, reverse=True):
        text = text[:start] + SECRET + text[end:]
    return text


def session_value(key, value):
    """True for a number or true or false under a sign-in name, or a long run of digits under a plain session or sid
    name, in a file the session wrote."""
    key = str(key).strip()
    if value is None or isinstance(value, str) and not BARE_VALUE.fullmatch(value.strip()):
        return False
    if SIGN_IN_KEY.fullmatch(key):
        return True
    return (bool(SESSION_KEY.fullmatch(key)) and not isinstance(value, (bool, float))
            and bool(LONG_ID.fullmatch(str(value).strip())))


def holds_secret(value):
    """True when VALUE, found under a credential's name, is one to remove: text, never a number or true or false."""
    return bool(value) and not isinstance(value, (bool, int, float)) and value != SECRET


def secret_spans(text, category):
    # Cookie attributes and subsequent pairs must also be masked. Keep their names.
    for match in PATTERNS[category].finditer(text):
        if category == 'token_or_cookie' and COOKIE_LINE.match(match[0]) and '=' in match['value']:
            continue
        if category in ('password_assignment', 'token_or_cookie') and (typed_value(text, match) or bare_value(match['value'])):
            continue
        yield match.span('value')
    if category == 'token_or_cookie':
        for line in COOKIE_LINE.finditer(text):
            for pair in COOKIE_PAIR.finditer(text, *line.span('value')):
                if not bare_value(pair['value']):
                    yield pair.span('value')


# Between two pieces of text that a reader sees apart (cells, paragraphs). No pattern reaches across it.
BREAK = '\n\0\n'
# Characters that show nothing: a soft hyphen, and marks of no width.
UNSEEN = re.compile('[\u00ad\u200b-\u200d\u2060\ufeff]')
BLANK_LINE = re.compile(r'\n[^\S\n]*\n\s*')
# Markdown emphasis, code marks and escaped punctuation.
EMPHASIS = re.compile(r'\*{1,3}|~~|`+|(?<!\w)_{1,3}(?=\S)|(?<=\S)_{1,3}(?!\w)|\\(?=[!-/:-@\[-`{-~])')


# What other Markdown viewers hide and the report's own renderer shows.
OTHER_MARKDOWN = re.compile(r'~~|\\(?=@)')
MARKDOWN_EXTENSIONS = ['tables', 'attr_list', 'toc', 'md_in_html']
# Markup that can stand between two characters that are shown side by side.
MARKUP = (r'\\(?=[^\w\s])|[*_`~]+|!?\[|\](?:\([^()\n]*(?:\([^()\n]*\)[^()\n]*)*\)|[ ]?\[[^\]\n]*\])?|\{[:#.][^{}\n]*\}'
          r'|<!--.*?-->|<[^<>]*>|[\u00ad\u200b-\u200d\u2060\ufeff]')


@lru_cache(maxsize=16)
def rendered(text):
    """Markdown TEXT as the report's renderer shows it; None where that renderer is not installed."""
    try:
        from markdown import Markdown
    except ImportError:
        return None
    text = re.sub(r'<details(?![^>]*\bmarkdown=)([^>]*)>', r'<details markdown="1"\1>', text, flags=re.I)
    return Markdown(extensions=MARKDOWN_EXTENSIONS, output_format='html5').convert(text)


def markup_pattern(visible):
    """A pattern for VISIBLE in Markdown source, each shown character a group, with markup between them."""
    out = []
    for part in re.findall(r'\s+|\S', visible):
        out.append(r'((?:\s|>|&nbsp;|%s)+?)' % MARKUP if part.isspace() else '(%s)' % re.escape(part))
    return re.compile(('(?:%s)*?' % MARKUP).join(out), re.S)


def gaps(start, end, spans):
    """The parts of start..end that SPANS leave out."""
    for a, b in sorted(spans):
        if a > start:
            yield start, a
        start = max(start, b)
    if end > start:
        yield start, end


def in_source(text, visible):
    """The Edits' blocks for each place of Markdown TEXT that can be shown as VISIBLE."""
    if not visible.strip() or len(visible) > 400:
        return
    pattern = markup_pattern(visible)
    for reading in readings(text, 'md'):
        if reading.shown:
            continue
        for m in pattern.finditer(reading.text):
            spans = []
            for n, part in enumerate(re.findall(r'\s+|\S', visible), 1):
                a, b = m.span(n)
                if part.isspace():  # the space, not the markup around it
                    spans += [(a + w.start(), a + w.end()) for w in re.finditer(MARKUP + r'|(?P<space>\s[\s>]*|&nbsp;)', reading.text[a:b], re.S)
                              if w.lastgroup]
                else:
                    spans.append((a, b))
            before = re.search(r'[*_`~]*$', reading.text[max(0, m.start() - 8):m.start()])[0]
            after = re.match(r'[*_`~]*', reading.text[m.end():m.end() + 8])[0]
            for first, last in (('', ''), ('', after), (before, ''), (before, after)):  # marks that would be left with nothing between them
                start, end = m.start() - len(first), m.end() + len(last)
                cuts = gaps(start, end, spans)
                runs, extra = [[]], []
                for a, b in cuts:
                    for w in re.finditer(r'[*_`~]+|\\(?=[^\w\s])|[\[\]<>{}]', reading.text[a:b]):
                        if w[0] in '[]<>{}':
                            runs.append([])
                        else:
                            runs[-1].append((a + w.start(), a + w.end(), w[0]))
                done = True
                for marks in runs:
                    if all(w[2] == '\\' or sum(v[2] == w[2] for v in marks) % 2 == 0 for w in marks):
                        extra += [w[:2] for w in marks]
                    else:
                        done = False
                if done:
                    spans += extra
                    break
            spans.sort()
            blocks = [x for a, b in spans for x in reading.at(a, b)]
            if blocks:
                yield merged(blocks), any(e - b > 1 for a, z in spans for b, e in [x for x in reading.origin[a:z] if x])


def in_page(text, visible, places):
    """Those of PLACES that the page shows as VISIBLE: each is marked with a character of its own, and the page is read once."""
    starts = {}
    for place in places:
        starts.setdefault(place[0][0][0], place)
    marks = sorted(starts.items())[:6000]
    if not marks or re.search('[\ue000-\uf8ff]', text):
        return []
    marked, at = [], 0
    for n, (start, _) in enumerate(marks):
        marked += [text[at:start], chr(0xe000 + n)]
        at = start
    found = set()
    for reading in readings(rendered(''.join(marked) + text[at:]) or ''):
        plain, where = [], {}
        for ch in reading.text:
            if 0xe000 <= ord(ch) < 0xe000 + len(marks):
                where.setdefault(len(plain), []).append(ord(ch) - 0xe000)
            else:
                plain.append(ch)
        plain = ''.join(plain)
        at = plain.find(visible)
        while at >= 0:
            found.update(where.get(at, ()))
            at = plain.find(visible, at + 1)
    return [marks[n][1] for n in sorted(found)]


class Edit:
    """One replacement: the parts of the source it removes, and what it writes instead."""

    def __init__(self, blocks, text, decoded, removed=''):
        self.blocks, self.text, self.decoded, self.removed = blocks, text, decoded, removed


def merged(blocks):
    out = []
    for start, end in sorted(blocks):
        if out and start <= out[-1][1]:
            out[-1] = (out[-1][0], max(end, out[-1][1]))
        else:
            out.append((start, end))
    return out


class Reading:
    """Text as one reader sees it, and where in the source each character came from (None for a break)."""

    def __init__(self, text, pieces=None, parent=None, shown=False):
        self.text, self.pieces, self.parent, self.shown, self._origin, self.model = text, pieces, parent, shown, None, None

    @property
    def origin(self):
        if self._origin is None:
            if self.model is not None:
                self._origin = list(self.model.origin)
            elif self.parent is None:
                self._origin = [(i, i + 1) for i in range(len(self.text))]
            else:
                base, out = self.parent.origin, []
                for size, start, end in self.pieces:  # (characters here, the part of the parent they came from)
                    if start is None:
                        out += [None] * size
                    elif size == end - start:
                        out += base[start:end]
                    else:
                        spans = [s for s in base[start:end] if s]
                        out += [(spans[0][0], spans[-1][1]) if spans else None] * size
                self._origin = out
        return self._origin

    def child(self, pieces, shown=False):
        """PIECES: (text, start, end) with start None for a break."""
        pieces = [p for p in pieces if p[0]]
        return Reading(''.join(p[0] for p in pieces), [(len(p[0]), p[1], p[2]) for p in pieces], self, shown)

    def at(self, start, end):
        return merged([s for s in self.origin[start:end] if isinstance(s, tuple)])

    def replace(self, spans):
        """Replace each (start, end, text); spans are in order and do not overlap."""
        for start, end, new in reversed(spans):
            if start == end or self.text[start:end] == new:
                continue
            origin = self.origin
            before = after = ''
            while start and isinstance(origin[start], Edit) and origin[start - 1] is origin[start]:
                start -= 1
                before = self.text[start] + before
            while end < len(origin) and isinstance(origin[end - 1], Edit) and origin[end] is origin[end - 1]:
                after += self.text[end]
                end += 1
            blocks, decoded, removed, last = [], False, '', None
            for at, s in enumerate(origin[start:end], start):
                if not isinstance(s, Edit):
                    removed += self.text[at]
                elif s is not last:
                    removed += s.removed
                last = s
                if isinstance(s, Edit):
                    blocks += s.blocks
                    decoded |= s.decoded
                elif s:
                    blocks.append(s)
                    decoded |= s[1] - s[0] > 1
            new = before + new + after
            edit = Edit(merged(blocks), new, decoded, removed)
            self.text = self.text[:start] + new + self.text[end:]
            origin[start:end] = [edit] * len(new)

    def sub(self, pattern, new, flags=0, group=0):
        spans = []
        for m in re.finditer(pattern, self.text, flags):
            value = new(m) if callable(new) else new
            spans.append((*m.span(group), value))
        self.replace(spans)

    def edits(self):
        out = []
        for s in self._origin or ():
            if isinstance(s, Edit) and (not out or out[-1] is not s):
                out.append(s)
        return out

    def copy(self):
        new = Reading(self.text, shown=self.shown)
        new.model = self
        return new


def is_tag(tag):
    return tag[0].lower() not in PLACEHOLDER


def shown(reading, prose):
    """READING without inline tags and unseen characters, with a line end at each <br> and a break at each block tag; None when that is the same."""
    text, pieces, at = reading.text, [], 0
    if '<' not in text and not UNSEEN.search(text) and not any(rx.search(text) for rx in hidden_marks(prose)):
        return None
    for tag in TAG.finditer(text) if '<' in text else ():
        if is_tag(tag):
            pieces += [(text[at:tag.start()], at, tag.start()), ('\n' if LINE_TAG.match(tag[0]) else BREAK if BLOCK_TAG.match(tag[0]) else '', None, None)]
            at = tag.end()
    pieces.append((text[at:], at, len(text)))
    result = reading.child(pieces, True)
    for rx in (UNSEEN, *hidden_marks(prose)):
        if rx.search(result.text):
            pieces, at = [], 0
            for m in rx.finditer(result.text):
                pieces.append((result.text[at:m.start()], at, m.start()))
                at = m.end()
            result = result.child([*pieces, (result.text[at:], at, len(result.text))], True)
    return result if result.text != text else None


def decoded_reading(reading):
    """READING with the character references between its tags read once; None when there is none."""
    text, pieces, at = reading.text, [], 0
    if '&' not in text:
        return None
    changed = False
    tags = [tag.span() for tag in TAG.finditer(text) if is_tag(tag)] if '<' in text else []
    for start, end in [*tags, (len(text), len(text))]:
        for m in REFERENCE.finditer(text, at, start):
            value = html.unescape(m[0])
            if value != m[0]:
                changed = True
                pieces += [(text[at:m.start()], at, m.start()), (value, *m.span())]
                at = m.end()
        pieces.append((text[at:end], at, end))
        at = end
    return reading.child(pieces) if changed else None


def readings(text, prose=False, depth=0):
    """Every way TEXT can be read: as it is, as shown, its attribute values, and each again with references decoded."""
    base, out, seen = Reading(text), [], set()
    if prose and BLANK_LINE.search(text):  # a blank line parts two paragraphs
        pieces, at = [], 0
        for m in BLANK_LINE.finditer(text):
            pieces += [(text[at:m.start()], at, m.start()), (BREAK, None, None)]
            at = m.end()
        base = base.child([*pieces, (text[at:], at, len(text))])

    def add(reading, depth):
        out.append(reading)
        view = shown(reading, prose)
        if view:
            out.append(view)
        if depth >= DEPTH:
            return
        for start, end, _ in attribute_values(reading.text):
            value = reading.text[start:end]
            key = (reading.at(start, start + 1)[:1], reading.at(end - 1, end)[-1:], value) if end > start else None
            if key and str(key) not in seen:
                seen.add(str(key))
                add(reading.child([(value, start, end)]), depth + 1)
        later = decoded_reading(reading)
        if later:
            add(later, depth + 1)
    add(base, depth)
    return out


def whole_label(text, start, end):
    """True when text[start:end] is all that a link shows: an empty one could not be followed."""
    return bool(re.match(r'</a\b', text[end:end + 4], re.I) and re.search(r'<a\b[^<>]*>$', text[max(0, start - 1000):start], re.I)
                or text[start - 1:start] == '[' and text[end:end + 2] in ('](', ']['))


def apply(text, found, markdown=False):
    """TEXT with the edits of several readings made. Where they overlap, one replacement is written for all of them."""
    found = [e for e in found if e.blocks]
    found.sort(key=lambda e: e.blocks[0])
    groups, taken = [], []  # taken: (start, end, group) of each block, to find what overlaps
    parent = list(range(len(found)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    last_end, last = -1, None
    for start, end, i in sorted((s, e, i) for i, edit in enumerate(found) for s, e in edit.blocks):
        if last is not None and start < last_end:
            parent[root(i)] = root(last)
        if end > last_end:
            last_end, last = end, i
    for i, edit in enumerate(found):
        taken.append((root(i), edit))
    for key in {k for k, _ in taken}:
        groups.append([e for k, e in taken if k == key])
    pieces = []
    for group in groups:
        size = lambda e: sum(b - a for a, b in e.blocks)
        chosen = max(group, key=size)
        new = html.escape(chosen.text, quote=False) if chosen.decoded else chosen.text
        blocks = merged([b for e in group for b in e.blocks])
        labels = [n > 0 and whole_label(text, start, end) for n, (start, end) in enumerate(blocks)]
        for n, (start, end) in enumerate(blocks):
            if any(labels) and n and text[start:end].isspace():
                continue  # it stands between links that each keep a label
            write = '' if n and not labels[n] else new
            if markdown and write.startswith('[') and write.endswith(']') and (
                    text[end:end + 1] in ('(', '[') and text[end:end + 1]
                    or text[end:end + 1] == ':' and not text[:start].rpartition('\n')[2].strip()):
                write = '\\' + write[:-1] + '\\]'  # in Markdown, [text](...) and [text]: ... are not text
            if markdown and write.startswith('[') and (start - len(text[:start].rstrip('\\'))) % 2:
                write = '\\' + write  # the backslash before it was shown; it must not escape the bracket
            pieces.append((start, end, write))
    for start, end, new in sorted(pieces, reverse=True):
        text = text[:start] + new + text[end:]
    return text


ATTRIBUTE = re.compile(r'=\s*(?:"(?P<double>[^"]*)"|\x27(?P<single>[^\x27]*)\x27|(?P<bare>[^\s"\x27=<>`]+))')


def attribute_values(text):
    """(start, end, bare) of each attribute value, or comment, that holds a reference or a tag."""
    if '=' not in text and '<!--' not in text:
        return
    regions, at = [], 0
    for tag in TAG.finditer(text):  # what lies between tags may hold a malformed one
        regions += [(at, tag.start(), False), (*tag.span(), tag[0].startswith('<!--'))]
        at = tag.end()
    for begin, stop, comment in [*regions, (at, len(text), False)]:
        found = [(begin + 4, stop - 3, False)] if comment else [
            (*value.span(value.lastgroup), value.lastgroup == 'bare') for value in ATTRIBUTE.finditer(text, begin, stop)]
        for start, end, bare in found:
            value = text[start:end]
            if '<' in value or UNSEEN.search(value) or '&' in value and html.unescape(value) != value:
                yield start, end, bare


def mask_attributes(text, mask):
    """Apply MASK to those values; a value keeps the spelling of what is not masked."""
    for start, end, bare in reversed(list(attribute_values(text))):
        value = text[start:end]
        clean = mask(value)
        if clean != value:
            clean = clean.replace('<user>', '&lt;user&gt;')
            text = text[:start] + ('"%s"' % clean if bare else clean) + text[end:]
    return text


# As HTML reads character references, with or without the semicolon.
REFERENCE = re.compile(r'&(?:#[0-9]+;?|#[xX][0-9a-fA-F]+;?|[^\t\n\f <&#;]{1,32};?)')


# Text encoded more deeply than this is shown to a reader as references, not as the value.
DEPTH = 6


def mask_secrets(reading):
    if PATTERNS['private_key'].search(reading.text):
        return
    spans = sorted({span for category in SECRET_CATEGORIES for span in secret_spans(reading.text, category)})
    out = []
    for start, end in spans:
        if out and start < out[-1][1]:
            out[-1] = (out[-1][0], max(end, out[-1][1]))
        else:
            out.append((start, end))
    inside = lambda a, b: (a + 1, b - 1) if b - a > 2 and reading.text[a] in '\x27"`' and reading.text[a] == reading.text[b - 1] else (a, b)
    reading.replace([(*inside(a, b), SECRET) for a, b in out])



# What stops a return pack: a credential, or a name the tester asked to mask. Nothing else is judged.
BLOCKING = {*SECRET_CATEGORIES, 'private_key', 'known_value'}
IMAGE = {'.png', '.jpg', '.jpeg', '.gif', '.webp'}
BINARY = {'.xlsx', '.xls', '.zip', '.pdf', '.docx'}


def fingerprint(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()[:12]


def scan_text(text, known=(), prose=False, places=None):
    """{category: [line, ...]} for what any reading of TEXT holds. PROSE: Markdown or plain prose, where emphasis and blank lines count.
    PLACES: (offset, source line, whether line ends in the text are the source's) for each piece of a text put together from pieces."""
    found = {}
    every = readings(text, prose)

    def note(cat, at):
        found.setdefault(cat, set()).add(at)
    for reading in every:
        for cat, rx in PATTERNS.items():
            spans = secret_spans(reading.text, cat) if cat in SECRET_CATEGORIES else (m.span() for m in rx.finditer(reading.text))
            for start, end in spans:
                note(cat, (reading.at(start, end) or [(0, 0)])[0][0])
        for value in known:
            if value.strip():
                for m in re.finditer(words(value), reading.text, re.I):
                    note('known_value', (reading.at(*m.span()) or [(0, 0)])[0][0])
    # A heading's words, joined into the name of its place or a link to it.
    for at, anchor in [(at, a) for at, _, a in anchors(text, ANCHOR_DEFINED)] + [(at, f) for at, _, f in link_places(text)]:
        if names_anchor(anchor, known):
            note('known_value', at)
    page = rendered(text) if prose == 'md' else None
    if page:  # what only the rendered page shows
        for cat, shown_text in page_findings(page, known):
            if cat not in BLOCKING:
                continue
            at = next((blocks[0][0] for blocks, _ in in_source(text, shown_text)), 0)
            note(cat, at)

    starts = [p[0] for p in places or ()]

    def source_line(at):
        if not places:
            return line_of(text, at)
        offset, line, own = places[bisect_right(starts, at) - 1]
        return line + (text.count('\n', offset, at) if own else 0)
    return {cat: sorted({source_line(at) for at in spots}) for cat, spots in found.items()}


def line_of(text, at):
    return text.count('\n', 0, at) - text.count(BREAK, 0, at) + 1


def page_findings(page, known):
    """(category, shown text) for what a rendered page holds."""
    out = []
    for reading in readings(page):
        for cat, rx in PATTERNS.items():
            spans = secret_spans(reading.text, cat) if cat in SECRET_CATEGORIES else (m.span() for m in rx.finditer(reading.text))
            out += [(cat, reading.text[a:b]) for a, b in spans]
        out += [('known_value', m[0]) for value in known if value.strip() for m in re.finditer(words(value), reading.text, re.I)]
    return list(dict.fromkeys(out))


LINK_MARKUP = re.compile(r'!?\[(?=[^\[\]\n]*\][(\[])|\](?:\([^()\n]*\)|\[[^\]\n]*\])')


def hidden_marks(prose):
    """What a reading of prose leaves out. Markdown is also rendered; without its renderer, every mark is taken to be hidden."""
    if prose is True:
        return (EMPHASIS,)
    if prose:
        return (OTHER_MARKDOWN,) if rendered('') is not None else (LINK_MARKUP, EMPHASIS)
    return ()


def prose_kind(suffix):
    """How text of this kind is shown: Markdown is rendered, plain prose keeps its marks."""
    return {'.md': 'md', '.txt': True}.get(suffix, False)


def json_pieces(text):
    """(string, line) for each key and value of a JSON document, in order, with 'KEY: unmasked-value' after a credential's key
    that holds text (a number or true or false under such a key is a value, never a credential)."""
    tokens = iter(text.count('\n', 0, m.start()) + 1 for m in re.finditer(r'"(?:[^"\\]|\\.)*"', text))

    class Pairs(list):
        pass

    def strings(value):
        if isinstance(value, Pairs):
            for key, child in value:
                line = next(tokens)
                yield key, line
                if SECRET_KEY.fullmatch(key) and holds_secret(child):
                    yield key + ': unmasked-value', line
                yield from strings(child)
        elif isinstance(value, list):
            for child in value:
                yield from strings(child)
        elif isinstance(value, str):
            yield value, next(tokens)
    yield from strings(json.loads(text, object_pairs_hook=Pairs))


def content_pieces(text, suffix):
    """(string, source line, whether its line ends are the source's) for a structured file; None for other text."""
    if suffix == '.json':
        return [(value, line, False) for value, line in json_pieces(text)]
    if suffix == '.jsonl':
        return [(value, n, False) for n, line in enumerate(text.splitlines(), 1) if line.strip() for value, _ in json_pieces(line)]
    if suffix in ('.csv', '.tsv'):
        reader = csv.reader(io.StringIO(text, newline=''), delimiter='\t' if suffix == '.tsv' else ',', strict=True)
        out, header, private, before = [], None, set(), 0
        for row in reader:
            line = before + 1
            if header is None:
                header, private = row, {i for i, value in enumerate(row) if SECRET_KEY.fullmatch(value.strip())}
                for value in row:
                    out.append((value, line, True))
                    line += value.count('\n')
            else:
                for i, cell in enumerate(row):
                    out.append((header[i] + ': unmasked-value' if i in private and cell and cell != SECRET and not typed_cell(cell)
                                else cell, line, True))
                    line += cell.count('\n')
            before = reader.line_num
        return out
    return None


def scan_content(text, suffix, known=()):
    """Inspect strings and credential columns without treating escape sequences as values. Lines are those of the source."""
    try:
        pieces = content_pieces(text, suffix)
    except (ValueError, csv.Error):
        pieces = None
    if pieces is None:
        return scan_text(text, known, prose_kind(suffix))
    places, at = [], 0
    for value, line, own in pieces:
        places.append((at, line, own))
        at += len(value) + len(BREAK)
    return scan_text(BREAK.join(value for value, _, _ in pieces), known, False, places or [(0, 1, False)])


def access_failed(error):
    """True when ERROR is the file system refusing or losing the file (permission, a missing file, a lock), not its content."""
    return isinstance(error, OSError) and (error.errno is not None or isinstance(error, (
        PermissionError, FileNotFoundError, IsADirectoryError, NotADirectoryError, BlockingIOError, TimeoutError)))


def damaged(error):
    """True when ERROR, raised while a workbook was read, comes from what the file holds; False when the reader itself failed
    or the file could not be opened."""
    if isinstance(error, (MemoryError, RecursionError)) or access_failed(error):
        return False
    if isinstance(error, (OSError, ValueError, KeyError, EOFError, SyntaxError, zipfile.BadZipFile, zlib.error, NotImplementedError)):
        return True
    frames = traceback.extract_tb(error.__traceback__)
    return bool(frames) and bool(re.search(r'[\\/](?:openpyxl|zipfile|xml|et_xmlfile)(?:[\\/]|\.py$)', frames[-1].filename))


def failure(error):
    """The type and place of an unexpected error, without its message, which could quote the text."""
    here = Path(__file__).resolve().parent
    frames = [f for f in traceback.extract_tb(error.__traceback__) if Path(f.filename).resolve().parent == here]
    return type(error).__name__ + (' at %s:%d' % (Path(frames[-1].filename).name, frames[-1].lineno) if frames else '')


def workbook_cells(path):
    """The text of every cell, read as a workbook; raises when it cannot be read as one."""
    from openpyxl import load_workbook
    with Path(path).open('rb') as stream:
        book = load_workbook(stream, read_only=True, data_only=False)
        try:
            return [str(value) for sheet in book for row in sheet.values for value in row if value is not None]
        finally:
            book.close()


def scan_cells(cells, known=()):
    return scan_text(BREAK.join(cells), known)


def scan(paths, known=()):
    results, images, skipped = [], [], []
    files = []
    for p in paths:
        p = Path(p)
        files += sorted(x for x in p.rglob('*') if x.is_file()) if p.is_dir() else [p]
    for f in files:
        suffix = f.suffix.lower()
        if suffix in IMAGE:
            images.append(str(f))
            continue
        if suffix == '.xlsx':
            try:
                cells = workbook_cells(f)
            except Exception as error:
                if not damaged(error):
                    raise
                skipped.append({'file': str(f), 'reason': 'could not be read as an Excel workbook'})
                continue
            hits = scan_cells(cells, known)
            if hits:
                results.append({'file': str(f), 'findings': {k: {'count': len(v), 'lines': v[:20]} for k, v in hits.items()}})
            continue
        if suffix in BINARY:
            skipped.append({'file': str(f), 'reason': 'binary office/archive file; inspect its text separately'})
            continue
        try:
            text = f.read_text(encoding='utf-8-sig')
        except (UnicodeDecodeError, OSError):
            skipped.append({'file': str(f), 'reason': 'not readable as UTF-8 text'})
            continue
        hits = scan_content(text, suffix, known)
        if hits:
            results.append({'file': str(f), 'findings': {c: {'count': len(v), 'lines': v[:20]}
                                                          for c, v in sorted(hits.items())}})
    blocking = sorted({c for r in results for c in r['findings'] if c in BLOCKING})
    return {'files_scanned': len(files) - len(images) - len(skipped), 'files_with_findings': len(results),
            'results': results, 'images_not_scanned': images, 'not_scanned': skipped,
            'known_values': [fingerprint(v) for v in known if v],
            'blocking_categories': blocking,
            'note': 'Matched text is never printed. Only credential-like values are looked for.'}


def sanitize(source, destination, known=(), replace_home=False, suffix=None, own=False):
    """Write a copy of one text file with credential-like values removed and KNOWN names masked; with REPLACE_HOME,
    home-folder paths too. The source is never changed, and a file with nothing to remove is copied byte for byte.

    ``suffix`` reads the content as that kind (for example '.json' for a single JSON
    document saved under a .jsonl name); by default the source's own suffix decides.
    ``own``: a file the session wrote itself, where a bare value under a cookie or session name also goes (session_text).
    """
    source = Path(source)
    raw = source.read_bytes()
    text = raw.decode('utf-8-sig')
    suffix = (suffix or source.suffix).casefold()
    clean = lambda value: (session_text if own else str)(sanitize_string(value, known, replace_home))
    if suffix in ('.json', '.jsonl'):
        def redact_value(data):
            if isinstance(data, dict):
                result = {}
                for key, value in data.items():
                    # A number or true or false under a credential's name is a value, never a credential.
                    if SECRET_KEY.fullmatch(key) and holds_secret(value) and not PATTERNS['private_key'].search(str(value)):
                        value = SECRET
                    elif own and session_value(key, value):
                        value = SECRET
                    result[clean(key)] = redact_value(value)
                return result
            if isinstance(data, list):
                return [redact_value(value) for value in data]
            if isinstance(data, str):
                return clean(data)
            return data

        if suffix == '.jsonl':
            lines = [json.loads(line) for line in text.splitlines() if line.strip()]
            masked = [redact_value(line) for line in lines]
            changed = masked != lines
            text = ''.join(json.dumps(line, ensure_ascii=False) + '\n' for line in masked)
        else:
            data = json.loads(text)
            masked = redact_value(data)
            changed = masked != data
            text = json.dumps(masked, ensure_ascii=False, indent=2) + '\n'
    elif suffix in ('.csv', '.tsv'):
        delimiter = '\t' if suffix == '.tsv' else ','
        rows = list(csv.reader(io.StringIO(text, newline=''), delimiter=delimiter, strict=True))
        header = rows[0] if rows else []
        masked = [[clean(value) for value in header]] + [
            [SECRET if index < len(header) and SECRET_KEY.fullmatch(header[index].strip()) and value and value != SECRET
             and not typed_cell(value) and not PATTERNS['private_key'].search(value)
             or own and index < len(header) and session_value(header[index], value) else clean(value)
             for index, value in enumerate(row)]
            for row in rows[1:]] if rows else []
        changed = masked != rows
        stream = io.StringIO(newline='')
        csv.writer(stream, delimiter=delimiter).writerows(masked)
        text = stream.getvalue()
    else:
        masked = sanitize_string(text, known, replace_home, prose_kind(suffix))
        masked = session_text(masked) if own else masked
        changed = masked != text
        text = masked
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if changed:
        destination.write_text(text, encoding='utf-8')
    elif destination.resolve() != source.resolve():
        destination.write_bytes(raw)
    return destination


# Where a page names a place in itself (an element's id or name, an attribute-list id), and a link's place: its path and fragment.
ANCHOR_DEFINED = re.compile(r"""(\b(?:id|name)\s*=\s*["'])([^"'<>]*)(?=["'])|(\{[^{}\n]*?#)([\w.:-]+)""", re.I)
LINK_FRAGMENT = re.compile(r"""(\bhref\s*=\s*["']\s*)([^"'#<>\s]*)#([^"'<>\s]*)|(\]\(\s*<?)([^\s)>#]*)#([^\s)>]+)"""
                           r"""|(^[ ]{0,3}\[[^\]\n]+\]:[ \t]*<?)([^\s>#]*)#([^\s>]+)""", re.I | re.M)
HEADING = re.compile(r'<h([1-6])\b([^>]*)>(.*?)</h\1>', re.I | re.S)


def plain_words(text):
    """The words of TEXT as a heading's id spells them: without accents, case or apostrophes."""
    import unicodedata
    text = re.sub('[%s]' % re.escape(APOSTROPHES), '', text)  # a slug drops every kind, a modifier letter included
    text = ''.join(c for c in unicodedata.normalize('NFKD', text) if not unicodedata.combining(c))
    return re.findall(r'[^\W_]+', text.casefold())


def anchor_words(anchor):
    from urllib.parse import unquote
    return plain_words(unquote(anchor))


def names_anchor(anchor, known=()):
    """True when ANCHOR, a page's name for a place, spells a name the tester asked to mask: a heading's words joined by hyphens."""
    joined = ' '.join(anchor_words(anchor))
    if not joined:
        return False
    for value in known:
        parts = plain_words(re.sub(r"[^\w\s-]", '', value))
        if parts and re.search(r'(?<!\S)%s(?!\S)' % re.escape(' '.join(parts)), joined):
            return True
    return False


def anchors(text, pattern):
    """(start, prefix, anchor) for each id or attribute-list id that ANCHOR_DEFINED finds in TEXT."""
    for m in pattern.finditer(text):
        n = next(i for i in range(1, len(m.groups()) + 1, 2) if m[i] is not None)
        yield m.start(n + 1), m[n], m[n + 1]


def link_places(text):
    """(start of the fragment, path, fragment) for each link with a fragment in TEXT."""
    for m in LINK_FRAGMENT.finditer(text):
        n = next(i for i in (1, 4, 7) if m[i] is not None)
        yield m.start(n + 2), m[n + 1], m[n + 2]


def renamed_anchors(original, cleaned, kind, known=()):
    """(CLEANED, {old id: new id}) with each id that spells private text renamed. A heading takes the id the report's
    renderer gives its masked text, in Markdown and HTML alike; any other such id a neutral one. Links are changed by relink."""
    spells = lambda a: names_anchor(a, known)
    heading_ids = lambda page: [re.search(r'\bid="([^"]*)"', m[2])[1] for m in HEADING.finditer(page or '') if 'id="' in m[2]]
    mapping = {}
    if kind == 'md':
        before, after = heading_ids(rendered(original)), heading_ids(rendered(cleaned))
        if before and len(before) == len(after):
            # Every heading whose id moves, an ordinary one displaced by a masked one included.
            mapping = {o: n for o, n in zip(before, after) if o != n and not spells(n)}
        taken = set(re.findall(r'\bid="([^"]*)"', rendered(cleaned) or ''))
        out, at = [], 0
        for start, _, anchor in anchors(cleaned, ANCHOR_DEFINED):
            if spells(anchor):
                if anchor not in mapping:
                    mapping[anchor] = _neutral_id(taken)
                out += [cleaned[at:start], mapping[anchor]]
                at = start + len(anchor)
        return ''.join(out + [cleaned[at:]]), mapping
    return renamed_html_anchors(original, cleaned, spells)


def _neutral_id(taken):
    n = 1
    while 'section-%d' % n in taken:
        n += 1
    taken.add('section-%d' % n)
    return 'section-%d' % n


def renamed_html_anchors(original, cleaned, spells):
    """(CLEANED, {old id: new id}) for an HTML page. Each id of ORIGINAL that spells private text is paired with the same id
    in CLEANED, however masking has spelled it there, and takes a distinct safe id: a heading's, or a section's around its
    first heading, from the renderer's slug of the masked heading text; any other element's a neutral one."""
    try:
        from markdown.extensions.toc import slugify, unique
    except ImportError:
        slugify = unique = None
    before, after = list(anchors(original, ANCHOR_DEFINED)), list(anchors(cleaned, ANCHOR_DEFINED))
    if len(before) != len(after):  # masking changed the page's ids: rename what still spells private text
        before = after
    private = [(a, b) for a, b in zip(before, after) if spells(a[2])]
    taken = {b[2] for a, b in zip(before, after) if not spells(a[2])}
    mapping, out, at = {}, [], 0
    for (_, _, old), (start, _, written) in private:
        if old not in mapping:
            tag = cleaned.rfind('<', 0, start)
            m = re.match(r'<(h[1-6]|section)\b', cleaned[tag:], re.I)
            head = HEADING.search(cleaned, tag) if m else None
            text = html.unescape(re.sub(r'<[^>]+>', '', head[3])) if head else ''
            mapping[old] = unique(slugify(text, '-') or 'section', taken) if head and unique else _neutral_id(taken)
            taken.add(mapping[old])
        out += [cleaned[at:start], mapping[old]]
        at = start + len(written)
    return ''.join(out + [cleaned[at:]]), mapping


def kept_fragments(original, cleaned, known=()):
    """{n: fragment} for each link of ORIGINAL whose fragment spells a private value, by its place n among the links of
    CLEANED, the masked copy, so that relink can follow the fragment as it was written. Held in memory, never in the text.
    Empty when masking changed which links there are: relink then drops what still spells private text."""
    before, after = list(link_places(original)), list(link_places(cleaned))
    if len(before) != len(after):
        return {}
    return {n: fragment for n, (_, _, fragment) in enumerate(before) if names_anchor(fragment, known)}


def relink(text, here, maps, known=(), kept=None):
    """TEXT of the packed document HERE (its path in the pack), with each link to a renamed id changed to match, whichever
    packed document holds it. MAPS: {path in the pack: {old id: new id}}. KEPT: {n: original fragment} for the nth link,
    from kept_fragments. A link that still spells private text and leads to no renamed id loses the identifying fragment and
    leads to its page, never to a guessed section."""
    import posixpath
    from urllib.parse import unquote
    out, at = [], 0
    for n, (start, path, written) in enumerate(link_places(text)):
        fragment = (kept or {}).get(n, written)
        local = not re.match(r'[A-Za-z][\w+.-]*:|//', path)
        page = path.partition('?')[0]  # a query does not change which document a link opens
        target = posixpath.normpath(posixpath.join(posixpath.dirname(here), unquote(page))) if page else here
        new = maps.get(target, {}).get(unquote(fragment)) if local else None
        if new is not None:
            out += [text[at:start], new]
            at = start + len(written)
        elif names_anchor(fragment, known):
            out += [text[at:start - 1], '' if path else posixpath.basename(here)]
            at = start + len(written)
    return ''.join(out + [text[at:]])


def sanitize_string(text, known=(), replace_home=False, prose=False, depth=0):
    """TEXT with credential-like values removed and the KNOWN names masked, however it is read; with REPLACE_HOME,
    home-folder paths too. Everything else keeps its own spelling."""
    if depth < DEPTH:
        text = mask_attributes(text, lambda value: sanitize_string(value, known, replace_home, False, depth + 1))
    every, of = None, None

    def step(text, mask):
        nonlocal every, of
        if of != text:
            every, of = readings(text, prose), text
        raw, edits = {}, []
        for reading in every:
            view = reading.copy()
            mask(view)
            for edit in view.edits():
                if not edit.blocks:
                    continue
                plain = raw.get(edit.blocks[0][0])
                if view.shown and plain:  # what follows the tag is only punctuation: keep it
                    rest = [(max(a, plain.blocks[-1][1]), b) for a, b in edit.blocks if b > plain.blocks[-1][1]]
                    if not re.search(r'\w', ''.join(of[a:b] for a, b in rest)):
                        continue
                raw.setdefault(edit.blocks[0][0], edit)
                edits.append(edit)
        return shown_in_markdown(apply(text, edits, prose == 'md'), lambda html_text: [
            (e.removed, e.text) for reading in readings(html_text) for e in masked_view(reading, mask)])

    def masked_view(reading, mask):
        view = reading.copy()
        mask(view)
        return view.edits()

    def shown_in_markdown(text, private):
        """Mask what the rendered page still shows: a name split across a link, emphasis or an escape."""
        if prose != 'md' or rendered(text) is None:
            return text
        left = private(rendered(text))
        for visible, new in dict.fromkeys(left):
            tries = 0
            while (visible, new) in left and tries < 40:
                places = list(in_source(text, visible))
                sure = in_page(text, visible, places)
                for some in ([sure] if sure else []) + [[place] for place in places]:
                    tries += 1
                    trial = apply(text, [Edit(blocks, new, decoded, visible) for blocks, decoded in some], True)
                    now = private(rendered(trial))
                    if now.count((visible, new)) < left.count((visible, new)):  # it was shown
                        text, left = trial, now
                        break
                    if tries >= 40:
                        break
                else:
                    break
        return text

    def names_and_secrets(view):
        for value in sorted(known, key=len, reverse=True):
            if value.strip():
                view.sub(words(value), '[redacted]', re.I)
        mask_secrets(view)

    def home(view):
        view.sub(HOME_FOLDER, lambda m: '/%s/<user>/' % m['root'] if m['root'] else
                 '%s%s%s%s<user>%s' % (m['drive'], m['sep'], m['users'], m['sep'], m['sep']))

    for _ in range(4):  # what is left once something is masked may need masking itself
        before = text
        text = step(text, names_and_secrets)
        if replace_home:
            text = step(text, home)
        if text == before:
            break
    return text


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('paths', nargs='+')
    parser.add_argument('--json', type=Path)
    # v0.4.14: the form link is no longer masked, so a setup request has nothing to add; it is accepted and ignored.
    parser.add_argument('--setup', type=Path, action='append', default=[], help=argparse.SUPPRESS)
    # v0.4.14: names are no longer looked for; --known-values is accepted and ignored.
    parser.add_argument('--known-values', type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    result = scan(args.paths)
    retired = [message for given, message in (
        (args.known_values, '--known-values is no longer used: the scan does not look for names, so nothing was checked.'),
        (args.setup, '--setup is no longer used: the scan does not look for the form link or its values.')) if given]
    if retired:
        result['retired_options'] = retired
    text = json.dumps(result, indent=2)
    if args.json:
        args.json.write_text(text + '\n', encoding='utf-8')
    sys.stdout.write(text + '\n')
    return 0


def identifying_names(parameters, supplied):
    """Combine names supplied by the tester with case IDs carried by the link."""
    if not isinstance(supplied, list) or not all(isinstance(n, str) for n in supplied):
        raise ValueError('identifying_parameters_must_be_a_list_of_names')
    return list(dict.fromkeys([*supplied, *(name for name, _ in parameters if name.casefold() == 'caseid')]))



# Decode possible public representations for matching but retain offsets into the
# original string so masking does not rewrite unrelated HTML, JSON or Unicode.
SPELLED = re.compile(r'(?:%[0-9a-fA-F]{2})+|&(?:amp;)*(?:#\d+|#[xX][0-9a-fA-F]+|[A-Za-z]+);|\\u[0-9a-fA-F]{4}')


def normalized_spelling(text):
    chars, spans = [], []
    def emit(value, start, end):
        for char in value:
            value = '-' if unicodedata.category(char) == 'Pd' or char == '−' else char.casefold()
            chars.extend(value)
            spans.extend([(start, end)] * len(value))
    offset = 0
    for match in SPELLED.finditer(text):
        for i in range(offset, match.start()):
            emit(text[i], i, i+1)
        token = match[0]
        if token.startswith('%'):
            pos = match.start()
            for char in unquote(token, errors='replace'):
                size = min(3*len(char.encode('utf-8')), match.end()-pos)
                emit(char, pos, pos+size)
                pos += size
        else:
            if token.startswith('\\u'):
                decoded = chr(int(token[2:], 16))
            else:
                token = re.sub(r'^&(?:amp;)+(?=[^;]+;$)', '&', token)
                decoded = html.unescape(token)
            emit(decoded, match.start(), match.end())
        offset = match.end()
    for i in range(offset, len(text)):
        emit(text[i], i, i+1)
    return ''.join(chars), spans


@lru_cache(maxsize=128)
def link_terms(link, named):
    parsed = urlsplit(link)
    terms = [(normalized_spelling(link)[0], 'everywhere')]
    for part in parsed.query.split('&'):
        if '=' in part:
            terms.append((normalized_spelling(part)[0], 'pair'))
    parameters = parse_qsl(parsed.query, keep_blank_values=True)
    identifying = identifying_names(parameters, list(named))
    for name, value in parameters:
        terms.append((normalized_spelling(name + '=' + value)[0], 'pair'))
        if value and name in identifying:
            term = normalized_spelling(value)[0]
            # A single digit such as 1 is often an ordinary count or HTML
            # attribute. Context identifies it in prose; a mixed ID such as
            # HH-014 remains identifiable even when embedded in another token.
            mode = 'short' if len(term) <= 2 else 'everywhere'
            terms.append((term, mode))
    return terms


def redact_link_values(text, links, identifying=None):
    reading = Reading(text)
    reading.replace(link_spans(text, links, identifying))
    return reading.text


def link_spans(text, links, identifying=None):
    if not links:
        return []
    normalized, offsets = normalized_spelling(text)
    spans = []
    for link in links:
        names = tuple(sorted((identifying or {}).get(link, ())))
        for term, mode in link_terms(link, names):
            if not term or term not in normalized:
                continue
            if mode == 'short':
                pattern = (r'(?:\b(?:case(?:\s*id)?|household(?:\s*id)?|identifier|id)'
                           r'\s*[:=#]?\s*[\"\']?)(?P<id>'+re.escape(term)+r')(?!\w)')
                for match in re.finditer(pattern, normalized):
                    a,b = match.span('id')
                    spans.append((offsets[a][0], offsets[b-1][1]))
                continue
            pattern = re.escape(term)
            if mode == 'pair':
                pattern = r'(?<!\w)' + pattern + r'(?!\w)'
            for match in re.finditer(pattern, normalized):
                a, b = match.span()
                spans.append((offsets[a][0], offsets[b-1][1]))
    out = []
    for start, stop in sorted(spans, key=lambda pair: (pair[0], -pair[1])):
        if out and start < out[-1][1]:
            out[-1] = (out[-1][0], max(stop, out[-1][1]), '[…]')
        else:
            out.append((start, stop, '[…]'))
    return out



APOSTROPHES = "'\u2018\u2019\u02bc\u00b4`"


def _bare(c):
    return ''.join(x for x in unicodedata.normalize('NFKD', c) if not unicodedata.combining(x))


# Each letter with the letters that read as it once accents are set aside, as a heading's id spells them.
SAME_LETTER = {}
for _cp in [*range(0x41, 0x5b), *range(0x61, 0x7b), *range(0xc0, 0x250), *range(0x1e00, 0x1f00)]:
    _base = _bare(chr(_cp)).casefold()
    if len(_base) == 1 and _base.isalpha():
        SAME_LETTER.setdefault(_base, set()).update({chr(_cp), chr(_cp).upper(), chr(_cp).lower()})


def _letter(c):
    """C as a pattern: the same letter in any case, with or without accents."""
    base = _bare(c).casefold()
    if c in APOSTROPHES:
        return '[%s]?' % re.escape(APOSTROPHES)  # a slug drops it, and readers type it either way
    if len(base) != 1 or base not in SAME_LETTER:
        return re.escape(c)
    return '[%s][\u0300-\u036f]*' % ''.join(sorted(SAME_LETTER[base] | {base, base.upper()}))


def words(value):
    """VALUE as a pattern, its words parted by any white space: a reader sees a line end as a space. Case, accents and
    the kind of apostrophe do not matter, as they do not in a heading's id."""
    value = unicodedata.normalize('NFC', UNSEEN.sub('', value))
    between = '[%s]?' % re.escape(APOSTROPHES)

    def word(part):  # an apostrophe inside a word may be written or left out, on either side
        out = []
        for before, c in zip(' ' + part, part):
            if c not in APOSTROPHES and before.isalnum() and c.isalnum():
                out.append(between)
            out.append(_letter(c))
        return ''.join(out)
    return r'\s+'.join(word(part) for part in value.split())



if __name__ == '__main__':
    sys.exit(main())

