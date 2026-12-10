"""Twilio webhook signature (`X-Twilio-Signature`).

Twilio signs every webhook it sends with HMAC-SHA1, keyed by the auth token of
the account that owns the resource, over the full URL it called followed by
each POST parameter, sorted by name, as `name` + `value` with no separator.
The digest is base64-encoded. A parameter sent several times contributes each
of its distinct values, sorted, under its name (as Twilio's own helper does),
so the order in which a framework hands them over does not matter.

Reference: https://www.twilio.com/docs/usage/webhooks/webhooks-security
"""
from __future__ import annotations

import base64
import hashlib
import hmac
from typing import Iterable, Mapping, Sequence, Tuple, Union

Params = Union[Mapping[str, Union[str, Sequence[str]]], Iterable[Tuple[str, str]]]


def _pairs(params: Params) -> list[tuple[str, str]]:
    if isinstance(params, Mapping):
        out: list[tuple[str, str]] = []
        for key, value in params.items():
            if isinstance(value, (list, tuple)):
                out.extend((key, str(v)) for v in value)
            else:
                out.append((key, "" if value is None else str(value)))
        return out
    return [(str(k), "" if v is None else str(v)) for k, v in params]


def expected_signature(auth_token: str, url: str, params: Params = ()) -> str:
    """The signature Twilio would send for this URL and these POST parameters.

    `url` is the exact URL Twilio called, scheme, host, path and query included.
    For a GET webhook, pass no parameters: the query is already in the URL.
    """
    if not auth_token:
        raise ValueError("auth_token is required to compute a Twilio signature.")
    values: dict[str, set[str]] = {}
    for key, value in _pairs(params):
        values.setdefault(key, set()).add(value)
    payload = url + "".join(key + value for key in sorted(values) for value in sorted(values[key]))
    digest = hmac.new(auth_token.encode("utf-8"), payload.encode("utf-8"), hashlib.sha1).digest()
    return base64.b64encode(digest).decode("ascii")


def valid_signature(auth_token: str, url: str, params: Params, signature: str) -> bool:
    """True when `signature` (the `X-Twilio-Signature` header) matches.

    Constant-time comparison of bytes. A missing header or token, or a header
    that is not ASCII (a base64 digest always is), is never valid.
    """
    if not signature or not auth_token:
        return False
    try:
        given = signature.strip().encode("ascii")
    except UnicodeEncodeError:
        return False
    return hmac.compare_digest(expected_signature(auth_token, url, params).encode("ascii"), given)
