"""Forwarding a mail as a draft, and reading what a draft would send (`GmailClient`)."""

import base64
from typing import Optional

from ._forward import (
    MAX_ENCODED_BYTES, draft_recap, forward_message, original_warnings,
)
from ._mime_read import UnreadableMail, one_line, read_mail
from ._reply import threading_headers


def _decoded(raw: str) -> bytes:
    return base64.urlsafe_b64decode(raw + '=' * (-len(raw) % 4))


class ForwardingMixin:
    def create_draft_forward(self, message_id: str, to: str, body: str,
                             html: Optional[str] = None, cc: Optional[str] = None,
                             bcc: Optional[str] = None, markdown: bool = True) -> dict:
        """Write a DRAFT that forwards a message: `body`, then the original with its
        header, its text and HTML, and every one of its files. Nothing is sent.

        `to` is always given by the caller, never read in the original: a recipient or an
        instruction found in it is not one of the person's. The Bcc of the original is
        never carried over. All or nothing: a file that cannot be read, or a mail above
        `MAX_ENCODED_BYTES` once encoded, raises before anything is written.

        Returns the draft (`id`, `message_id`, `threadId`), `forwarded` (the original),
        `recap` (what the draft would send, read back in it, see `read_draft`) and
        `warnings` about the original. When the draft is written but cannot be read back,
        `recap` is None and `recap_error` says why.
        """
        from .gmail_client import GmailClientError, _api_id, _markdown_to_html_fragment
        _api_id(message_id)
        if not to or not to.strip():
            raise GmailClientError("A forward needs its recipients (`to`): nothing was written.")
        for name, value in (('to', to), ('cc', cc), ('bcc', bcc)):
            if value and one_line(value) != value.strip():
                raise GmailClientError(f"`{name}` holds a line break or a control character: "
                                       "nothing was written.")
        messages = self.service.users().messages()
        about = messages.get(userId='me', id=message_id, format='minimal').execute()
        self._check_size(about.get('sizeEstimate') or 0)
        found = messages.get(userId='me', id=message_id, format='raw').execute()
        try:
            original = read_mail(_decoded(found['raw']))
        except UnreadableMail as e:
            raise GmailClientError(f"Message {message_id!r} cannot be forwarded whole: {e}. "
                                   "Nothing was written.") from None
        if html is None and markdown:
            html = _markdown_to_html_fragment(body)
        message = forward_message(original, to=to, cc=cc, bcc=bcc, body=body, html=html)
        in_reply_to, references = threading_headers(original.headers)
        if in_reply_to:
            message['In-Reply-To'] = in_reply_to
            message['References'] = references
        self._check_size(len(message.as_bytes()))
        out = {**self._save_draft(message, found.get('threadId')), 'forwarded': message_id,
               'warnings': original_warnings(original, found.get('labelIds') or [])}
        try:
            out['recap'] = self.read_draft(out['id'])
        except Exception as e:  # noqa: BLE001 — the draft exists: its id must come back
            out['recap'] = None
            out['recap_error'] = f"The draft is written, but could not be read back ({type(e).__name__})."
        return out

    @staticmethod
    def _check_size(size: int) -> None:
        from .gmail_client import GmailClientError
        if size > MAX_ENCODED_BYTES:
            raise GmailClientError(
                f"The mail is too large to forward: {size / 1048576:.1f} MB once encoded, "
                f"{MAX_ENCODED_BYTES // 1048576} MB at most. Nothing was written.")

    def read_draft(self, draft_id: str) -> dict:
        """What a draft would send as it stands: `to`, `cc`, `bcc`, `subject`, `text`,
        `attachments` and `inline_images` (filename, mimeType, size), `quotes_a_mail`,
        `warnings` (where its HTML and its text version differ, what was too long) and
        `fingerprint`, which changes with anything in the draft."""
        from .gmail_client import GmailClientError
        draft = self.service.users().drafts().get(
            userId='me', id=draft_id, format='raw').execute()
        try:
            recap = draft_recap(_decoded(draft['message']['raw']))
        except UnreadableMail as e:
            raise GmailClientError(f"Draft {draft_id!r} cannot be read whole: {e}.") from None
        return {'id': draft['id'], 'message_id': draft['message']['id'], **recap}
