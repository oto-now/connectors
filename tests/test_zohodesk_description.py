"""La description `zohodesk` 1.0.0 : celle du client existant (`oto.tools.zohodesk`, `ZohoDeskClient`), jouée par le
moteur.

Une fonction par méthode du client, sous son nom ; chaque exemple, joué par le moteur (`oto.connectors.engine`) contre
un faux tiers, envoie la requête qu'envoie le client pour les mêmes valeurs : méthode, adresse de la région, query,
corps JSON, en-tête `orgId`, jeton sous `Zoho-oauthtoken`. La demande de jeton est celle du client
(`oto.tools.zoho.auth`) : formulaire, client dans le corps, à l'adresse de la même région. Écarts nommés, gardés ici :
les clés de recherche une à une, là où le client prend un dictionnaire (`search_tickets`, `search_contacts`) ; `from`
et `limit`, que le client envoie toujours (`CLIENT_ALWAYS`). Restent au client, nommés dans `LEFT_OUT` :
`delete_ticket` et `move_tickets_to_trash`. Sans méthode du client, dans `NO_CLIENT` : commentaires et comptes.
"""
from __future__ import annotations

import inspect
import json
from urllib.parse import parse_qsl, urlsplit

import jsonschema
import pytest

import engine_fake
from engine_fake import answer, sent
from fabrique import python
from fabrique.descriptions import CONNECTORS, check
from oto.connectors import descriptions, engine
from oto.connectors.declared import DECLARED
from oto.connectors.engine import tokens, transport
from oto.tools.zoho import auth as zauth
from oto.tools.zohodesk import client as desk_client
from oto.tools.zohodesk.client import ZohoDeskClient

SOURCE = CONNECTORS / "zohodesk" / "connector.yaml"
CREDENTIAL = {"client_id": "test-client-id-not-real", "client_secret": "test-client-secret-not-real",
              "refresh_token": "test-refresh-token-not-real"}
ORG = "20001234567"
TOKEN = "test-access-token-not-real"
# Les régions d'oto 1 (`oto_mcp/tools/zohodesk.py`, `_DC_DOMAINS`), et sa, que la référence de Zoho Desk liste.
REGIONS = {
    "com": ("https://desk.zoho.com", "https://accounts.zoho.com"),
    "eu": ("https://desk.zoho.eu", "https://accounts.zoho.eu"),
    "in": ("https://desk.zoho.in", "https://accounts.zoho.in"),
    "au": ("https://desk.zoho.com.au", "https://accounts.zoho.com.au"),
    "jp": ("https://desk.zoho.jp", "https://accounts.zoho.jp"),
    "ca": ("https://desk.zohocloud.ca", "https://accounts.zohocloud.ca"),
    "sa": ("https://desk.zoho.sa", "https://accounts.zoho.sa"),
}
LEFT_OUT = {
    "delete_ticket": "a deletion, which the agent is not asked to make here",
    "move_tickets_to_trash": "a deletion, which the agent is not asked to make here",
}
NO_CLIENT = {"list_comments", "create_comment", "list_accounts", "get_account", "search_accounts"}
# Ce que le client envoie toujours, quand l'appel ne le donne pas (le client écrit `from` et `limit` en entiers).
CLIENT_ALWAYS = {
    "list_tickets": {"from": "1", "limit": "50"},
    "search_tickets": {"from": "1", "limit": "50"},
    "list_contacts": {"from": "1", "limit": "50"},
    "list_articles": {"from": "1", "limit": "50"},
    "search_articles": {"from": "0", "limit": "10"},
}
# Le client prend ces clés de recherche dans un dictionnaire `query`, sous les noms de Zoho ; `from` et `limit` en
# sont pour `search_contacts`, des arguments à part pour `search_tickets`.
QUERY_DICT = {"search_tickets": {"from", "limit"}, "search_contacts": set()}
WRITES = {"create_ticket", "update_ticket", "create_comment", "create_contact"}


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    monkeypatch.setattr(transport, "_sleep", lambda seconds: None)
    monkeypatch.setattr(tokens, "TOKENS", tokens.TokenCache())
    monkeypatch.setattr(zauth, "_TOKEN_CACHE", {})


@pytest.fixture(scope="module")
def description() -> dict:
    return descriptions.load("zohodesk")


def _functions(description: dict) -> dict[str, dict]:
    return {f["name"]: f for f in description["functions"]}


def _engine(description: dict, function: str, arguments: dict, region: str = "eu") -> list[dict]:
    tokens.TOKENS = tokens.TokenCache()  # each call asks its token: the fixture restores the module's cache
    vendor = engine_fake.Vendor(answer(200, {"access_token": TOKEN, "expires_in": 3600, "token_type": "Bearer"}),
                                answer(200, {"data": []}))
    engine.call(description, function, arguments, credential=CREDENTIAL,
                settings={"data_center": region, "org_id": ORG}, session=engine_fake.session(vendor))
    return [sent(r) for r in vendor.requests]


class _Resp:
    def __init__(self, payload):
        self.status_code = 200
        self._payload = payload
        self.content = json.dumps(payload).encode()
        self.text = self.content.decode()
        self.headers = {}

    def json(self):
        return self._payload


def _client(function: str, arguments: dict, monkeypatch, region: str = "eu") -> list[dict]:
    """Ce qu'envoie la méthode du client, sans réseau : la demande de jeton, puis la requête."""
    calls: list[dict] = []
    zauth._TOKEN_CACHE.clear()

    def post(url, data=None, **kwargs):
        calls.append({"method": "POST", "url": url, "form": dict(data or {}), "params": kwargs.get("params")})
        return _Resp({"access_token": TOKEN, "expires_in": 3600})

    def request(method, url, headers=None, params=None, json=None, **kwargs):
        calls.append({"method": method, "url": url, "headers": dict(headers or {}),
                      "params": {k: str(v) for k, v in (params or {}).items()}, "json": json})
        return _Resp({"data": []})

    monkeypatch.setattr(zauth.requests, "post", post)
    monkeypatch.setattr(desk_client.requests, "request", request)
    api, accounts = REGIONS[region]
    client = ZohoDeskClient(**CREDENTIAL, org_id=ORG, api_domain=api, accounts_url=accounts)
    getattr(client, function)(**arguments)
    return calls


def _client_arguments(function: dict, arguments: dict) -> dict:
    """Les arguments de la méthode du client pour ceux d'une fonction : les clés de recherche en dictionnaire."""
    name = function["name"]
    if name not in QUERY_DICT:
        return dict(arguments)
    apart = QUERY_DICT[name]
    places = {argument: theirs for theirs, argument in function["call"]["query"].items()}
    out = {"query": {places[k]: v for k, v in arguments.items() if places[k] not in apart}}
    out.update({{"from": "from_index"}.get(places[k], k): v for k, v in arguments.items() if places[k] in apart})
    return out


def test_the_description_is_version_1_0_0_and_passes_the_fabrique(description):
    assert description["connector"]["version"] == "1.0.0"
    check(description, SOURCE)


def test_each_method_of_the_client_is_a_function_or_named_with_its_reason(description):
    methods = {n for n, _ in inspect.getmembers(ZohoDeskClient, inspect.isfunction) if not n.startswith("_")}
    functions = set(_functions(description))
    assert methods - functions == set(LEFT_OUT)
    assert functions - methods == NO_CLIENT


def test_the_region_gives_both_addresses_from_one_setting(description):
    connector = description["connector"]
    auth = connector["auth"]
    assert connector["base_urls"]["setting"] == auth["token_urls"]["setting"] == "data_center"
    regions = {s["name"]: s for s in connector["settings"]}["data_center"]
    assert set(regions["choices"]) == set(connector["base_urls"]["values"]) == set(auth["token_urls"]["values"]) \
        == set(REGIONS)
    assert "default" not in regions
    for region, (api, accounts) in REGIONS.items():
        assert connector["base_urls"]["values"][region] == f"{api}/api/v1"
        assert auth["token_urls"]["values"][region] == f"{accounts}/oauth/v2/token"


def test_the_account_is_three_secrets_and_a_numeric_organization(description):
    connector = description["connector"]
    assert connector["auth"]["kind"] == "oauth2_refresh_token"
    assert connector["auth"]["prefix"] == "Zoho-oauthtoken "
    assert connector["auth"]["token_request"] == "form" and connector["auth"]["client_auth"] == "body"
    assert {f["name"]: f["secret"] for f in connector["credential"]} == {
        "client_id": True, "client_secret": True, "refresh_token": True}
    org = {s["name"]: s for s in connector["settings"]}["org_id"]
    assert org["type"] == "text" and org["pattern"] == "^[0-9]{1,20}$"
    assert connector["headers"] == {"orgId": "{org_id}"}


@pytest.mark.parametrize("region", sorted(REGIONS))
def test_the_token_request_is_the_clients_in_each_region(description, region, monkeypatch):
    token, call = _engine(description, "list_departments", {}, region)
    theirs = _client("list_departments", {}, monkeypatch, region)
    assert token["method"] == "POST" and token["url"] == theirs[0]["url"] == f"{REGIONS[region][1]}/oauth/v2/token"
    assert token["query"] == [] and theirs[0]["params"] is None
    assert dict(parse_qsl(token["body"])) == theirs[0]["form"]
    assert call["url"] == f"{REGIONS[region][0]}/api/v1/departments"


def test_each_example_sends_what_the_client_sends(description, monkeypatch):
    for name, function in _functions(description).items():
        if name in NO_CLIENT:
            continue
        for example in function["examples"]:
            jsonschema.validate(example["input"], function["input"])
            _, ours = _engine(description, name, example["input"])
            _, theirs = _client(name, _client_arguments(function, example["input"]), monkeypatch)
            label = (name, example["title"])
            assert (ours["method"], ours["url"]) == (theirs["method"], urlsplit(theirs["url"])._replace(
                query="").geturl()), label
            query = dict(ours["query"])
            assert len(query) == len(ours["query"]), label
            assert {k: v for k, v in theirs["params"].items() if k in query} == query, label
            extra = {k: v for k, v in theirs["params"].items() if k not in query}
            assert extra == {k: v for k, v in CLIENT_ALWAYS.get(name, {}).items() if k not in query}, label
            assert ours["body"] == theirs["json"], label
            assert ours["headers"]["authorization"] == theirs["headers"]["Authorization"] == f"Zoho-oauthtoken {TOKEN}"
            assert ours["headers"]["orgid"] == theirs["headers"]["orgId"] == ORG


def test_the_functions_without_a_client_method_send_zohos_request(description):
    base = "https://desk.zoho.eu/api/v1"
    _, comments = _engine(description, "list_comments", {"ticket_id": "1", "from_index": 0, "limit": 20})
    assert (comments["method"], comments["url"], comments["query"]) == (
        "GET", f"{base}/tickets/1/comments", [["from", "0"], ["limit", "20"]])
    _, comment = _engine(description, "create_comment", {"ticket_id": "1", "content": "Noted.", "is_public": False})
    assert (comment["method"], comment["url"], comment["body"]) == (
        "POST", f"{base}/tickets/1/comments", {"content": "Noted.", "isPublic": False})
    _, accounts = _engine(description, "search_accounts", {"account_name": "acme*"})
    assert (accounts["url"], accounts["query"]) == (f"{base}/accounts/search", [["accountName", "acme*"]])
    _, account = _engine(description, "get_account", {"account_id": "2"})
    assert account["url"] == f"{base}/accounts/2"


def test_the_classes(description):
    for name, function in _functions(description).items():
        assert function["class"] == ("write" if name in WRITES else "read"), name
        assert "cost" not in function and "act" not in function, name
    assert description["connector"]["probe"] == {"function": "list_departments"}


def test_a_missing_scope_is_named_before_the_refused_token(description):
    errors = description["connector"]["errors"]
    assert errors[0]["status"] == [401, 403] and errors[0]["body"] == {"path": "errorCode", "equals": ["SCOPE_MISMATCH"]}
    assert not [e for e in errors if "marks_account" in e]
    (limited,) = [e for e in errors if e["status"] == 429]
    assert limited["retryable"] is True


def test_the_python_table_is_up_to_date(description):
    checked = check(description, SOURCE)
    assert DECLARED.get("zohodesk") == python.declared([checked]).get("zohodesk"), \
        "oto/connectors/declared.py is out of date: run `python -m fabrique`"
