"""The host of a `url` setting that declares one (`settings[].host`, docs/conception/compte.md): which addresses the setting
admits, and whether an address given later is on the same host. One copy, for the engine and the common cases
(`connectors/_cases/setting_host.yaml`).
"""
from __future__ import annotations

import re

SCHEME = "https://"
#: What a host holds here: lowercase ASCII, whatever the pattern says. Neither credentials, port, path nor a trailing dot.
HOST_CHARACTERS = re.compile(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+")


def setting_host_problem(pattern: str, value: str) -> str | None:
    """Why `value` is refused, or `None`: `https://` and a host the pattern matches whole. The value is never in the message."""
    if not value.startswith(SCHEME):
        return "must start with https://"
    host = value[len(SCHEME):]
    if HOST_CHARACTERS.fullmatch(host) is None:
        return "must be https:// and a host in lowercase ASCII, without credentials, port, path, query, fragment nor trailing slash"
    if re.fullmatch(pattern, host) is None:
        return f"must be on a host that matches {pattern}"
    return None


def same_host(login: str, given: object) -> bool:
    """Whether `given`, an address of a token response, is the login address: the same text, at most one trailing slash apart."""
    return isinstance(given, str) and given in (login, login + "/")
