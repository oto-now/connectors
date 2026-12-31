"""What a raw mail holds: its text, its HTML and its files, none left out in silence.

Pure functions over the bytes Gmail returns (`format=raw`). Used to forward a mail and to
say what a draft carries. A part that cannot be read raises `UnreadableMail`: the caller
writes nothing rather than an incomplete mail.
"""

import re
from dataclasses import dataclass, field
from email import errors, message_from_bytes, policy
from email.message import Message
from html import escape
from html.parser import HTMLParser
from typing import Optional

_CONTROL = re.compile(r"[\x00-\x1f\x7f]+")
_TYPE = re.compile(r"[a-z0-9!#$&^_.+-]+/[a-z0-9!#$&^_.+-]+")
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

    def shown(self) -> list[MailFile]:
        """The images the HTML shows, by Content-ID."""
        html = self.html or ''
        return [f for f in self.files if f.cid and f'cid:{f.cid}'.lower() in html.lower()]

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
            headers.setdefault(name.lower(), one_line(value))
    except Exception as e:  # noqa: BLE001 — the header parser raises of any kind on broken input
        raise UnreadableMail(f"its headers cannot be read ({type(e).__name__})") from None
    text, html, files = _read(message)
    return MailContent(headers, text, html, files)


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


def _body(part: Message) -> str:
    charset = part.get_content_charset() or 'utf-8'
    try:
        return _data(part).decode(charset, errors='replace')
    except LookupError:
        raise UnreadableMail(f"unknown character set {charset!r}") from None


def _file(part: Message) -> MailFile:
    kind = part.get_content_type()
    if kind == 'message/rfc822':
        inner = part.get_payload(0)
        data = inner.as_bytes(policy=policy.compat32)
        name = part.get_filename() or f"{one_line(inner.get('Subject')) or 'message'}.eml"
    else:
        data, name = _data(part), part.get_filename()
    cid = one_line(part.get('Content-ID')).strip('<>') or None
    return MailFile(one_line(name) or 'attachment',
                    kind if _TYPE.fullmatch(kind) else 'application/octet-stream', data, cid)


def _read(part: Message) -> tuple[Optional[str], Optional[str], list[MailFile]]:
    """`(text, html, files)` of a part and everything under it."""
    kind = part.get_content_type()
    if kind == 'message/rfc822' or not part.is_multipart():
        _refuse_lost(part)
        named = part.get_filename() or part.get_content_disposition() == 'attachment'
        if named or kind not in ('text/plain', 'text/html'):
            return None, None, [_file(part)]
        body = _body(part)
        return (body, None, []) if kind == 'text/plain' else (None, body, [])
    _refuse_lost(part)
    children = [_read(child) for child in part.iter_parts()]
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
    _SKIPPED = {'style', 'script', 'title', 'head'}
    _BREAKS = {'br', 'p', 'div', 'tr', 'li', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'table',
               'blockquote', 'hr', 'pre', 'ul', 'ol'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.chunks: list[str] = []
        self.remote = 0
        self.quoted = False
        self._in: list[str] = []

    def handle_starttag(self, tag, attrs):
        values = {k: v or '' for k, v in attrs}
        for name in ('src', 'background', 'srcset', 'poster'):
            self.remote += bool(re.match(r'\s*(https?:)?//', values.get(name, ''), re.I))
        self.remote += len(_REMOTE_CSS.findall(values.get('style', '')))
        if tag == 'link' and re.match(r'\s*(https?:)?//', values.get('href', ''), re.I):
            self.remote += 1
        if tag == 'blockquote' or 'gmail_quote' in values.get('class', ''):
            self.quoted = True
        if tag == 'body':
            self._in.clear()
        elif tag in self._SKIPPED:
            self._in.append(tag)
        if tag in self._BREAKS:
            self.chunks.append('\n')

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if self._in and self._in[-1] == tag:
            self._in.pop()

    def handle_endtag(self, tag):
        if tag in self._in:
            while self._in.pop() != tag:
                pass
        if tag in self._BREAKS:
            self.chunks.append('\n')

    def handle_data(self, data):
        if 'style' in self._in:
            self.remote += len(_REMOTE_CSS.findall(data))
        if not self._in:
            self.chunks.append(data)


_REMOTE_CSS = re.compile(r'url\(\s*["\']?\s*(?:https?:)?//', re.I)


@dataclass
class HtmlFacts:
    text: str
    remote_content: int
    quoted: bool


def html_facts(html: str) -> HtmlFacts:
    """The text of an HTML body, hidden text included, how many remote images or styles it
    loads, and whether it quotes an earlier mail."""
    parser = _Text()
    parser.feed(html)
    parser.close()
    lines = (re.sub(r'[ \t\r\f\v\xa0]+', ' ', line).strip()
             for line in ''.join(parser.chunks).split('\n'))
    text = re.sub(r'\n{3,}', '\n\n', '\n'.join(lines)).strip()
    return HtmlFacts(text, parser.remote, parser.quoted)


def _letters(text: str) -> str:
    return re.sub(r'[\W_]+', '', text, flags=re.UNICODE).casefold()


def only_in_html(html: str, text: str) -> list[str]:
    """The lines of the HTML that the text version does not hold."""
    known = _letters(text)
    return [line for line in html_facts(html).text.split('\n')
            if _letters(line) and _letters(line) not in known]


def quotes(content: MailContent) -> bool:
    """The mail holds the text of an earlier one."""
    if content.html and html_facts(content.html).quoted:
        return True
    return bool(re.search(r'^\s*(>|-{4,} ?(Forwarded|Original) )', content.text or '', re.M))
