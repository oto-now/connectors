"""La suite d'une liste se lit sur l'hôte de l'API seulement (`oto.tools.common.next_url`), par les trois clients qui
la suivent. Aucun accès réseau : l'envoi de `requests` est remplacé."""
from __future__ import annotations

import pytest
import requests
from requests.adapters import HTTPAdapter

from oto.tools.firecrawl.client import FirecrawlClient
from oto.tools.minari.client import MinariClient
from oto.tools.posthog.client import PostHogClient

JOB = "0f8fad5b-d9cb-469f-a165-70867728950e"
CLIENTS = {
    "firecrawl": ("api.firecrawl.dev", f"/v2/crawl/{JOB}?skip=10",
                  lambda: FirecrawlClient(api_key="k"), lambda c, url: c.crawl_status(next_url=url)),
    "minari": ("api.minari.ai", "/v1/calls?cursor=x", lambda: MinariClient(api_key="k"),
               lambda c, url: c.next_page(url)),
    "posthog": ("us.posthog.com", "/api/projects/1/insights/?offset=1", lambda: PostHogClient(api_key="k"),
                lambda c, url: c.next_page(url)),
}


@pytest.fixture
def sent(monkeypatch):
    class _Sent(list):
        status, headers = 200, {}
    out = _Sent()

    def send(self, request, **kwargs):
        out.append(request.url)
        response = requests.Response()
        response.status_code, response.url, response.request = out.status, request.url, request
        response.headers.update(out.headers)
        response._content = b'{"data": []}'
        return response
    monkeypatch.setattr(HTTPAdapter, "send", send)
    return out


@pytest.mark.parametrize("client", CLIENTS)
def test_the_next_page_is_read(sent, client):
    host, path, build, follow = CLIENTS[client]
    follow(build(), f"https://{host}{path}")
    assert sent == [f"https://{host}{path}"]


@pytest.mark.parametrize("client", CLIENTS)
@pytest.mark.parametrize("url", [
    "http://{host}{path}", "https://example.test{path}", "https://{host}.example.test{path}",
    "https://{host}:8443{path}", "https://u:p@{host}{path}", "https://{host}@example.test{path}",
    "https://example.test\\@{host}{path}", "//{host}{path}", "{path}",
])
def test_another_address_is_not_read(sent, client, url):
    host, path, build, follow = CLIENTS[client]
    with pytest.raises(ValueError):
        follow(build(), url.format(host=host, path=path))
    assert sent == []


@pytest.mark.parametrize("client", CLIENTS)
def test_a_redirect_is_not_followed(sent, client):
    host, path, build, follow = CLIENTS[client]
    sent.status, sent.headers = 302, {"Location": f"https://{host}/autre"}
    with pytest.raises(ValueError, match="redirects"):
        follow(build(), f"https://{host}{path}")
    assert len(sent) == 1


@pytest.mark.parametrize("client", CLIENTS)
def test_the_address_is_judged_as_it_is_sent(sent, client):
    host, path, build, follow = CLIENTS[client]
    follow(build(), f"HTTPS://{host.upper()}{path}")
    assert sent == [f"https://{host}{path}"]


@pytest.mark.parametrize("path", ["x", "", "..", "%2e%2e/x", JOB + "/x", JOB + "\n", JOB[:-1], "/" + JOB])
def test_a_firecrawl_next_page_is_the_path_of_a_job(sent, path):
    _, _, build, follow = CLIENTS["firecrawl"]
    with pytest.raises(ValueError):
        follow(build(), f"https://api.firecrawl.dev/v2/crawl/{path}")
    assert sent == []


@pytest.mark.parametrize("call", ["crawl_status", "cancel_crawl", "extract_status"])
def test_a_firecrawl_job_id_is_a_uuid(sent, call):
    method = getattr(CLIENTS["firecrawl"][2](), call)
    for job_id in ("x", "../x", "../x?", "../x#", "x%2f..", JOB + "/x", JOB + "?x=1", JOB + "\n", JOB[:-1]):
        with pytest.raises(ValueError, match="UUID"):
            method(job_id)
    assert sent == []
    method(JOB)
    assert len(sent) == 1


def test_a_configured_host_is_read_the_same_way(sent):
    PostHogClient(api_key="k", host="https://PH.example.test").next_page("https://ph.example.test/api/x")
    assert sent == ["https://ph.example.test/api/x"]


def test_a_firecrawl_path_never_replaces_the_address(sent):
    CLIENTS["firecrawl"][2]()._request("GET", "https://example.test/x")
    assert sent == ["https://api.firecrawl.dev/v2https://example.test/x"]
