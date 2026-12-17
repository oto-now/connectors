"""La description `zohocrm` 1.0.0 : celle du client existant (`oto.tools.zoho`, `ZohoClient`), à l'API v8, jouée par le
moteur.

Une fonction par méthode du client, sous son nom ; chaque exemple, joué par le moteur (`oto.connectors.engine`) contre
un faux tiers, envoie la requête qu'envoie le client réglé sur v8 (`API_VERSION`) pour les mêmes valeurs : méthode,
adresse de la région, query, corps JSON, jeton sous `Zoho-oauthtoken`. La demande de jeton est celle du client
(`oto.tools.zoho.auth`) : formulaire, client dans le corps, à l'adresse de la même région. Écarts nommés, gardés ici :
`data`, le tableau de Zoho, à la place d'un enregistrement (création), de `record_id` et des champs (mise à jour), du
titre et du texte (note) ; `fields`, `page` et `per_page` de `list_notes`, que le client ne prend pas ; `page` et
`per_page` envoyés par le client à leur valeur par défaut chez Zoho. Reste au client, nommé dans `LEFT_OUT` :
`delete_record`. Sans méthode du client, dans `NO_CLIENT` : `list_fields` et `query_coql`.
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
from oto.tools.zoho import client as crm_client
from oto.tools.zoho.client import ZohoClient

SOURCE = CONNECTORS / "zohocrm" / "connector.yaml"
CREDENTIAL = {"client_id": "test-client-id-not-real", "client_secret": "test-client-secret-not-real",
              "refresh_token": "test-refresh-token-not-real"}
TOKEN = "test-access-token-not-real"
# Les régions d'oto 1 pour Zoho CRM (`oto_mcp/tools/zoho.py`, `_DC_DOMAINS`) : hôte de l'API, hôte du jeton.
REGIONS = {
    "com": ("https://www.zohoapis.com", "https://accounts.zoho.com"),
    "eu": ("https://www.zohoapis.eu", "https://accounts.zoho.eu"),
    "in": ("https://www.zohoapis.in", "https://accounts.zoho.in"),
    "au": ("https://www.zohoapis.com.au", "https://accounts.zoho.com.au"),
    "jp": ("https://www.zohoapis.jp", "https://accounts.zoho.jp"),
    "ca": ("https://www.zohoapis.ca", "https://accounts.zohocloud.ca"),
}
LEFT_OUT = {"delete_record": "a deletion, which the agent is not asked to make here"}
NO_CLIENT = {"list_fields", "query_coql"}
# Ce que le client envoie toujours, égal au défaut de Zoho : la description ne l'envoie que donné.
ZOHO_DEFAULTS = {"page": "1", "per_page": "200"}
WRITES = {"create_record", "update_record", "create_note"}


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    monkeypatch.setattr(transport, "_sleep", lambda seconds: None)
    monkeypatch.setattr(tokens, "TOKENS", tokens.TokenCache())
    monkeypatch.setattr(zauth, "_TOKEN_CACHE", {})
    monkeypatch.setattr(ZohoClient, "API_VERSION", "v8")


@pytest.fixture(scope="module")
def description() -> dict:
    return descriptions.load("zohocrm")


def _functions(description: dict) -> dict[str, dict]:
    return {f["name"]: f for f in description["functions"]}


def _engine(description: dict, function: str, arguments: dict, region: str = "eu") -> list[dict]:
    tokens.TOKENS = tokens.TokenCache()  # each call asks its token: the fixture restores the module's cache
    vendor = engine_fake.Vendor(answer(200, {"access_token": TOKEN, "expires_in": 3600, "token_type": "Bearer"}),
                                answer(200, {"data": []}))
    engine.call(description, function, arguments, credential=CREDENTIAL, settings={"data_center": region},
                session=engine_fake.session(vendor))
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
    monkeypatch.setattr(crm_client.requests, "request", request)
    api, accounts = REGIONS[region]
    client = ZohoClient(**CREDENTIAL, api_domain=api, accounts_url=accounts)
    getattr(client, function)(**arguments)
    return calls


def _client_arguments(function: str, arguments: dict) -> dict:
    """Les arguments de la méthode du client pour ceux d'une fonction (un seul élément dans `data`)."""
    out = dict(arguments)
    if function in WRITES:
        assert len(arguments["data"]) == 1, (function, "the client writes one record")
        (item,) = arguments["data"]
        del out["data"]
        if function == "create_record":
            out["data"] = item
        elif function == "update_record":
            out["record_id"] = item["id"]
            out["data"] = {k: v for k, v in item.items() if k != "id"}
        else:
            out["title"], out["content"] = item["Note_Title"], item["Note_Content"]
    if function == "list_notes":
        for key in ("fields", "page", "per_page"):
            out.pop(key, None)
    return out


def test_the_description_is_version_1_0_0_and_passes_the_fabrique(description):
    assert description["connector"]["version"] == "1.0.0"
    assert description["connector"]["api_version"] == "v8"
    check(description, SOURCE)


def test_each_method_of_the_client_is_a_function_or_named_with_its_reason(description):
    methods = {n for n, _ in inspect.getmembers(ZohoClient, inspect.isfunction) if not n.startswith("_")}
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
        assert connector["base_urls"]["values"][region] == f"{api}/crm/v8"
        assert auth["token_urls"]["values"][region] == f"{accounts}/oauth/v2/token"


def test_the_account_is_three_secrets_under_zoho_oauthtoken(description):
    connector = description["connector"]
    assert connector["auth"]["kind"] == "oauth2_refresh_token"
    assert connector["auth"]["prefix"] == "Zoho-oauthtoken "
    assert connector["auth"]["token_request"] == "form" and connector["auth"]["client_auth"] == "body"
    assert {f["name"]: f["secret"] for f in connector["credential"]} == {
        "client_id": True, "client_secret": True, "refresh_token": True}
    assert "headers" not in connector


def test_the_connection_help_names_every_scope_the_functions_need(description):
    label = {f["name"]: f for f in description["connector"]["credential"]}["refresh_token"]["label"]
    for scope in ("ZohoCRM.modules.ALL", "ZohoCRM.settings.modules.READ", "ZohoCRM.settings.fields.READ",
                  "ZohoCRM.coql.READ", "ZohoSearch.securesearch.READ"):
        assert scope in label


@pytest.mark.parametrize("region", sorted(REGIONS))
def test_the_token_request_is_the_clients_in_each_region(description, region, monkeypatch):
    token, call = _engine(description, "list_modules", {}, region)
    theirs = _client("list_modules", {}, monkeypatch, region)
    assert token["method"] == "POST" and token["url"] == theirs[0]["url"] == f"{REGIONS[region][1]}/oauth/v2/token"
    assert token["query"] == [] and theirs[0]["params"] is None
    assert dict(parse_qsl(token["body"])) == theirs[0]["form"]
    assert call["url"] == f"{REGIONS[region][0]}/crm/v8/settings/modules"


def test_each_example_sends_what_the_client_sends(description, monkeypatch):
    for name, function in _functions(description).items():
        if name in NO_CLIENT:
            continue
        for example in function["examples"]:
            jsonschema.validate(example["input"], function["input"])
            _, ours = _engine(description, name, example["input"])
            _, theirs = _client(name, _client_arguments(name, example["input"]), monkeypatch)
            label = (name, example["title"])
            assert (ours["method"], ours["url"]) == (theirs["method"], urlsplit(theirs["url"])._replace(
                query="").geturl()), label
            query = dict(ours["query"])
            assert len(query) == len(ours["query"]), label
            if name == "list_notes":
                assert theirs["params"] == {} and set(query) <= {"fields", "page", "per_page"}, label
            else:
                assert {k: v for k, v in theirs["params"].items() if k in query} == query, label
                extra = {k: v for k, v in theirs["params"].items() if k not in query}
                assert all(ZOHO_DEFAULTS.get(k) == v for k, v in extra.items()), label
            assert ours["body"] == theirs["json"], label
            assert ours["headers"]["authorization"] == theirs["headers"]["Authorization"] == f"Zoho-oauthtoken {TOKEN}"


def test_the_functions_without_a_client_method_send_zohos_request(description):
    _, fields = _engine(description, "list_fields", {"module": "Contacts"})
    assert (fields["method"], fields["url"], fields["query"]) == (
        "GET", "https://www.zohoapis.eu/crm/v8/settings/fields", [["module", "Contacts"]])
    query = "select Last_Name from Contacts where Last_Name is not null limit 0, 200"
    _, coql = _engine(description, "query_coql", {"select_query": query})
    assert (coql["method"], coql["url"], coql["body"]) == (
        "POST", "https://www.zohoapis.eu/crm/v8/coql", {"select_query": query})


def test_a_write_takes_zohos_data_array_of_one_to_100(description):
    for name in WRITES:
        data = _functions(description)[name]["input"]["properties"]["data"]
        assert (data["type"], data["minItems"], data["maxItems"]) == ("array", 1, 100), name
        assert _functions(description)[name]["call"]["body"] == {"data": "data"}, name
    update = _functions(description)["update_record"]["input"]["properties"]["data"]["items"]
    assert update["required"] == ["id"]


def test_the_classes(description):
    for name, function in _functions(description).items():
        assert function["class"] == ("write" if name in WRITES else "read"), name
        assert "cost" not in function and "act" not in function, name
    assert description["connector"]["probe"] == {"function": "list_modules"}


def test_a_missing_scope_is_named_before_the_refused_token(description):
    errors = description["connector"]["errors"]
    assert errors[0]["status"] == 401 and errors[0]["body"] == {"path": "code", "equals": ["OAUTH_SCOPE_MISMATCH"]}
    assert not [e for e in errors if "marks_account" in e]
    (limited,) = [e for e in errors if e["status"] == 429]
    assert limited["retryable"] is True


def test_the_python_table_is_up_to_date(description):
    checked = check(description, SOURCE)
    assert DECLARED.get("zohocrm") == python.declared([checked]).get("zohocrm"), \
        "oto/connectors/declared.py is out of date: run `python -m fabrique`"
