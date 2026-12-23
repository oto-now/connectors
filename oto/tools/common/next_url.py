"""Following the pagination address an API returned, with the account's key: on the host of that API only.

An address that comes back through the caller (`next`, `next_url`) is not trusted: it is judged as `requests` will send
it, against the configured address, and a redirect is not followed, since its target would not have been judged.
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit

import requests


def get_next(session: requests.Session, next_url: str, *, base_url: str, timeout, name: str = "next_url",
             path: re.Pattern | None = None) -> requests.Response:
    """GET `next_url` through `session`. Raises `ValueError` when it leaves the scheme and host of `base_url`, when its
    path is not entirely `path` (when given), or when the answer is a redirect; any other answer is returned as is, its
    status for the caller to judge."""
    sent, base = (requests.Request("GET", url).prepare().url for url in (next_url, base_url))
    target, expected = urlsplit(sent), urlsplit(base)
    if (target.scheme, target.netloc) != (expected.scheme, expected.netloc):
        raise ValueError(f"`{name}` points outside the configured host ({expected.netloc}) — not followed.")
    if path is not None and not path.fullmatch(target.path):
        raise ValueError(f"`{name}` is not the address of a next page — not followed.")
    resp = session.get(sent, timeout=timeout, allow_redirects=False)
    if 300 <= resp.status_code < 400:
        raise ValueError(f"`{name}` redirects (HTTP {resp.status_code}) — not followed: the target of a redirect "
                         "is no longer the one that was validated.")
    return resp
