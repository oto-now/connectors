"""Reading a file under a limit: `max_bytes`, common to every client that returns bytes.

`max_bytes=None` leaves a client as it was. With a limit, a file above it raises
`FileTooLarge`: before anything is read when its size is announced, otherwise as soon as
the read goes beyond the limit.

`load_bounded` fills a `requests` answer sent with `stream=True`, so that a client reads
`.content`, `.json()` and `.text` as usual. The body of a refusal (status >= 400) is not a
file: it is cut at `_ERROR_BODY_MAX`, and the client reports the refusal itself.
"""
from __future__ import annotations

import io
from typing import Any, Optional

_CHUNK = 64 * 1024
_ERROR_BODY_MAX = 64 * 1024
_JSON_AROUND = 1024 * 1024


class FileTooLarge(ValueError):
    """A file above the `max_bytes` its reader accepts. `size` is the size announced, or
    `None` when the content was cut off while read; `link` opens the file at its service,
    when known."""

    def __init__(self, name: str, max_bytes: int, *, size: Optional[int] = None,
                 link: Optional[str] = None):
        self.name = name
        self.max_bytes = max_bytes
        self.size = size
        self.link = link
        super().__init__(self._text())

    def _text(self, noun: str = "file") -> str:
        found = f"is {self.size} bytes" if self.size is not None else "goes beyond it"
        return f"{noun} {self.name!r} {found}: the limit is {self.max_bytes} bytes"


def check_max_bytes(max_bytes: Optional[int]) -> None:
    """Refuse a limit that is not a positive integer; `None` is no limit."""
    if max_bytes is not None and (isinstance(max_bytes, bool) or not isinstance(max_bytes, int)
                                  or max_bytes < 1):
        raise ValueError("max_bytes must be a positive integer")


def base64_json_limit(max_bytes: int) -> int:
    """The largest JSON answer that can carry a file of `max_bytes` in base64."""
    return 4 * -(-max_bytes // 3) + _JSON_AROUND


def read_bounded(resp: Any, name: str, max_bytes: int, *, limit: Optional[int] = None,
                 error: type[FileTooLarge] = FileTooLarge) -> bytes:
    """The body of a streamed answer, refused beyond `limit` (`max_bytes` by default; more
    when the file is wrapped in something larger)."""
    limit = max_bytes if limit is None else limit
    declared = resp.headers.get("Content-Length")
    if declared and declared.isdigit() and int(declared) > limit:
        # Compressed, or wrapped in JSON, the length announced is not the file's.
        exact = limit == max_bytes and not resp.headers.get("Content-Encoding")
        raise error(name, max_bytes, size=int(declared) if exact else None)
    read = io.BytesIO()
    for chunk in resp.iter_content(_CHUNK):
        read.write(chunk)
        if read.tell() > limit:
            raise error(name, max_bytes)
    return read.getvalue()  # shares the buffer: the file is not held twice


def load_bounded(resp: Any, name: str, max_bytes: Optional[int], *,
                 limit: Optional[int] = None) -> None:
    """Fill `resp`, sent with `stream=True`, under the limit; nothing to do without one."""
    if max_bytes is None:
        return
    try:
        if resp.status_code >= 400:
            body = next(resp.iter_content(_ERROR_BODY_MAX), b"")
        else:
            body = read_bounded(resp, name, max_bytes, limit=limit)
    finally:
        resp.close()
    resp._content = body
    resp._content_consumed = True
