"""La description `zohodesk_articles` : les articles de Zoho Desk seuls, jouée par le moteur.

Trois lectures, sous les noms et avec les requêtes de `zohodesk`, que chaque exemple compare ; aucune fonction ni aucun
argument n'atteint un ticket, un contact ou un autre module. Écart nommé : la liste envoie toujours `status=Published`.
Non essayé avec un vrai Zoho.
"""
from __future__ import annotations

from urllib.parse import urlsplit

import jsonschema
import pytest

import engine_fake
from engine_fake import answer, sent
from fabrique.descriptions import CONNECTORS, check
from oto.connectors import descriptions, engine
from oto.connectors.engine import tokens, transport

CREDENTIAL = {"client_id": "test-client-id-not-real", "client_secret": "test-client-secret-not-real",
              "refresh_token": "test-refresh-token-not-real"}
SETTINGS = {"data_center": "eu", "org_id": "20001234567"}
TOKEN = "test-access-token-not-real"
PATHS = {"list_articles": "/articles", "get_article": "/articles/{article_id}", "search_articles": "/articles/search"}
# Les critères que Zoho documente pour la recherche d'articles, parmi ceux que la description sert.
SEARCH_KEYS = {"from", "limit", "_all", "title", "tag", "categoryId", "departmentId", "sortBy"}


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    monkeypatch.setattr(transport, "_sleep", lambda seconds: None)
    monkeypatch.setattr(tokens, "TOKENS", tokens.TokenCache())


@pytest.fixture(scope="module")
def articles() -> dict:
    return descriptions.load("zohodesk_articles")


@pytest.fixture(scope="module")
def desk() -> dict:
    return descriptions.load("zohodesk")


def _functions(description: dict) -> dict[str, dict]:
    return {f["name"]: f for f in description["functions"]}


def _call(description: dict, function: str, arguments: dict, body: object = None) -> tuple[object, list[dict]]:
    tokens.TOKENS = tokens.TokenCache()  # each call asks its token: the fixture restores the module's cache
    vendor = engine_fake.Vendor(answer(200, {"access_token": TOKEN, "expires_in": 3600, "token_type": "Bearer"}),
                                answer(200, {"data": []} if body is None else body))
    rendered = engine.call(description, function, arguments, credential=CREDENTIAL, settings=SETTINGS,
                           session=engine_fake.session(vendor))
    return rendered, [sent(r) for r in vendor.requests]


def test_the_description_passes_the_fabrique(articles):
    check(articles, CONNECTORS / "zohodesk_articles" / "connector.yaml")


def test_it_reads_articles_and_nothing_else(articles):
    functions = _functions(articles)
    assert {name: f["call"]["path"] for name, f in functions.items()} == PATHS
    assert {(f["class"], f["call"]["method"]) for f in functions.values()} == {("read", "GET")}


def test_the_search_takes_criteria_on_the_articles_only(articles):
    search = _functions(articles)["search_articles"]
    assert set(search["call"]["query"]) == SEARCH_KEYS
    assert search["input"]["additionalProperties"] is False
    for extra in ({"module": "tickets"}, {"searchStr": "invoice"}):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(extra, search["input"])


def test_the_searched_text_is_personal(articles):
    properties = _functions(articles)["search_articles"]["input"]["properties"]
    assert properties["query"]["personal"] is True and properties["title"]["personal"] is True


def test_the_account_is_the_organizations_with_zohodesks_addresses(articles, desk):
    ours, theirs = articles["connector"], desk["connector"]
    assert ours["modes"] == ["byo_org"]
    for key in ("auth", "base_urls", "settings", "headers", "timeout_s"):
        assert ours[key] == theirs[key], key


def test_the_help_asks_for_the_two_scopes_only(articles):
    connector = articles["connector"]
    labels = {f["name"]: f["label"] for f in connector["credential"]}
    missing = next(e for e in connector["errors"] if e["code"] == "scope_missing")
    for text in (labels["refresh_token"], missing["message"]):
        assert {w.strip(",.:;()") for w in text.split() if w.startswith("Desk.")} == {"Desk.articles.READ", "Desk.search.READ"}
    assert "dedicated Zoho user" in labels["client_id"]


def test_each_example_sends_what_zohodesk_sends(articles, desk):
    for name, function in _functions(articles).items():
        for example in function["examples"]:
            _, ours = _call(articles, name, example["input"])
            extra = {"status": "Published"} if name == "list_articles" else {}
            _, theirs = _call(desk, name, {**example["input"], **extra})
            for mine, same in zip(ours, theirs, strict=True):
                assert sorted(mine.pop("query")) == sorted(same.pop("query")), (name, example["title"])
                assert mine == same, (name, example["title"])
            assert ours[1]["headers"]["authorization"] == f"Zoho-oauthtoken {TOKEN}"
            assert ours[1]["headers"]["orgid"] == SETTINGS["org_id"]
            assert urlsplit(ours[1]["url"]).hostname == "desk.zoho.eu"


def test_the_list_asks_for_published_articles_and_cannot_ask_for_others(articles):
    _, (_, listed) = _call(articles, "list_articles", {})
    assert listed["query"] == [["status", "Published"]]
    assert "status" not in _functions(articles)["list_articles"]["input"]["properties"]
    assert articles["connector"]["probe"] == {"function": "list_articles"}


@pytest.mark.parametrize(("name", "arguments"), [("search_articles", {"query": "password"}),
                                                 ("get_article", {"article_id": "1"})])
def test_a_draft_or_an_internal_article_is_told_by_the_answer(articles, name, arguments):
    article = {"id": "1", "status": "Draft", "latestVersionStatus": "Draft", "permission": "AGENTS"}
    body = {"data": [article], "count": 1} if name == "search_articles" else article
    assert _call(articles, name, arguments, body)[0] == body
    assert "status" in _functions(articles)[name]["description"]
