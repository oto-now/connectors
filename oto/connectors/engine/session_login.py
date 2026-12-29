"""The session of an account (`auth.kind: session_login`, docs/conception/compte.md, « La connexion par session »): a login
and a password exchanged for a cookie, for a service that has no key.

- One `POST` of the two fields, each under its own name, to `login_path` under the resolved address of the connector:
  never replayed, no redirect followed, an answer of 64 KiB at most.
- A 401 of that sign-in, and nothing else, says the password is refused (`TokenRefused`, `credential_rejected`): the
  process sends no other sign-in with this same credential, so that a wrong password does not lock the user at the
  vendor. Another password is another credential, hence free of the mark. The mark lives in the memory of the process,
  the host keeps the one of the account. Any other failure leaves the password out of question (`SessionUnavailable`).
- At most three sign-ins a minute per credential, one at a time. After a failure that is not a refused password, a pause:
  a minute, twice as long after each failure that follows, an hour at most; nothing is sent meanwhile.
- The cookie is bound to the address that gave it, and kept in memory by fingerprint. A closed session (a 401, or the
  declared `closed` sign) is opened again once and the read replayed once, never when it is under a minute old; a write
  is never replayed.

No login, password, cookie nor body of the sign-in goes into a message.
"""
from __future__ import annotations

import collections
import threading
import weakref
from dataclasses import dataclass
from http.cookiejar import DefaultCookiePolicy
from typing import Any, Callable, Mapping, Optional

import requests
from requests.cookies import RequestsCookieJar

from oto.tools.common.errors import UpstreamHTTPError

from .. import serve
from ..cost import value_at
from ..rules.session_login import KIND, LIFE_MAX_S, cookie_matcher, session_life
from . import answer, tokens, transport
from .auth import Signer, fingerprint
from .errors import EngineError, Refused, SessionUnavailable, TokenRefused, UnreadableAnswer, Unsupported
from .request import Request, Signature

#: The largest answer of a sign-in that is read.
MAX_SIGN_IN_BYTES = 64 * 1024
SIGN_INS_PER_MINUTE = 3
#: A session younger than this is not opened again: the vendor's answer is not about its age.
RECENT_S = 60
#: The longest pause after failures in a row.
PAUSE_MAX_S = 3600


@dataclass(frozen=True)
class Session:
    cookie: str
    opened_at: float
    expires_at: float


class Sessions:
    """The sessions of the process, by fingerprint; the credentials refused; the instants of the recent sign-ins."""

    def __init__(self) -> None:
        self.kept: dict[str, Session] = {}
        self.refused: set[str] = set()
        #: The failures in a row of a credential, and the instant its pause ends.
        self.pauses: dict[str, tuple[int, float]] = {}
        self._recent: dict[str, collections.deque] = {}
        #: The lock of a credential lives as long as a call holds it or waits for it.
        self._locks: weakref.WeakValueDictionary[str, threading.Lock] = weakref.WeakValueDictionary()
        self._lock = threading.Lock()

    def lock(self, credential: str) -> threading.Lock:
        with self._lock:
            lock = self._locks.get(credential)
            if lock is None:
                lock = self._locks[credential] = threading.Lock()
            return lock

    def admit(self, credential: str) -> bool:
        """Counts a sign-in, failures included; false beyond the bound."""
        now = tokens.now()
        with self._lock:
            self._sweep(now)
            recent = self._recent.setdefault(credential, collections.deque())
            while recent and recent[0] <= now - 60:
                recent.popleft()
            if len(recent) >= SIGN_INS_PER_MINUTE:
                return False
            recent.append(now)
            return True

    def _sweep(self, now: float) -> None:
        """Drops what no longer serves: the instants over a minute old, and the sessions past their end, cookie included.
        The refused passwords and the pauses stay: they protect the account at the vendor."""
        for credential in [name for name, instants in self._recent.items() if instants[-1] <= now - 60]:
            del self._recent[credential]
        for key, session in list(self.kept.items()):
            if session.expires_at <= now and self.kept.get(key) is session:
                self.kept.pop(key, None)

    def pause(self, credential: str) -> None:
        failures = self.pauses.get(credential, (0, 0.0))[0] + 1
        self.pauses[credential] = (failures, tokens.now() + min(60 * 2 ** min(failures - 1, 6), PAUSE_MAX_S))


SESSIONS = Sessions()


class SessionSigner(Signer):
    """The authentication of one call by the session of the account."""

    def __init__(self, connector: dict, credential: Mapping[str, str], *, target: transport.Target,
                 session: requests.Session):
        super().__init__(connector, credential)
        matches = cookie_matcher(self.auth["session"]["pattern"])
        if matches is None:
            raise Unsupported(f"{connector['name']}: the pattern of its session cookie is not of the admitted form.")
        self.matches = matches
        self.target = target
        self.session = session
        # The cookie goes by the header of each request alone. An empty jar that keeps nothing takes the place of the one of
        # the session: no cookie of another account leaves with a sign-in.
        session.cookies = RequestsCookieJar(DefaultCookiePolicy(allowed_domains=[]))
        self.print = fingerprint(connector, self.credential)
        self.key = tokens.cache_key(self.print, target.base_url, "")
        self.current: Optional[Session] = None
        self._masked = sorted({*super().secrets, self.field(self.auth["login"])}, key=len, reverse=True)

    @property
    def secrets(self) -> list[str]:
        """The password, the login (personal data) and each cookie of the call: one list, that a new session extends."""
        return self._masked

    def closed(self, body: Any) -> bool:
        """The declared sign of a closed session, in the JSON of a success."""
        return "closed" in self.auth and serve.holds(self.auth["closed"], body)

    def recent(self) -> bool:
        return self.current is not None and tokens.now() - self.current.opened_at < RECENT_S

    def forget(self) -> None:
        """Drops the session of the call: the next call opens one."""
        if SESSIONS.kept.get(self.key) is self.current:
            SESSIONS.kept.pop(self.key, None)

    def sign(self, fresh: bool = False) -> Signature:
        with SESSIONS.lock(self.print):
            kept = SESSIONS.kept.get(self.key)
            if kept is None or kept.expires_at - tokens.EXPIRY_MARGIN_S <= tokens.now() or (fresh and kept is self.current):
                kept = SESSIONS.kept[self.key] = self._sign_in()
            self.current = kept
        if kept.cookie not in self._masked:
            self._masked.insert(0, kept.cookie)
        return Signature(headers={"cookie": kept.cookie})

    def _sign_in(self) -> Session:
        """A sign-in, unless a refused password, a pause or the bound of a minute stops it before anything is sent."""
        label = self.target.label
        if self.print in SESSIONS.refused:
            raise self._refused(" earlier: nothing was sent")
        if SESSIONS.pauses.get(self.print, (0, 0.0))[1] > tokens.now():
            raise SessionUnavailable(f"The last sign-in to {label} for this account failed: nothing was sent. The password "
                                     "is not in question. Retry later.")
        if not SESSIONS.admit(self.print):
            raise SessionUnavailable(f"Too many sign-ins to {label} for this account in one minute: nothing was sent. "
                                     "Retry in a minute.")
        SESSIONS.kept.pop(self.key, None)
        try:
            opened = self._open()
        except TokenRefused:
            raise
        except EngineError:
            SESSIONS.pause(self.print)
            raise
        SESSIONS.pauses.pop(self.print, None)
        return opened

    def _open(self) -> Session:
        """The request of a sign-in and its answer: the session, or the failure it names."""
        auth, label = self.auth, self.target.label
        body = {auth["login"]: self.field(auth["login"]), auth["password"]: self.field(auth["password"])}
        at = tokens.now()
        response = transport.send(self.session, self.target, Request("POST", auth["login_path"], (), {}, body))
        status = response.status_code
        if status == 401:
            response.close()
            SESSIONS.refused.add(self.print)
            raise self._refused("")
        if status == 429:
            response.close()
            raise SessionUnavailable(f"{label} limits its sign-ins for now: the password is not in question. Retry later.")
        given = None
        if 200 <= status < 300:
            try:
                given = transport.read_json(self.target, response, limit=MAX_SIGN_IN_BYTES)
            except UnreadableAnswer:
                given = None  # said below, as an answer without a cookie
        else:
            response.close()
        cookie = value_at(given, auth["session"]["path"])
        if not isinstance(cookie, str) or not self.matches(cookie):
            raise SessionUnavailable(f"{label} did not open a session (status {status}): the password is not in question. "
                                     "Retry later.")
        life = auth.get("expires_in", {})
        lasts = session_life(value_at(given, life["path"]) if "path" in life else None, life.get("default", LIFE_MAX_S))
        return Session(cookie=cookie, opened_at=at, expires_at=at + lasts)

    def _refused(self, when: str) -> TokenRefused:
        return TokenRefused(f"{self.target.label} refused the login and password of this account{when}. No sign-in is "
                            "tried again until the password is changed.", status_code=401,
                            marks_account="credential_rejected")


def read(signer: SessionSigner, signed: Callable[[bool], Request], *, description: dict, fn: dict) -> Any:
    """The JSON the vendor answers to a page of the call, its session opened again once when it is closed."""
    def once(fresh: bool) -> Any:
        return answer.read(signer.session, signer.target, signed(fresh), description=description, fn=fn,
                           secrets=signer.secrets, closed=signer.closed)

    label = signer.target.label
    try:
        return once(False)
    except (Refused, UpstreamHTTPError, SessionUnavailable) as error:
        by_sign = isinstance(error, SessionUnavailable) and error.closed
        if not by_sign and getattr(error, "status_code", None) != 401:
            raise
        if signer.recent():
            raise
        if fn["class"] != "read":
            signer.forget()
            done = "this action may have been done" if by_sign else "nothing was done"
            raise SessionUnavailable(f"{label} had closed the session of this account: {done}, and it is not sent again "
                                     "by itself.") from None
    return once(True)
