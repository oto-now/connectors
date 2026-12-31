"""What a raw mail holds: its text, its HTML and its files, none left out in silence.

Pure functions over the bytes Gmail returns (`format=raw`). Used to forward a mail and to
say what a draft carries. A part that cannot be read raises `UnreadableMail`: the caller
writes nothing rather than an incomplete mail.
"""

import base64
import re
from dataclasses import dataclass, field
from email import errors, message_from_bytes, policy
from email.message import Message
from html import escape
from html.parser import HTMLParser
from typing import Optional
from urllib.parse import unquote

_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]+")
_TYPE = re.compile(r"[a-z0-9!#$&^_.+-]+/[a-z0-9!#$&^_.+-]+")
_CID = re.compile(r"cid:([^\s\"'<>)]+)", re.I)
#: The headers that name who receives: every line of them counts, a second one too.
_ALL_LINES = ('to', 'cc', 'bcc', 'subject')
#: What the parser reports when a part did not give its content.
_LOST = (errors.InvalidBase64LengthDefect, errors.NoBoundaryInMultipartDefect,
         errors.StartBoundaryNotFoundDefect, errors.MultipartInvariantViolationDefect)


class UnreadableMail(ValueError):
    """A part of the mail could not be read."""


@dataclass
class MailFile:
    """A file of a mail: an attachment, or an image its HTML shows (`cid`)."""
    name: str
    type: str
    data: bytes
    cid: Optional[str] = None

    def named(self) -> dict:
        return {'filename': self.name, 'mimeType': self.type, 'size': len(self.data)}


@dataclass
class MailContent:
    headers: dict
    text: Optional[str] = None
    html: Optional[str] = None
    files: list[MailFile] = field(default_factory=list)
    #: Characters its declared set does not hold were replaced in the text.
    replaced: bool = False

    def shown(self) -> list[MailFile]:
        """The images the HTML shows, by Content-ID."""
        cids = {unquote(c).lower() for c in _CID.findall(self.html or '')}
        return [f for f in self.files if f.cid and unquote(f.cid).lower() in cids]

    def attached(self) -> list[MailFile]:
        shown = {id(f) for f in self.shown()}
        return [f for f in self.files if id(f) not in shown]


def one_line(value: object) -> str:
    """A header value or a file name on one line, without control characters."""
    return _CONTROL.sub(' ', str(value or '')).strip()


def read_mail(raw: bytes) -> MailContent:
    message = message_from_bytes(raw, policy=policy.default)
    headers = {}
    try:
        for name, value in message.items():
            key, value = name.lower(), one_line(value)
            if key in _ALL_LINES and headers.get(key):
                headers[key] += f', {value}' if value else ''
            else:
                headers.setdefault(key, value)
    except Exception as e:  # noqa: BLE001 — the header parser raises of any kind on broken input
        raise UnreadableMail(f"its headers cannot be read ({type(e).__name__})") from None
    replaced: list[str] = []
    text, html, files = _read(message, replaced)
    return MailContent(headers, text, html, files, bool(replaced))


def _refuse_lost(part: Message) -> None:
    lost = next((d for d in part.defects if isinstance(d, _LOST)), None)
    if lost is not None:
        raise UnreadableMail(f"a part of the mail ({part.get_content_type()}) cannot be read "
                             f"({type(lost).__name__})")


def _data(part: Message) -> bytes:
    data = part.get_payload(decode=True)
    _refuse_lost(part)
    if data is None:
        raise UnreadableMail(f"a part of the mail ({part.get_content_type()}) has no content")
    return data


def _body(part: Message, replaced: list[str]) -> str:
    charset = part.get_content_charset() or 'utf-8'
    data = _data(part)
    try:
        return data.decode(charset)
    except UnicodeDecodeError:
        replaced.append(charset)
        return data.decode(charset, errors='replace')
    except LookupError:
        raise UnreadableMail(f"unknown character set {charset!r}") from None


def _message_data(part: Message) -> bytes:
    """What a `message/*` part holds (a mail, a delivery report), as it was written."""
    held = part.as_bytes(policy=policy.compat32).partition(b'\n\n')[2]
    if str(part.get('Content-Transfer-Encoding', '')).strip().lower() == 'base64':
        try:
            return base64.b64decode(b''.join(held.split()), validate=True)
        except ValueError:
            raise UnreadableMail(f"a part of the mail ({part.get_content_type()}) cannot be "
                                 "read") from None
    return held


def _file(part: Message) -> MailFile:
    kind = part.get_content_type()
    if kind.startswith('message/'):
        data, name = _message_data(part), part.get_filename()
        if not name and kind == 'message/rfc822' and part.is_multipart():
            name = f"{one_line(part.get_payload(0).get('Subject')) or 'message'}.eml"
        name = name or f"{kind.partition('/')[2]}.txt"
    else:
        data, name = _data(part), part.get_filename()
    cid = one_line(part.get('Content-ID')).strip('<>') or None
    return MailFile(one_line(name) or 'attachment',
                    kind if _TYPE.fullmatch(kind) else 'application/octet-stream', data, cid)


def _read(part: Message, replaced: list[str]) -> tuple[Optional[str], Optional[str], list[MailFile]]:
    """`(text, html, files)` of a part and everything under it."""
    kind = part.get_content_type()
    if kind.startswith('message/') or not part.is_multipart():
        _refuse_lost(part)
        named = part.get_filename() or part.get_content_disposition() == 'attachment'
        if named or kind not in ('text/plain', 'text/html'):
            return None, None, [_file(part)]
        body = _body(part, replaced)
        return (body, None, []) if kind == 'text/plain' else (None, body, [])
    _refuse_lost(part)
    children = [_read(child, replaced) for child in part.iter_parts()]
    files = [f for _, _, found in children for f in found]
    if kind == 'multipart/alternative':
        # The same content under several forms: the last of each is the richest.
        text = next((t for t, _, _ in reversed(children) if t is not None), None)
        html = next((h for _, h, _ in reversed(children) if h is not None), None)
        return text, html, files
    texts = [t for t, _, _ in children if t is not None]
    text = "\n".join(texts) if texts else None
    if not any(h is not None for _, h, _ in children):
        return text, None, files
    html = "\n".join(h if h is not None else as_html(t) for t, h, _ in children
                     if h is not None or t is not None)
    # A text version that misses a part of the HTML would hide it: none rather than half.
    whole = all(t is not None or h is None for t, h, _ in children)
    return (text if whole else None), html, files


def as_html(text: str) -> str:
    return f'<div style="white-space:pre-wrap">{escape(text)}</div>'


class _Text(HTMLParser):
    #: Not text wherever they stand. The end of a `head` is implied: nothing is skipped for it.
    _SKIPPED = ('style', 'script')
    _BREAKS = {'br', 'p', 'div', 'tr', 'li', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'table',
               'blockquote', 'hr', 'pre', 'ul', 'ol'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.chunks: list[str] = []
        self.links: set[str] = set()
        self.remote = 0
        self.quoted = False
        self._skipping: Optional[str] = None
        self._title: Optional[int] = None

    def handle_starttag(self, tag, attrs):
        values = {k: v or '' for k, v in attrs}
        for name in ('src', 'background', 'srcset', 'poster'):
            self.remote += bool(_REMOTE.match(values.get(name, '')))
        self.remote += _remote_css(values.get('style', ''))
        if tag == 'link' and _REMOTE.match(values.get('href', '')):
            self.remote += 1
        elif values.get('href'):
            self.links.add(values['href'].strip())
        if tag == 'blockquote' or 'gmail_quote' in values.get('class', ''):
            self.quoted = True
        if tag in self._SKIPPED:
            self._skipping = tag
        elif tag == 'title' and self._title is None:
            self._title = len(self.chunks)
        if tag in self._BREAKS:
            self.chunks.append('\n')

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self._skipping = None

    def handle_endtag(self, tag):
        if tag == self._skipping:
            self._skipping = None
        elif tag == 'title' and self._title is not None:
            # A title is not shown, but only once closed: an open one could hide the rest.
            del self.chunks[self._title:]
            self._title = None
        if tag in self._BREAKS:
            self.chunks.append('\n')

    def handle_data(self, data):
        if self._skipping == 'style':
            self.remote += _remote_css(data)
        elif self._skipping is None:
            self.chunks.append(data)

    def handle_comment(self, data):
        # Some versions of Outlook show what a conditional comment holds.
        if data.lstrip().lower().startswith('[if'):
            self.chunks += ['\n', re.sub(r'<[^<>]*>', ' ', data.partition('>')[2]), '\n']


_REMOTE = re.compile(r'\s*(https?:)?//', re.I)
_REMOTE_CSS = re.compile(r'(?:url\(\s*["\']?|@import\s*["\'])\s*(?:https?:)?//', re.I)


def _remote_css(css: str) -> int:
    return len(_REMOTE_CSS.findall(css))


@dataclass
class HtmlFacts:
    text: str
    remote_content: int
    quoted: bool
    links: set


#: What is read of an HTML body, and compared between the two versions: a mail comes from
#: anyone, and must not hold the server. Beyond, the answer says that it is incomplete.
MAX_HTML = 2_000_000
_MAX_COMPARED_TEXT = 100_000
_MAX_COMPARED_LINES = 1_000


def html_facts(html: str) -> HtmlFacts:
    """The text of the first `MAX_HTML` characters of an HTML body, hidden text included,
    how many remote images or styles it loads, and whether it quotes an earlier mail."""
    parser = _Text()
    parser.feed(html[:MAX_HTML])
    parser.close()
    lines = (' '.join(line.split()) for line in ''.join(parser.chunks).split('\n'))
    text = re.sub(r'\n{3,}', '\n\n', '\n'.join(lines)).strip()
    return HtmlFacts(text, parser.remote, parser.quoted, parser.links)


@dataclass
class Differences:
    """The lines one version of the body holds and the other does not."""
    only_in_html: list[str]
    only_in_text: list[str]
    incomplete: bool


def _letters(text: str) -> str:
    return re.sub(r'[\W_]+', '', text, flags=re.UNICODE).casefold()


def _missing(lines: list[str], other: str) -> list[str]:
    same = {_letters(line) for line in other.split('\n')}
    whole = _letters(other)
    out = []
    for line in lines:
        letters = _letters(line)
        if letters and letters not in same and letters not in whole:
            out.append(line.strip())
    return out


def differences(html: str, text: str) -> Differences:
    facts = html_facts(html)
    # An address the HTML carries under its words is not a difference.
    told = re.sub(r'https?://[^\s<>()\[\]]+',
                  lambda m: '' if m[0].rstrip('.,;') in facts.links else m[0],
                  text[:_MAX_COMPARED_TEXT])
    shown = facts.text[:_MAX_COMPARED_TEXT]
    of_html, of_text = shown.split('\n'), told.split('\n')
    incomplete = (len(html) > MAX_HTML or len(facts.text) > _MAX_COMPARED_TEXT
                  or len(text) > _MAX_COMPARED_TEXT
                  or max(len(of_html), len(of_text)) > _MAX_COMPARED_LINES)
    return Differences(_missing(of_html[:_MAX_COMPARED_LINES], told),
                       _missing(of_text[:_MAX_COMPARED_LINES], shown), incomplete)


def quotes(content: MailContent) -> bool:
    """The mail holds the text of an earlier one."""
    if content.html and html_facts(content.html).quoted:
        return True
    return bool(re.search(r'^[ \t]*(>|-{4,} ?(Forwarded|Original) )', content.text or '', re.M))
