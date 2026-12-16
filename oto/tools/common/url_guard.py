"""SSRF guard for an address the library does not choose (a base URL supplied by
an account administrator, a link read from a third party's answer).

`assert_public_https_url` accepts only an `https://` URL without credentials
whose host resolves, for every address returned, to a public IP. It is meant to
be called before **each** outgoing request (not only at construction), so a
host whose DNS changes later is still caught. Redirects must be disabled by the
caller (`allow_redirects=False`) and a 3xx turned into an error with
`refuse_redirect`.

A refusal of the check names neither the host nor an address, and does not
tell a host that does not resolve from one that resolves to a non-public
address: one message (`REFUSED_HOST`), whatever the cause.

The check alone resolves the host separately from the connection. The pinned
transport closes that gap: `pinned_session()` is a `requests.Session` whose
every connection resolves the host ONCE, checks all the addresses obtained
(`non_public`), then opens the socket to one of those literal addresses. The
connection keeps the original host name, so certificate verification, SNI and
the `Host` header are those of the name: only the address is pinned, never the
identity. The session reads nothing from the environment (`trust_env=False`: no
proxy variable, no `.netrc`), refuses an explicit proxy (behind a proxy, the
proxy resolves the host and the pin sees nothing) and never follows a redirect:
a 3xx is returned to the caller as is. The adapter itself refuses a request
that is not https or whose `verify` is anything but `True` or the path of a CA
bundle, and tries at most `MAX_CONNECT_ATTEMPTS` of the checked addresses,
within one deadline for the whole connection, resolution included (each
resolution is bounded too). Every resolution, the check's included, runs in a
thread of its own: at most `MAX_RESOLUTION_THREADS` of them at once, a request
past that cap refused at once with `REFUSED_HOST` (and counted in the log, one
warning a second at most, the refusals in between grouped into the next one), at
most `MAX_RESOLUTIONS_PER_DOMAIN` of them for one registrable domain (the
per-domain sub-cap, refused alike; the public suffix list, private section
included, is the one embedded in the `publicsuffixlist` package, read without
network and refreshed when that dependency is upgraded; a new version of that
dependency is adopted only after a few days of publication, and only once its
provenance is verified), and a request for a (host, port) already being
resolved waits for that resolution, within its own timeout, instead of starting
another; an IP literal is not resolved. A refusal of the transport
raises `PinRefused`, a `ValueError` that neither urllib3 nor requests catches,
whose message names neither the host nor an address: each caller turns it into
its own refusal. A consumer's own adapter declares that it guards its
connections by the class attribute `guarded_transport = True`. The pinned
session is the default transport of the clients that fetch such an address
without a session from their consumer; a session supplied by the consumer is
used only when its adapter for the address carries that marker
(`require_guarded`), else `PinRefused`.

The per-org quota of resolutions rests on a key set by the host. The slots and domain tokens above are shared by all
the consumers of one host process; the host that serves several orgs sets the key of the org around each run of a tool
or function, by the context manager `resolution_scope`, never by a `set` of its own:

    from oto.tools.common import url_guard

    with url_guard.resolution_scope(str(org_id)):
        run_the_tool()

While a key is set (`RESOLUTION_SCOPE`), every new resolution takes one token of that key, without waiting, besides
its slot and its domain token: at most `MAX_RESOLUTIONS_PER_SCOPE` resolution threads alive at once for one key, a
resolution past that quota refused at once with `REFUSED_HOST` and counted in the same warning. The token is given
back when the resolution thread ends, like the slot and the domain token; a caller that waits for a resolution
already in flight takes none. The key is opaque to the library and never
logged; without a key, nothing changes. The key is a `ContextVar`: an asyncio task, and `asyncio.to_thread`, inherit
it; a thread started by hand (`threading.Thread`, an executor's `submit`, `loop.run_in_executor`) does not, and is
started in a copy of the context instead: `contextvars.copy_context().run(fn, *args)`.

The per-account quota of resolutions rests on a second key, optional, set by the same context manager when the host
knows the account of the person (one person may act in several orgs, each with its own quota):

    with url_guard.resolution_scope(str(org_id), account=str(account_id)):
        run_the_tool()

While an account key is set (`RESOLUTION_ACCOUNT`), every new resolution also takes one token of that account, without
waiting and under the same lock: at most `MAX_RESOLUTIONS_PER_ACCOUNT` resolution threads alive at once for one
account, whatever its orgs, past that quota refused at once with `REFUSED_HOST` and counted in the same warning, without
the key. The token is given back like the others; the account key is inherited, opaque and never logged like the
org key. A nested `resolution_scope(key)` without `account=` keeps the account in place (the quota of the account still
applies within it); `account=NO_ACCOUNT` lifts it for the block; on the way out, the account before is restored.

`resolve_bounded` is the public face of the bounded resolution, for a host whose own pinned transport judges the
addresses itself: the same bounds, no judgement of the addresses.
"""
from __future__ import annotations

import contextlib
import contextvars
import functools
import ipaddress
import logging
import math
import socket
import threading
import time
from collections.abc import Iterator
from typing import NamedTuple, NoReturn
from urllib.parse import urlsplit

import requests
from publicsuffixlist import PublicSuffixList
from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPSConnection
from urllib3.connectionpool import HTTPSConnectionPool
from urllib3.exceptions import ConnectTimeoutError, NewConnectionError
from urllib3.util import connection as _connection
from urllib3.util import parse_url

from .errors import UpstreamHTTPError

_log = logging.getLogger(__name__)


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
        raise ValueError("an https URL is required.")
    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        raise ValueError("URL must not carry credentials (user:pass@).")
    public_addresses(connection_host(url), parts.port or 443)


def connection_host(url: str) -> str:
    """The host as urllib3 connects to it (`parse_url`: IDNA, lowercase), without the brackets of an IPv6 literal: the
    host checked before the request is the one the connection resolves."""
    host = parse_url(url).host or ""
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    return host


#: The one message of a host refused by the check or by the pinned transport: it names neither the host nor an
#: address, and is the same whether the host does not resolve or resolves to a non-public address.
REFUSED_HOST = "the host does not resolve, or resolves to a non-public address; refused."

#: Seconds a connection waits, per attempt, when it carries no finite connect timeout; also the bound of the
#: resolution of the check (`public_addresses`).
DEFAULT_CONNECT_TIMEOUT = 10.0


def public_addresses(host: str, port: int) -> list[str]:
    """The addresses `host` resolves to, resolved once within `DEFAULT_CONNECT_TIMEOUT`, IPv4 first then in a stable
    order; `ValueError` (`REFUSED_HOST`) when it does not resolve in time or when any of them is not public
    (`non_public`)."""
    try:
        addresses = _resolve_within(host, port, DEFAULT_CONNECT_TIMEOUT)
    except (OSError, ValueError, UnicodeError):
        raise ValueError(REFUSED_HOST) from None
    if not addresses or _any_non_public(addresses):
        raise ValueError(REFUSED_HOST)
    return addresses


def _resolve(host: str, port: int) -> list[str]:
    """One resolution: the addresses, IPv4 first then in a stable order (an IPv6 zone id stripped)."""
    infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    return sorted({info[4][0].split("%", 1)[0] for info in infos}, key=lambda a: (":" in a, a))


#: The resolution threads alive at once, at most (`getaddrinfo` takes no timeout: a resolver that does not answer
#: leaves its thread running until the system gives up). Past this cap a resolution is refused at once, never queued.
MAX_RESOLUTION_THREADS = 256

#: The per-domain sub-cap: the resolution threads alive at once for one registrable domain (`_domain_key`), at most, so
#: that the names of one domain whose resolver does not answer cannot take every slot of `MAX_RESOLUTION_THREADS`,
#: which stays the overall safety net. Past it a resolution is refused at once too.
MAX_RESOLUTIONS_PER_DOMAIN = 8

#: The per-org quota: the resolution threads alive at once for one key set by the host (`resolution_scope`), at most,
#: so that the resolutions of one org cannot take every slot of `MAX_RESOLUTION_THREADS`. Past it a resolution is
#: refused at once too.
MAX_RESOLUTIONS_PER_SCOPE = 16

#: The per-account quota: the resolution threads alive at once for one account key (`resolution_scope(...,
#: account=...)`), at most, whatever the orgs it acts in. Twice the per-org quota: one account can still use the full
#: quota of two of its orgs at once, and it takes eight accounts at their quota to fill `MAX_RESOLUTION_THREADS`
#: (256 / 32). Past it a resolution is refused at once too.
MAX_RESOLUTIONS_PER_ACCOUNT = 32

#: The key set by the host (its org, or its run) for the resolutions made in this context; `None`: no quota. Set it
#: only through `resolution_scope`.
RESOLUTION_SCOPE: contextvars.ContextVar[str | None] = contextvars.ContextVar("url_guard_resolution_scope",
                                                                              default=None)

#: The account key set by the host for the resolutions made in this context; `None`: no per-account quota. Set it only
#: through `resolution_scope(..., account=...)`.
RESOLUTION_ACCOUNT: contextvars.ContextVar[str | None] = contextvars.ContextVar("url_guard_resolution_account",
                                                                                default=None)


def _checked_key(key, what: str) -> str:
    """`key` when it is a non-empty string; `TypeError` when it is not a string, `ValueError` when it is empty."""
    if not isinstance(key, str):
        raise TypeError(f"the {what} key is a string.")
    if not key:
        raise ValueError(f"the {what} key is not empty.")
    return key


class _NoAccount:
    """The type of `NO_ACCOUNT`, one instance only."""

    __slots__ = ()
    _instance: _NoAccount | None = None

    def __new__(cls) -> _NoAccount:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __repr__(self) -> str:
        return "url_guard.NO_ACCOUNT"


#: `resolution_scope(key, account=NO_ACCOUNT)`: no account key within the block, whatever the account in place.
NO_ACCOUNT = _NoAccount()

# The default of `account`: the argument was omitted, the account in place is kept (neither `None` nor `NO_ACCOUNT`).
_KEEP_ACCOUNT = object()


@contextlib.contextmanager
def resolution_scope(key: str, *, account: str | _NoAccount = _KEEP_ACCOUNT) -> Iterator[None]:
    """Set the key of the per-org quota (`MAX_RESOLUTIONS_PER_SCOPE`) for the resolutions made within the block, and
    the account key of the per-account quota (`MAX_RESOLUTIONS_PER_ACCOUNT`): `account` omitted, the account in place
    is kept, whatever it is, none included; `account=NO_ACCOUNT`, no account key within the block; a string, that
    account. On the way out, the previous keys are restored (`ContextVar.reset`), whatever happened. `TypeError` for a
    key that is not a string (`None` included, for `account`), `ValueError` for an empty one; both keys are checked
    before either is set."""
    _checked_key(key, "resolution scope")
    if account is _KEEP_ACCOUNT:
        account_key = RESOLUTION_ACCOUNT.get()
    elif account is NO_ACCOUNT:
        account_key = None
    else:
        account_key = _checked_key(account, "resolution account")
    token = RESOLUTION_SCOPE.set(key)
    try:
        account_token = RESOLUTION_ACCOUNT.set(account_key)
        try:
            yield
        finally:
            RESOLUTION_ACCOUNT.reset(account_token)
    finally:
        RESOLUTION_SCOPE.reset(token)


# One slot per live resolution thread: taken without waiting before the thread starts, given back by the thread itself
# when it ends (by its caller when it did not start).
_resolution_slots = threading.BoundedSemaphore(MAX_RESOLUTION_THREADS)

#: Seconds between two warnings of a refusal at a cap, at least: the refusals in between have no line of their own and
#: are counted in the next warning.
REFUSAL_LOG_INTERVAL = 1.0

# Under `_in_flight_lock`: the resolutions in flight, by (host, port); the domain tokens taken, by domain, the scope
# tokens taken, by key, and the account tokens taken, by account key (a domain or a key leaves its table when its last
# token is given back); the count of resolutions refused at any cap, the count of those refused since the last warning
# without a line of their own, and the time of that warning (`_clock`, `None` before the first). Nothing is logged and
# no thread is started under this lock.
_in_flight: dict[tuple[str, int], "_Resolution"] = {}
_domain_tokens: dict[str, int] = {}
_scope_tokens: dict[str, int] = {}
_account_tokens: dict[str, int] = {}
_in_flight_lock = threading.Lock()
_refused_at_cap = 0
_refused_unlogged = 0
_refusal_logged_at: float | None = None


@functools.cache
def _public_suffixes() -> PublicSuffixList:
    """The public suffix list embedded in the `publicsuffixlist` package, private section included (`herokuapp.com`,
    `github.io`… count as suffixes), read once from the package's own file: no network, no write. It is refreshed
    when that dependency is upgraded."""
    return PublicSuffixList(only_icann=False)


def _domain_key(host: str) -> str | None:
    """The key of the per-domain sub-cap: the registrable domain of the name (lowercase, a final dot dropped), the name
    itself when it is a public suffix or has none; `None` for an IP literal, which is never resolved."""
    if _ip_literal(host) is not None:
        return None
    name = host.rstrip(".").lower()
    return _public_suffixes().privatesuffix(name) or name


def _ip_literal(host: str) -> str | None:
    """`host` as an address when it is an IP literal (an IPv6 zone id stripped), else `None`."""
    try:
        return str(ipaddress.ip_address(host.split("%", 1)[0]))
    except ValueError:
        return None


class _Resolution:
    """One resolution in flight, shared by every caller asking for the same (host, port) while it runs. It holds a
    slot of `slots`, a token of its domain, when it was started under a key (`scope`) a token of that key in
    `scope_tokens` and, under an account key (`account`), a token of that account in `account_tokens`, from `take` to
    `give_back`, which gives back only what was taken, once only."""

    def __init__(self, key: tuple[str, int], domain: str, slots: threading.BoundedSemaphore,
                 tokens: dict[str, int], *, scope: str | None = None,
                 scope_tokens: dict[str, int] | None = None, account: str | None = None,
                 account_tokens: dict[str, int] | None = None) -> None:
        if scope is not None and scope_tokens is None:
            raise ValueError("a resolution under a scope key needs the table of the scope tokens.")
        if account is not None and account_tokens is None:
            raise ValueError("a resolution under an account key needs the table of the account tokens.")
        self._key, self._domain, self._slots, self._tokens = key, domain, slots, tokens
        self._scope, self._scope_tokens = scope, scope_tokens
        self._account, self._account_tokens = account, account_tokens
        self._holds = False  # the slot is held
        self._holds_account = self._holds_scope = self._holds_domain = False  # the tokens are held
        self._done = threading.Event()
        self.addresses: list[str] | None = None
        self.error: BaseException | None = None

    def wait(self, seconds: float) -> bool:
        """Whether the resolution has ended within `seconds`."""
        return self._done.wait(max(seconds, 0.0))

    def take(self) -> _CapRefusal | None:
        """Under `_in_flight_lock`: take an account token (under an account key), a scope token (under a key), a
        domain token and a slot, without waiting, and enter the in-flight table; or, past `MAX_RESOLUTIONS_PER_ACCOUNT`
        for the account, past `MAX_RESOLUTIONS_PER_SCOPE` for the key, past `MAX_RESOLUTIONS_PER_DOMAIN` for the domain
        or past the slots, take nothing and return the refusal (`_refuse_at_cap`). Each token is marked held right
        after it is taken, so that `give_back` returns it whatever follows."""
        if self._account is not None and self._account_tokens.get(self._account, 0) >= MAX_RESOLUTIONS_PER_ACCOUNT:
            return _refuse_at_cap("per-account quota", MAX_RESOLUTIONS_PER_ACCOUNT)
        if self._scope is not None and self._scope_tokens.get(self._scope, 0) >= MAX_RESOLUTIONS_PER_SCOPE:
            return _refuse_at_cap("per-scope quota", MAX_RESOLUTIONS_PER_SCOPE)
        if self._tokens.get(self._domain, 0) >= MAX_RESOLUTIONS_PER_DOMAIN:
            return _refuse_at_cap("per-domain sub-cap", MAX_RESOLUTIONS_PER_DOMAIN)
        if not self._slots.acquire(blocking=False):
            return _refuse_at_cap("cap", MAX_RESOLUTION_THREADS)
        self._holds = True  # from the acquisition on, `give_back` returns the slot, whatever follows
        if self._account is not None:
            self._account_tokens[self._account] = self._account_tokens.get(self._account, 0) + 1
            self._holds_account = True
        if self._scope is not None:
            self._scope_tokens[self._scope] = self._scope_tokens.get(self._scope, 0) + 1
            self._holds_scope = True
        self._tokens[self._domain] = self._tokens.get(self._domain, 0) + 1
        self._holds_domain = True
        _in_flight[self._key] = self
        return None

    def give_back(self) -> None:
        """Leave the in-flight table and give the account token, the scope token, the domain token and the slot back,
        if still held: a second call does nothing."""
        with _in_flight_lock:
            if not self._holds:
                return
            self._holds = False
            if _in_flight.get(self._key) is self:
                del _in_flight[self._key]
            if self._holds_account:
                self._holds_account = False
                _give_token(self._account_tokens, self._account)
            if self._holds_scope:
                self._holds_scope = False
                _give_token(self._scope_tokens, self._scope)
            if self._holds_domain:
                self._holds_domain = False
                _give_token(self._tokens, self._domain)
            self._slots.release()

    def abandon(self) -> None:
        """The thread did not start: give back what it would have, and wake the callers already attached."""
        self.give_back()
        self.error = OSError("the resolution did not start")
        self._done.set()

    def run(self) -> None:
        """The body of the resolution thread: resolve, then give back and wake the callers, whatever happened."""
        try:
            self.addresses = _resolve(*self._key)
        except BaseException as e:  # noqa: BLE001 — handed back to the callers as is
            self.error = e
        finally:
            self.give_back()
            self._done.set()


def _give_token(tokens: dict[str, int], key: str) -> None:
    """Give one token of `key` back (under `_in_flight_lock`); a key whose last token is given back leaves the table."""
    if tokens[key] <= 1:
        del tokens[key]
    else:
        tokens[key] -= 1


class _CapRefusal(NamedTuple):
    """A refusal of a resolution past a cap, decided and counted under `_in_flight_lock` (`_refuse_at_cap`); `warning`
    holds the arguments of its log line when one is due, else `None`."""

    warning: tuple | None

    def raise_(self) -> NoReturn:
        """Log the warning if one is due, without the host nor its domain, then raise `PinRefused` (`REFUSED_HOST`).
        Never under `_in_flight_lock`."""
        if self.warning is not None:
            _log.warning("url_guard: resolution refused at the %s (%d resolution threads already alive; refused at a "
                         "cap: %d; grouped into this line since the previous one: %d)", *self.warning)
        raise PinRefused(REFUSED_HOST)


def _refuse_at_cap(which: str, cap: int) -> _CapRefusal:
    """Under `_in_flight_lock`: count a refusal at a cap. A warning is due at most once per `REFUSAL_LOG_INTERVAL`; the
    refusals in between are counted into the next one."""
    global _refused_at_cap, _refused_unlogged, _refusal_logged_at
    _refused_at_cap += 1
    now = _clock()
    if _refusal_logged_at is not None and now - _refusal_logged_at < REFUSAL_LOG_INTERVAL:
        _refused_unlogged += 1
        return _CapRefusal(None)
    warning = (which, cap, _refused_at_cap, _refused_unlogged)
    _refused_unlogged, _refusal_logged_at = 0, now
    return _CapRefusal(warning)


def _resolve_within(host: str, port: int, seconds: float) -> list[str]:
    """`_resolve` bounded in time: `TimeoutError` when it has not answered within `seconds` (`getaddrinfo` takes no
    timeout: it runs in a daemon thread, left to finish on its own). An IP literal is its own answer, without a thread.
    A (host, port) already being resolved is waited for, not resolved again, and takes no token; a new resolution past
    `MAX_RESOLUTIONS_PER_ACCOUNT` for the account key set in the context (`RESOLUTION_ACCOUNT`), past
    `MAX_RESOLUTIONS_PER_SCOPE` for the key set in the context (`RESOLUTION_SCOPE`), past `MAX_RESOLUTIONS_PER_DOMAIN`
    for its domain or past `MAX_RESOLUTION_THREADS` raises `PinRefused` (`REFUSED_HOST`) at once, without a thread."""
    literal = _ip_literal(host)
    if literal is not None:
        return [literal]
    key, domain = (host, port), _domain_key(host)
    fresh = _Resolution(key, domain, _resolution_slots, _domain_tokens, scope=RESOLUTION_SCOPE.get(),
                        scope_tokens=_scope_tokens, account=RESOLUTION_ACCOUNT.get(), account_tokens=_account_tokens)
    thread = threading.Thread(target=fresh.run, name="url-guard-resolve", daemon=True)
    try:
        with _in_flight_lock:
            pending = _in_flight.get(key)
            refusal = fresh.take() if pending is None else None
        if pending is None and refusal is None:
            pending = fresh
            thread.start()
    except BaseException:
        # `ident` unset: the thread has not started, nothing else gives back what was taken (`give_back` acts once
        # only, should the thread start after all).
        if thread.ident is None:
            fresh.abandon()
        raise
    if refusal is not None:
        refusal.raise_()
    if not pending.wait(seconds):
        raise TimeoutError("the resolution of the host timed out")
    if pending.error is not None:
        raise pending.error
    return list(pending.addresses)


def resolve_bounded(host: str, port: int, seconds: float) -> list[tuple[int, str]]:
    """NOT a check: the addresses returned are not judged, a private, loopback or otherwise non-public one included;
    the caller judges them itself (`non_public`, or its own named exceptions) before connecting.

    The addresses of `host`:`port` as `(family, address)` pairs (`socket.AF_INET` or `socket.AF_INET6`, the literal
    address without an IPv6 zone id), IPv4 first then in a stable order, resolved under the bounds of the guard: the
    same path as the pinned transport (`_resolve_within`), with its grouping of the resolutions in flight, its cap, its
    per-domain sub-cap, the quotas of the keys set in the context (`resolution_scope`) and its timeout. `host` is the
    host as the connection resolves it (`connection_host`); an IP literal is its own answer.

    Raises `PinRefused` (`REFUSED_HOST`) at once when a bound is full, `TimeoutError` when the resolution has not
    answered within `seconds`, the resolver's own error (`OSError`, `UnicodeError`) when it fails. `TypeError` or
    `ValueError` for an empty host, a port outside 1–65535 or a timeout that is not a finite positive number."""
    if not isinstance(host, str):
        raise TypeError("the host is a string.")
    if not host:
        raise ValueError("the host is not empty.")
    if isinstance(port, bool) or not isinstance(port, int):
        raise TypeError("the port is an integer.")
    if not 1 <= port <= 65535:
        raise ValueError("the port is between 1 and 65535.")
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
        raise TypeError("the timeout is a number of seconds.")
    if not (math.isfinite(seconds) and seconds > 0):
        raise ValueError("the timeout is a finite positive number of seconds.")
    return [(socket.AF_INET6 if ":" in address else socket.AF_INET, address)
            for address in _resolve_within(host, port, float(seconds))]


def _any_non_public(addresses: list[str]) -> bool:
    return any(non_public(ipaddress.ip_address(address)) for address in addresses)


def refuse_redirect(resp, *, service: str) -> None:
    """Turn a 3xx answer into a clear error (redirects are never followed)."""
    if 300 <= resp.status_code < 400:
        raise UpstreamHTTPError(
            502, {"error": f"upstream answered a redirect (HTTP {resp.status_code}); "
                           "redirects are not followed"}, service=service)


# --- Pinned transport ------------------------------------------------------------------------------------------------

# The checked addresses a connection tries, at most (IPv4 first). A connection has one deadline, this many connect
# timeouts from its start: the resolution and each attempt get the connect timeout or what remains, whichever is less,
# and no attempt starts once the deadline has passed.
MAX_CONNECT_ATTEMPTS = 3

# The clock of the deadline and of the warnings of a refusal at a cap (replaced by the tests).
_clock = time.monotonic


class PinRefused(ValueError):
    """A request the pinned transport refuses. Its message names neither the host nor an address."""


def _open(address: str, port: int, timeout, source_address, socket_options) -> socket.socket:
    """The socket to a LITERAL address (no resolution left)."""
    return _connection.create_connection((address, port), timeout, source_address=source_address,
                                         socket_options=socket_options)


def _connect_timeout(timeout) -> float:
    """The connect timeout of one attempt, in seconds: the connection's own when finite, else
    `DEFAULT_CONNECT_TIMEOUT` (urllib3 passes `None` or its default sentinel when the caller gave none)."""
    if isinstance(timeout, (int, float)) and not isinstance(timeout, bool) and timeout > 0:
        return float(timeout)
    return DEFAULT_CONNECT_TIMEOUT


class _Pinned:
    """urllib3 connection mixin: `_new_conn` resolves the host once, checks every address, and connects to one of
    them, all within one deadline (`MAX_CONNECT_ATTEMPTS`). `host` is left untouched: TLS (certificate, SNI) and `Host`
    stay those of the original name."""

    def _timed_out(self, per_try: float) -> ConnectTimeoutError:
        return ConnectTimeoutError(self, f"Connection to {self.host} timed out. (connect timeout={per_try:g})")

    def _new_conn(self) -> socket.socket:
        per_try = _connect_timeout(self.timeout)
        deadline = _clock() + per_try * MAX_CONNECT_ATTEMPTS
        try:
            addresses = _resolve_within(self._dns_host, self.port, min(per_try, deadline - _clock()))
        except TimeoutError as e:
            raise self._timed_out(per_try) from e
        except PinRefused:
            raise
        except (OSError, ValueError, UnicodeError) as e:
            raise NewConnectionError(self, f"Failed to resolve the host: {e}") from e
        if not addresses or _any_non_public(addresses):
            raise PinRefused(REFUSED_HOST)
        last: Exception = NewConnectionError(self, "the host resolves to no address")
        for address in addresses[:MAX_CONNECT_ATTEMPTS]:
            remaining = deadline - _clock()
            if remaining <= 0:
                last = self._timed_out(per_try)
                break
            try:
                return _open(address, self.port, min(per_try, remaining), self.source_address, self.socket_options)
            except socket.timeout as e:
                last = self._timed_out(per_try)
                last.__cause__ = e
            except OSError as e:
                last = NewConnectionError(self, f"Failed to establish a new connection: {e}")
                last.__cause__ = e
        raise last


class _PinnedHTTPSConnection(_Pinned, HTTPSConnection):
    pass


class _PinnedHTTPSPool(HTTPSConnectionPool):
    ConnectionCls = _PinnedHTTPSConnection


class PinnedAdapter(HTTPAdapter):
    """The `requests` adapter whose connections are pinned to the checked addresses: https only, certificate verified,
    no proxy."""

    #: The marker of an adapter that guards its connections (`oto.connectors.files` keeps such a consumer adapter).
    guarded_transport = True

    def init_poolmanager(self, *args, **kwargs):
        super().init_poolmanager(*args, **kwargs)
        self.poolmanager.pool_classes_by_scheme = {"https": _PinnedHTTPSPool}

    def send(self, request, stream=False, timeout=None, verify=True, cert=None, proxies=None):
        if urlsplit(request.url).scheme.lower() != "https":
            raise PinRefused("only https is sent through a pinned session.")
        if verify is not True and not (isinstance(verify, str) and verify):
            raise PinRefused("a pinned session always verifies the certificate: verify is True or a CA bundle path.")
        return super().send(request, stream=stream, timeout=timeout, verify=verify, cert=cert, proxies=proxies)

    def proxy_manager_for(self, proxy, **proxy_kwargs):
        raise PinRefused("a proxy is refused on a pinned session: behind a proxy, the address joined is not checked.")


class _NoRedirectSession(requests.Session):
    """A session that never follows a redirect, even under `allow_redirects=True`: a 3xx is the answer."""

    def get_redirect_target(self, resp):
        return None


def guards_its_connections(session, url: str) -> bool:
    """Whether the adapter `session` sends `url` through declares that it guards its connections (the class attribute
    `guarded_transport = True`, the marker of `PinnedAdapter`). Not a `requests.Session`, or no adapter for the
    address: no."""
    try:
        adapter = session.get_adapter(url)
    except (AttributeError, requests.exceptions.InvalidSchema):
        return False
    return getattr(adapter, "guarded_transport", False) is True


def require_guarded(session, url: str) -> None:
    """`PinRefused` unless the session a consumer supplies guards its connections for `url`
    (`guards_its_connections`)."""
    if not guards_its_connections(session, url):
        raise PinRefused("a supplied session is used only when its transport guards its connections "
                         "(guarded_transport).")


def pinned_session() -> requests.Session:
    """A new `requests.Session` on the pinned transport (`PinnedAdapter`, mounted on http:// too, which it refuses),
    reading nothing from the environment (`trust_env=False`) and following no redirect. Close it after use
    (`with pinned_session() as session:`)."""
    session = _NoRedirectSession()
    session.trust_env = False
    adapter = PinnedAdapter()
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session
