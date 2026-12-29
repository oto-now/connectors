"""The headers a connector's configuration never sets: they route the request or frame it.

THE one judgement of a header name, for whatever a person or an agent configures: the header that carries a key, the
constant headers of a definition, the headers given at a call. A host imports it instead of keeping its own list. The
TypeScript twin is `ts/src/custom-api/headers.ts`; the names both must judge alike are the `header_names` of
`connectors/_cases/custom_api.yaml`.

Pure: no import, no I/O.
"""

from __future__ import annotations

#: Where the request goes, or who relays it.
_ROUTING = frozenset(
    {
        "host",
        "x-host",
        "forwarded",
        "x-forwarded",
        "via",
        "x-real-ip",
        "x-rewrite-url",
        "x-http-method",
        "x-http-method-override",
        "x-method-override",
    }
)
_ROUTING_FAMILIES = ("x-forwarded-", "x-original-", "proxy-", ":")
#: How the request is framed: the HTTP library writes those itself.
_FRAMING = frozenset(
    {"transfer-encoding", "content-length", "connection", "keep-alive", "te", "trailer", "upgrade"}
)


def reserved_header(name: str) -> bool:
    """True for a header that routes or frames the request, whatever its case, `_` read as `-` (as servers do).
    `Cookie` is not one: an API may expect its key there."""
    low = name.strip().lower().replace("_", "-")
    return low in _ROUTING or low in _FRAMING or low.startswith(_ROUTING_FAMILIES)
