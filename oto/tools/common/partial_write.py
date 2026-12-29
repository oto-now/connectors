"""A call that writes several times, stopped after something was written.

What is written stays written. The bare error of the request that failed would lose it: the
caller, told of the failure alone, calls again and writes twice. `PartialWriteError` says
what is done and what to do instead of calling again; the error that stopped the call is its
`__cause__`.

As long as nothing is written, a client lets the error through as it is.
"""
from __future__ import annotations

import re
from typing import Any, Union

import requests


def outcome_unknown(error: BaseException) -> bool:
    """Could the write that raised `error` have been carried out all the same?

    No for a refusal (4xx but 408, whatever attribute carries it) and for a connection never
    made. Yes for anything else: a lost connection, a read timeout, a 408, a 5xx, an
    unreadable answer."""
    if isinstance(error, requests.ConnectTimeout) or isinstance(
            error.__cause__, requests.ConnectTimeout):  # as is, or renamed by a client
        return False
    status: Any = getattr(error, "status_code", None) or getattr(error, "status", None)
    if status is None:  # requests' HTTPError, googleapiclient's HttpError
        answer = getattr(error, "response", None)
        if answer is None:
            answer = getattr(error, "resp", None)
        status = getattr(answer, "status_code", None) or getattr(answer, "status", None)
    try:
        return int(status) == 408 or not 400 <= int(status) < 500
    except (TypeError, ValueError):
        return True


_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,99}\Z")
#: A long base64 identifier (an Outlook message): a capital and a digit tell it from words.
_LONG_ID = re.compile(r"(?=[^A-Z]*[A-Z])(?=[^0-9]*[0-9])[A-Za-z0-9+/_-]{40,512}={0,2}\Z")
#: Stands for a value that is neither a number nor an identifier.
WITHHELD = "(not shown)"


def _plain(value: Any) -> Any:
    """`value` when it is a number or an identifier (or a list of them), else `WITHHELD`."""
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, int) or (
            isinstance(value, str) and (_ID.match(value) or _LONG_ID.match(value))):
        return value
    return WITHHELD


class PartialWriteError(RuntimeError):
    """Some of the writes of a call are done, and one failed.

    - `done`: what is written, by name (`{"page_id": …}`): ids and counts;
    - `unconfirmed`: the write that failed may be done too, no answer said otherwise;
    - `status`: 409, so that no consumer takes it for a call to make again as it is.

    The message can be shown as it is: `text` is written in the client's code, and its
    `{names}` are filled from `done` and `also`, numbers and identifiers only. Anything else
    (a title, the provider's words) is replaced by `WITHHELD`, in `done` too.
    `tests/test_partial_write.py` holds `text` to be a literal wherever it is raised.
    """

    status = 409

    def __init__(self, text: str, *, done: dict, unconfirmed: bool,
                 also: Union[dict, None] = None):
        self.done = {name: _plain(value) for name, value in done.items()}
        shown = {**self.done, **{name: _plain(value) for name, value in (also or {}).items()}}
        super().__init__(text.format(**{
            name: ", ".join(map(str, value)) if isinstance(value, list) else value
            for name, value in shown.items()}))
        self.unconfirmed = unconfirmed
