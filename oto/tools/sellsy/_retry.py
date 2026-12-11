"""When a Sellsy call is retried, and how long it waits — no I/O here.

Sellsy counts requests per second, minute, day and month for each Sellsy account, on
every integration of that account together, and answers 429 as soon as one window
reaches zero; it asks integrations to retry so that no data is lost. A call can
therefore meet a 429 on its very first request. The remaining quotas come back in
`X-Quota-Remaining-By-{Second,Minute,Day,Month}` (a refused request pushes the
exhausted one below zero, and still counts against the minute and day); a
`Retry-After` is not documented, but is honoured when present.

- **429**, any method (the request was not processed, so a POST/PUT/PATCH/DELETE is
  replayed too): `Retry-After` if given; else the window that is exhausted decides:
  - second → the next second boundary, plus 0.05–0.5 s of jitter, plus 0 to a few
    whole seconds at random, the spread growing with each refusal of the request.
    Callers sent together (a burst of 40–50) thus spread over the following seconds
    instead of all coming back on the same one — each refusal also costs minute and
    day quota;
  - minute → the next minute boundary (up to ~62 s), plus 0–2 s of jitter so that
    waiters do not all wake on the same instant;
  - day or month → no retry at all (hours away): the call fails at once, window named;
  - no quota header → exponential backoff with jitter.
- **502 / 503 / 504** on an idempotent request only (GET, HEAD, OPTIONS, PUT, DELETE,
  or a POST the caller marks as a read, like `/search`): exponential backoff with
  jitter. A creating POST is never replayed on a 5xx: it may have been applied.
- Bounds: retries are counted per kind (`second_retries`, `minute_retries`, else
  `max_attempts`), and the waits of ONE request are capped by `max_total_wait`
  (75 s: room for one wait to the next minute). The cap is per request, not per
  client: a client shared by threads, or walking many pages, does not starve later
  requests. A wait that would overrun what is left is not started: the call fails
  now, with `retry_after` saying how long to wait (and, for the minute, when the
  quota resets).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Callable, Dict, Mapping, Optional

from ..common.errors import UpstreamHTTPError

QUOTA_HEADERS = (("second", "X-Quota-Remaining-By-Second"),
                 ("minute", "X-Quota-Remaining-By-Minute"),
                 ("day", "X-Quota-Remaining-By-Day"),
                 ("month", "X-Quota-Remaining-By-Month"))

IDEMPOTENT_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "PUT", "DELETE"})
RETRYABLE_5XX = frozenset({502, 503, 504})


@dataclass(frozen=True)
class RetryPolicy:
    #: Attempts per request for a 5xx, a header-less 429 or a `Retry-After` (first included).
    max_attempts: int = 4
    #: Retries per request after a per-second 429.
    second_retries: int = 10
    #: Retries per request after a per-minute 429.
    minute_retries: int = 2
    #: Seconds of waiting allowed for ONE request, all its retries together.
    max_total_wait: float = 75.0
    #: Backoff: base * 2**(attempt-1), capped, plus up to `jitter` of it at random.
    base_delay: float = 0.5
    max_delay: float = 8.0
    jitter: float = 0.5
    #: Per-second 429: random extra past the next second, in [min, max) seconds…
    second_jitter_min: float = 0.05
    second_jitter_max: float = 0.5
    #: …plus 0..n whole seconds, n = the larger of this request's refusals so far
    #: and the callers refused this second / `second_quota`, at most this.
    second_spread_max: int = 5
    #: Requests per second the account is expected to allow (only sizes the spread).
    second_quota: int = 10
    #: Per-minute 429: margin past the minute boundary (clock skew), plus up to
    #: `minute_jitter` at random.
    boundary_margin: float = 0.25
    minute_jitter: float = 2.0


NO_RETRY = RetryPolicy(max_attempts=1, second_retries=0, minute_retries=0,
                       max_total_wait=0.0)


class SellsyQuotaExhausted(UpstreamHTTPError):
    """A 429 that was not (or no longer) retried. `window` = the exhausted quota
    (`second`, `minute`, `day`, `month`) or `None` when Sellsy did not say;
    `retry_after` = seconds to wait before a new attempt can succeed, when known."""

    def __init__(self, *args: Any, window: Optional[str] = None, **kwargs: Any):
        super().__init__(*args, **kwargs)
        self.window = window


def read_quota(headers: Mapping[str, Any]) -> Dict[str, int]:
    """`{window: remaining}` for the quota headers present and numeric."""
    out: Dict[str, int] = {}
    for unit, header in QUOTA_HEADERS:
        raw = str((headers or {}).get(header, "")).strip()
        if raw.lstrip("-").isdigit():
            out[unit] = int(raw)
    return out


def exhausted_window(quota: Mapping[str, int]) -> Optional[str]:
    """The LONGEST exhausted window — the one that decides how long to wait."""
    for unit in ("month", "day", "minute", "second"):
        if unit in quota and quota[unit] <= 0:
            return unit
    return None


def backoff(policy: RetryPolicy, attempt: int, rand: float) -> float:
    """Exponential delay before retry number `attempt` (1-based), `rand` in [0, 1)."""
    delay = min(policy.max_delay, policy.base_delay * (2 ** (attempt - 1)))
    return delay + delay * policy.jitter * rand


def second_wait(policy: RetryPolicy, now: float, refusals: int,
                rand: Callable[[], float], overflow: int = 0) -> float:
    """Wait after per-second refusal number `refusals` (1-based) of one request.
    `overflow` = how far below zero the second quota went (the callers refused this
    second): the more of them, the more seconds the retries spread over."""
    crowd = math.ceil(overflow / policy.second_quota) if overflow > 0 else 0
    spread = min(max(refusals, crowd), policy.second_spread_max)
    extra = math.floor(rand() * (spread + 1)) if spread else 0
    jitter = policy.second_jitter_min + (
        policy.second_jitter_max - policy.second_jitter_min) * rand()
    return (1.0 - (now % 1.0)) + jitter + extra


def minute_wait(policy: RetryPolicy, now: float, rand: Callable[[], float]) -> float:
    return (60.0 - (now % 60.0)) + policy.boundary_margin + policy.minute_jitter * rand()


@dataclass(frozen=True)
class Decision:
    wait: Optional[float]          # seconds to sleep, or None = do not retry
    window: Optional[str] = None   # exhausted quota window, on a 429
    retry_after: Optional[float] = None  # what to tell the caller if we stop
    kind: str = "backoff"          # which retry counter this decision uses


def _limit(policy: RetryPolicy, kind: str) -> int:
    if kind == "second":
        return policy.second_retries
    if kind == "minute":
        return policy.minute_retries
    return policy.max_attempts - 1


def decide(*, status: int, method: str, idempotent: Optional[bool],
           retries: Mapping[str, int], headers: Mapping[str, Any],
           retry_after: Optional[float], now: float, budget_left: float,
           policy: RetryPolicy, rand: Callable[[], float]) -> Decision:
    """Retry or not after a response of one request. `retries` = the retries this
    request already made, by kind (`second`, `minute`, `backoff`); `rand()` in [0, 1)."""
    if status == 429:
        window = exhausted_window(read_quota(headers))
        if retry_after is not None:
            kind, wait = "backoff", retry_after
        elif window in ("day", "month"):
            return Decision(None, window, None)
        elif window == "minute":
            kind, wait = "minute", minute_wait(policy, now, rand)
        elif window == "second":
            kind = "second"
            wait = second_wait(policy, now, retries.get("second", 0) + 1, rand,
                               overflow=-read_quota(headers).get("second", 0))
        else:
            kind = "backoff"
            wait = backoff(policy, retries.get("backoff", 0) + 1, rand())
        if retries.get(kind, 0) >= _limit(policy, kind) or wait > budget_left:
            return Decision(None, window, wait, kind)
        return Decision(wait, window, wait, kind)
    if status in RETRYABLE_5XX:
        safe = idempotent if idempotent is not None else method.upper() in IDEMPOTENT_METHODS
        if not safe or retries.get("backoff", 0) >= _limit(policy, "backoff"):
            return Decision(None)
        wait = backoff(policy, retries.get("backoff", 0) + 1, rand())
        return Decision(wait if wait <= budget_left else None)
    return Decision(None)
