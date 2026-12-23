"""An address is read as `requests` sends it (`oto.tools.common.sent_url`), and the three checks of a host use it."""
from __future__ import annotations

import pytest
import requests

from oto.tools.clay import is_clay_webhook_url
from oto.tools.claap.client import ClaapClient
from oto.tools.common import UpstreamHTTPError
from oto.tools.common.sent_url import sent_url
from oto.tools.http.session import SessionConfig, SessionHopRefused, SessionLogin

REFUSED = [
    "https://other.example\\@x.clay.com/a",
    "https://x.clay.com\\.other.example/a",
    "https://x.clay.com@other.example/",
    "https://other.example@x.clay.com/",
    "https://user:word@x.clay.com/a",
    "https://x.clay.com/a\nb",
    "https://x.clay\t.com/a",
    "https://x.clay.com/a\x00",
    "ftp://x.clay.com/a", "//x.clay.com/a", "x.clay.com/a", "https://", "https://[::1", "", None, 3,
]


@pytest.mark.parametrize("url", REFUSED)
def test_an_ambiguous_address_is_refused_without_being_repeated(url):
    with pytest.raises(ValueError) as e:
        sent_url(url, "webhook")
    assert str(e.value) == "`webhook` is not a plain http(s) address: give the whole address, https://host/path, without a user name."


@pytest.mark.parametrize("url,host", [
    ("https://api.clay.com/v3/sources/webhook/a-b?x=1", "api.clay.com"),
    ("https://API.Clay.com:443/a", "api.clay.com"),
    ("https://other.example#@x.clay.com/", "other.example"),
    ("https://other.example/@x.clay.com", "other.example"),
    ("https://other.example?@x.clay.com", "other.example"),
    ("https://caf\u00e9.example/a", "xn--caf-dma.example"),
    ("http://[::1]:8080/a", "::1"),
])
def test_the_host_read_is_the_host_reached(url, host):
    parts = sent_url(url)
    assert parts.hostname == host
    assert parts.geturl() == requests.Request("GET", url).prepare().url


@pytest.mark.parametrize("url", [u for u in REFUSED if u != 3] + ["https://other.example#@x.clay.com/", "http://x.clay.com/a"])
def test_clay_refuses_it(url):
    assert is_clay_webhook_url(url) is False


@pytest.mark.parametrize("url", REFUSED)
def test_claap_refuses_it_before_sending(url, monkeypatch):
    monkeypatch.setattr(requests, "put", lambda *a, **k: pytest.fail("sent"))
    with pytest.raises(UpstreamHTTPError):
        ClaapClient._check_meta_url(url, "rec_1")


def _login(guarded, base="https://api.clay.com", **bounds):
    return SessionLogin(base, "u", "p", SessionConfig({"login": {"path": "/l"}, **bounds}), guard=guarded.append)


@pytest.mark.parametrize("url", [u for u in REFUSED if isinstance(u, str)] + ["https://other.example#@x.clay.com/"])
def test_a_step_of_a_session_login_refuses_it(url):
    guarded = []
    with pytest.raises(SessionHopRefused):
        _login(guarded, domain="clay.com")._allowed(url)
    assert guarded == []


def test_a_declared_host_outside_ascii_is_compared_as_it_is_sent():
    guarded = []
    _login(guarded, hosts=["Caf\u00e9.example"])._allowed("https://caf\u00e9.example/a")
    _login(guarded, base="https://api.caf\u00e9.example", domain="caf\u00e9.example")._allowed("https://b.caf\u00e9.example/")
    assert guarded == ["https://xn--caf-dma.example/a", "https://b.xn--caf-dma.example/"]
