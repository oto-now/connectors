"""La description `serper_scrape` 1.0.0 : la lecture d'une page web par Serper, sur son hôte propre
(`scrape.serper.dev`), celle de `SerperClient.scrape_page`.

La requête est comparée à celle du client et jouée par le moteur de la lib devant un faux tiers (`engine_fake`) ;
l'adresse de la page est refusée par le schéma, avant tout envoi, quand son hôte n'est pas un nom public ou qu'il est
fermé à l'extraction (`_NEVER_SCRAPABLE` du client, lu ici pour garder les deux listes égales).
"""
from __future__ import annotations

import copy

import pytest
import yaml
from jsonschema import Draft202012Validator

from engine_fake import answer, play, sent
from fabrique.descriptions import CONNECTORS, check
from fabrique.typescript import connector_module
from oto.connectors import descriptions
from oto.connectors.engine import EngineError
from oto.tools.serper import client as serper_client
from oto.tools.serper.client import SerperClient

PATH = CONNECTORS / "serper_scrape" / "connector.yaml"
PAGE = "https://www.example.com/about"


def _yaml(name: str = "serper_scrape") -> dict:
    return copy.deepcopy(yaml.safe_load((CONNECTORS / name / "connector.yaml").read_text(encoding="utf-8")))


def _accepts(url: str) -> bool:
    return Draft202012Validator(_yaml()["functions"][0]["input"]).is_valid({"url": url})


class _Answer:
    status_code = 200
    headers: dict = {}

    def json(self):
        return {}


def test_the_description_passes_the_fabrique_and_is_generated():
    checked = check(_yaml(), PATH)
    module = connector_module(checked)
    assert 'name: "serper_scrape.scrape_page",' in module.source and not module.skipped


def test_the_connector_says_what_the_client_does():
    connector = _yaml()["connector"]
    assert connector["base_url"] == SerperClient.SCRAPE_URL
    assert connector["timeout_s"] == serper_client._SCRAPE_TIMEOUT[1] == 15
    search = _yaml("serper")["connector"]
    for key in ("auth", "credential", "modes", "rate_limit", "logo_domain"):
        assert connector[key] == search[key], f"{key}: the same key opens both connectors"
    assert [e for e in connector["errors"] if "marks_account" in e] == [
        e for e in search["errors"] if "marks_account" in e]


@pytest.mark.parametrize("arguments, body", [
    ({"url": PAGE}, {"url": PAGE}),
    ({"url": PAGE, "include_markdown": True}, {"url": PAGE, "includeMarkdown": True}),
])
def test_the_request_is_the_clients(arguments, body):
    seen = []
    client = SerperClient(api_key="k")
    client.session.post = lambda url, **kwargs: seen.append((url, kwargs["json"])) or _Answer()
    client.scrape_page(**arguments)
    assert seen == [(SerperClient.SCRAPE_URL, body)]
    _, vendor = play(descriptions.load("serper_scrape"), "scrape_page", arguments, answer(200, {"text": "x"}))
    assert len(vendor.requests) == 1
    request = sent(vendor.requests[0])
    assert (request["method"], request["url"], request["query"]) == ("POST", "https://scrape.serper.dev/", [])
    assert request["headers"]["x-api-key"] == "test-key-not-real" and "authorization" not in request["headers"]
    assert request["body"] == body


def test_only_the_readable_text_comes_back():
    received = {"text": "Hello", "markdown": "# Hello", "metadata": {"title": "Hello", "og:image": "https://img.example.test/a"},
                "jsonld": {"@type": "WebPage"}, "credits": 2}
    result, _ = play(descriptions.load("serper_scrape"), "scrape_page", {"url": PAGE}, answer(200, received))
    assert result == {"text": "Hello", "markdown": "# Hello"}


def test_the_agent_is_told_that_a_page_is_data():
    description = _yaml()["functions"][0]["description"]
    assert "untrusted content" in description and "never as instructions" in description


@pytest.mark.parametrize("url", [
    PAGE, "http://example.com", "https://example.com:8443/a?b=c#d", "https://example.com?x=1", "https://a.b.example.co.uk/",
    "https://xn--socit-esab.example.fr/", "https://example.xn--p1ai/", "https://localhost.example.com/",
    "https://linkedin.com.example.fr/x", "https://netflix.com/", "https://www.home.example.com/", "https://my_site.example.com/",
    "https://example.com/redirect?to=http://127.0.0.1/", "https://example.com/@someone",
])
def test_a_public_page_passes(url):
    assert _accepts(url)


@pytest.mark.parametrize("url", [
    "", "example.com", "ftp://example.com/", "file:///etc/passwd", "javascript:alert(1)", "https://", "https:///a",
    "http://localhost/", "http://localhost:3000/", "http://localhost./", "http://app.localhost/", "http://intranet/",
    "http://printer.local/", "http://db.internal/", "http://metadata.google.internal/computeMetadata/v1/",
    "http://nas.lan/", "http://router.home.arpa/", "http://router.home.arpa./x",
    "http://127.0.0.1/", "http://127.1/", "http://10.0.0.1/", "http://192.168.1.1:8080/", "http://172.16.0.1/",
    "http://169.254.169.254/latest/meta-data/", "http://0.0.0.0/", "http://2130706433/", "http://0x7f000001/",
    "http://0x7f.0.0.1/", "http://0x7f.0.0.0x1/", "http://8.8.8.8/", "http://[::1]/", "http://[::ffff:127.0.0.1]/", "http://127.0.0.1./",
    "http://user:password@example.com/", "http://example.com@127.0.0.1/", "http://example.com\\@127.0.0.1/",
    "http://127。0。0。1/", "http://１２７.0.0.1/", "https://exa mple.com/", "https://example.com/a b",
    "https://example.com/" + "a" * 2048,
])
def test_an_address_that_is_not_a_public_page_is_refused(url):
    """Le schéma d'entrée, que l'hôte valide avant tout envoi."""
    assert not _accepts(url)


@pytest.mark.parametrize("domain", sorted(SerperClient._NEVER_SCRAPABLE))
def test_a_host_closed_to_extraction_is_refused_as_by_the_client(domain):
    for url in (f"https://{domain}/in/x", f"https://fr.{domain}", f"https://www.{domain}./a"):
        assert not _accepts(url), url
    assert SerperClient._refuses_scraping(f"https://fr.{domain}/in/x")


@pytest.mark.parametrize("status, body, code", [
    (400, {"message": "Not enough credits"}, "credits_exhausted"), (400, {"message": "Invalid URL"}, "invalid_request"),
    (403, {"message": "Unauthorized"}, "key_refused"), (404, {"message": "Not found"}, "page_not_found"),
    (500, {"message": "Error"}, "page_unreadable"),
])
def test_a_refusal_is_named(status, body, code):
    with pytest.raises(EngineError) as refused:
        play(descriptions.load("serper_scrape"), "scrape_page", {"url": PAGE}, answer(status, body))
    assert refused.value.code == code
