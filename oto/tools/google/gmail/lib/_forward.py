"""Composing the mail that forwards another one, and saying what a draft would send.

Pure functions: `GmailClient` reads and writes, these decide. Nothing here takes a
recipient, or anything to do, from the mail that is forwarded: it is data.
"""

import hashlib
import re
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email import encoders
from html import escape
from typing import Optional

from ._mime_read import (
    MAX_HTML, MailContent, MailFile, as_html, differences, html_facts, one_line, quotes,
    read_mail,
)

#: The size of the whole mail once encoded, as it is sent: files grow by a third.
MAX_ENCODED_BYTES = 25 * 1024 * 1024
#: The headers of the original that are shown. Never its Bcc.
_SHOWN = (('From', 'from'), ('Date', 'date'), ('Subject', 'subject'), ('To', 'to'), ('Cc', 'cc'))
_ALREADY = re.compile(r'\s*(fwd?|tr)\s*:', re.IGNORECASE)
_BANNER = '---------- Forwarded message ---------'
_INCOMPLETE = {'code': 'comparison_incomplete',
               'message': "The mail is too long to be read whole here: open it in Gmail to see "
                          "everything it holds."}
_LINES = 20
_TEXT = 20_000


def forward_subject(headers: dict) -> str:
    subject = one_line(headers.get('subject'))
    return subject if _ALREADY.match(subject) else f'Fwd: {subject}'.strip()


def forward_message(original: MailContent, *, to: str, cc: Optional[str], bcc: Optional[str],
                    body: str, html: Optional[str]):
    """The MIME message: the introduction, the header of the original, its body, its files."""
    head = [(name, one_line(original.headers.get(key))) for name, key in _SHOWN]
    head = [(name, value) for name, value in head if value]
    was_text = original.text
    if was_text is None:
        was_text = html_facts(original.html).text if original.html else ''
    text = '\n'.join([body, '', _BANNER, *(f'{n}: {v}' for n, v in head), '', was_text])

    root = content = MIMEMultipart('alternative')
    content.attach(MIMEText(text, 'plain', 'utf-8'))
    was_html = original.html if original.html is not None else as_html(original.text or '')
    block = ''.join(f'{escape(n)}: {escape(v)}<br>' for n, v in head)
    page = MIMEText(f'{html if html is not None else as_html(body)}<br>'
                    f'<div class="gmail_quote"><div>{_BANNER}<br>{block}</div><br>{was_html}</div>',
                    'html', 'utf-8')
    shown = original.shown()
    if shown:
        related = MIMEMultipart('related')
        related.attach(page)
        for image in shown:
            related.attach(_part(image, 'inline'))
        page = related
    content.attach(page)
    attached = original.attached()
    if attached:
        root = MIMEMultipart('mixed')
        root.attach(content)
        for one in attached:
            root.attach(_part(one, 'attachment'))
    root['To'] = to
    root['Subject'] = forward_subject(original.headers)
    if cc:
        root['Cc'] = cc
    if bcc:
        root['Bcc'] = bcc
    return root


def _part(file: MailFile, disposition: str) -> MIMEBase:
    # A mail attached to a mail cannot be base64-encoded under its own type (RFC 2046 §5.2.1).
    kind = 'application/octet-stream' if file.type.startswith('message/') else file.type
    part = MIMEBase(*kind.split('/', 1))
    part.set_payload(file.data)
    encoders.encode_base64(part)
    part.add_header('Content-Disposition', disposition, filename=file.name)
    if disposition == 'inline':
        part.add_header('Content-ID', f'<{file.cid}>')
    return part


def original_warnings(original: MailContent, labels: list[str]) -> list[dict]:
    """What the person should know of the mail that is forwarded."""
    out = []
    if 'SPAM' in labels:
        out.append({'code': 'from_spam', 'message': "The original is in the spam folder."})
    if original.replaced:
        out.append({'code': 'characters_replaced',
                    'message': "Some characters of the original could not be read: they are "
                               "replaced in the draft."})
    if original.html is None:
        return out
    facts = html_facts(original.html)
    if facts.remote_content:
        out.append({'code': 'remote_content', 'count': facts.remote_content,
                    'message': "The original loads images or styles from the web: they can tell "
                               "their owner who opens the mail."})
    if original.text is None:
        out.append({'code': 'no_text_version',
                    'message': "The original has no complete text version: `text` is read from "
                               "its HTML."})
    return out + version_warnings(original)


def version_warnings(content: MailContent) -> list[dict]:
    """Where the HTML and the text version of a mail say different things: a mail client
    shows one of them only."""
    if content.html is None:
        return []
    if content.text is None:
        return [_INCOMPLETE] if len(content.html) > MAX_HTML else []
    found = differences(content.html, content.text)
    out = []
    for code, lines, message in (
            ('text_only_in_html', found.only_in_html,
             "The HTML holds text the text version does not. It may be hidden on screen, and "
             "leaves with the mail."),
            ('text_only_in_text_version', found.only_in_text,
             "The text version holds text the HTML does not. Some mail clients show it, and "
             "it leaves with the mail.")):
        if lines:
            out.append({'code': code, 'count': len(lines),
                        'lines': [line[:200] for line in lines[:_LINES]], 'message': message})
    return out + [_INCOMPLETE] if found.incomplete else out


def draft_recap(raw: bytes) -> dict:
    """What a draft would send, read in the draft itself. `text` comes from the HTML when
    there is one, `warnings` say where the text version differs. Every recipient line
    counts, a repeated one too. `fingerprint` changes with anything that
    leaves: recipients, subject, body, content of each file."""
    content = read_mail(raw)
    text = html_facts(content.html).text if content.html is not None else (content.text or '')
    out = {name: content.headers.get(name, '') for name in ('to', 'cc', 'bcc', 'subject')}
    out.update(text=text[:_TEXT], attachments=[f.named() for f in content.attached()],
               inline_images=[f.named() for f in content.shown()], quotes_a_mail=quotes(content),
               warnings=version_warnings(content),
               fingerprint=hashlib.sha256(raw).hexdigest())
    if len(text) > _TEXT:
        out['text_truncated'] = len(text) - _TEXT
    return out
