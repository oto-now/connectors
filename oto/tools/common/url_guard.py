"""SSRF guard for an address the library does not choose (a base URL supplied by
an account administrator, a link read from a third party's answer).

`assert_public_https_url` accepts only an `https://` URL without credentials
whose host resolves, for every address returned, to a public IP. It is meant to
be called before **each** outgoing request (not only at construction), so a
host whose DNS changes later is still caught. Redirects must be disabled by the
caller (`allow_redirects=False`) and a 3xx turned into an error with
`refuse_redirect`.

The check alone resolves the host separately from the connection. The pinned
transport closes that gap: `pinned_session()` is a `requests.Session` whose
every connection resolves the host ONCE, checks all the addresses obtained
(`non_public`), then opens the socket to one of those literal addresses. The
connection keeps the original host name, so certificate verification, SNI and
the `Host` header are those of the name: only the address is pinned, never the
identity. The session reads nothing from the environment (`trust_env=False`: no
proxy variable, no `.netrc`), refuses an explicit proxy (behind a proxy, the
proxy resolves the host and the pin sees nothing) and never follows a redirect:
a 3xx is returned to the caller as is. A refused address raises `ValueError`,
which neither urllib3 nor requests catches. It is the default transport of the
clients that fetch such an address without a session from their consumer; a
session supplied by the consumer is used as given.
"""
from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit

import requests
from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool
from urllib3.exceptions import ConnectTimeoutError, NewConnectionError
from urllib3.util import connection as _connection

from .errors import UpstreamHTTPError


def non_public(ip: ipaddress._BaseAddress) -> bool:
    """An address a request never goes to: private, loopback, link-local, reserved, multicast, unspecified or not
    global (an IPv4-mapped IPv6 address judged as its IPv4). Also read without DNS by the Custom API profile
    (`oto.connectors.custom_api`), on a host written as an address."""
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
            or ip.is_multicast or ip.is_unspecified or not ip.is_global)


def assert_public_https_url(url: str) -> None:
    """Raise `ValueError` unless `url` is a credential-free https URL whose host
    resolves only to public addresses."""
    parts = urlsplit(url or "")
    if parts.scheme != "https" or not parts.hostname:
        raise ValueError(f"https URL required — received {url!r}.")
    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        raise ValueError("URL must not carry credentials (user:pass@).")
    public_addresses(parts.hostname, parts.port or 443)


def public_addresses(host: str, port: int) -> list[str]:
    """The addresses `host` resolves to, resolved once, IPv4 first then in a stable order; `ValueError` when it does
    not resolve or when any of them is not public (`non_public`)."""
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, ValueError, UnicodeError) as exc:
        raise ValueError(f"host {host!r} does not resolve ({exc}).") from exc
    if not infos:
        raise ValueError(f"host {host!r} does not resolve.")
    addresses = {info[4][0].split("%", 1)[0] for info in infos}  # strip an IPv6 zone id
    for address in addresses:
        if non_public(ipaddress.ip_address(address)):
            raise ValueError(f"host {host!r} resolves to a non-public address; refused.")
    return sorted(addresses, key=lambda a: (":" in a, a))


def refuse_redirect(resp, *, service: str) -> None:
    """Turn a 3xx answer into a clear error (redirects are never followed)."""
    if 300 <= resp.status_code < 400:
        raise UpstreamHTTPError(
            502, {"error": f"upstream answered a redirect (HTTP {resp.status_code}); "
                           "redirects are not followed"}, service=service)


# --- Pinned transport ------------------------------------------------------------------------------------------------


def _open(address: str, port: int, timeout, source_address, socket_options) -> socket.socket:
    """The socket to a LITERAL address (no resolution left)."""
    return _connection.create_connection((address, port), timeout, source_address=source_address,
                                         socket_options=socket_options)


class _Pinned:
    """urllib3 connection mixin: `_new_conn` resolves the host once, checks every address, and connects to one of
    them. `host` is left untouched: TLS (certificate, SNI) and `Host` stay those of the original name."""

    def _new_conn(self) -> socket.socket:
        addresses = public_addresses(self._dns_host, self.port)
        last: Exception = NewConnectionError(self, f"no address to connect to for {self.host}")
        for address in addresses:
            try:
                return _open(address, self.port, self.timeout, self.source_address, self.socket_options)
            except socket.timeout as e:
                last = ConnectTimeoutError(self, f"Connection to {self.host} timed out. "
                                                 f"(connect timeout={self.timeout})")
                last.__cause__ = e
            except OSError as e:
                last = NewConnectionError(self, f"Failed to establish a new connection: {e}")
                last.__cause__ = e
        raise last


class _PinnedHTTPConnection(_Pinned, HTTPConnection):
    pass


class _PinnedHTTPSConnection(_Pinned, HTTPSConnection):
    pass


class _PinnedHTTPPool(HTTPConnectionPool):
    ConnectionCls = _PinnedHTTPConnection


class _PinnedHTTPSPool(HTTPSConnectionPool):
    ConnectionCls = _PinnedHTTPSConnection


class PinnedAdapter(HTTPAdapter):
    """The `requests` adapter whose connections are pinned to the checked addresses; a proxy is refused."""

    def init_poolmanager(self, *args, **kwargs):
        super().init_poolmanager(*args, **kwargs)
        self.poolmanager.pool_classes_by_scheme = {"http": _PinnedHTTPPool, "https": _PinnedHTTPSPool}

    def proxy_manager_for(self, proxy, **proxy_kwargs):
        raise ValueError("a proxy is refused on a pinned session: behind a proxy, the address joined is not checked.")


class _NoRedirectSession(requests.Session):
    """A session that never follows a redirect, even under `allow_redirects=True`: a 3xx is the answer."""

    def get_redirect_target(self, resp):
        return None


def pinned_session() -> requests.Session:
    """A new `requests.Session` on the pinned transport (`PinnedAdapter`, for https:// and http://), reading nothing
    from the environment (`trust_env=False`) and following no redirect."""
    session = _NoRedirectSession()
    session.trust_env = False
    adapter = PinnedAdapter()
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session
