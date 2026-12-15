"""La description `zohoanalytics` 1.0.0 : celle du client existant (`oto.tools.zohoanalytics`), jouée par le moteur.

Une fonction par méthode du client, sous son nom ; chaque exemple, joué par le moteur (`oto.connectors.engine`) contre
un faux tiers, envoie la requête qu'envoie le client pour les mêmes options : méthode, adresse de la région, CONFIG
(décodé : le moteur écrit un JSON compact, le client celui de Python), en-tête d'organisation, jeton sous
`Zoho-oauthtoken`. La demande de jeton est celle du client (`oto.tools.zoho.auth`) : formulaire, client dans le corps,
à l'adresse de la même région. Écarts nommés, gardés ici : `config`, objet de Zoho, à la place des options une à une ;
`get_view_details` demande toujours le détail (`with_meta` non pris) ; `export_view` en JSON seulement. Restent au
client, nommés dans `LEFT_OUT` : `list_orgs` et `query_sql`.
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
from oto.tools.zohoanalytics import client as za_client
from oto.tools.zohoanalytics.client import ZohoAnalyticsClient

SOURCE = CONNECTORS / "zohoanalytics" / "connector.yaml"
CREDENTIAL = {"client_id": "test-client-id-not-real", "client_secret": "test-client-secret-not-real",
              "refresh_token": "test-refresh-token-not-real"}
ORG = "20001234567"
TOKEN = "test-access-token-not-real"
# Les régions d'oto 1 (`oto_mcp/tools/zohoanalytics.py`, `_DC_DOMAINS`) : hôte de l'API, hôte du jeton.
REGIONS = {
    "com": ("https://analyticsapi.zoho.com", "https://accounts.zoho.com"),
    "eu": ("https://analyticsapi.zoho.eu", "https://accounts.zoho.eu"),
    "in": ("https://analyticsapi.zoho.in", "https://accounts.zoho.in"),
    "au": ("https://analyticsapi.zoho.com.au", "https://accounts.zoho.com.au"),
    "jp": ("https://analyticsapi.zoho.jp", "https://accounts.zoho.jp"),
    "ca": ("https://analyticsapi.zohocloud.ca", "https://accounts.zohocloud.ca"),
    "sa": ("https://analyticsapi.zoho.sa", "https://accounts.zoho.sa"),
}
LEFT_OUT = {
    "list_orgs": "answers without the organization header, which every described call carries",
    "query_sql": "an asynchronous export whose poll needs the workspace id and whose result is an absolute address",
}
# Les options du client que porte `config` (clé de Zoho), par fonction ; `None` : pas de `config`.
CONFIG = {
    "list_workspaces": None,
    "list_views": {"view_types": "viewTypes"},
    "get_view_details": None,
    "export_view": {"response_format": "responseFormat", "criteria": "criteria",
                    "selected_columns": "selectedColumns"},
}


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    monkeypatch.setattr(transport, "_sleep", lambda seconds: None)
    monkeypatch.setattr(tokens, "TOKENS", tokens.TokenCache())
    monkeypatch.setattr(zauth, "_TOKEN_CACHE", {})


@pytest.fixture(scope="module")
def description() -> dict:
    return descriptions.load("zohoanalytics")


def _functions(description: dict) -> dict[str, dict]:
    return {f["name"]: f for f in description["functions"]}


def _token_answer() -> dict:
    return answer(200, {"access_token": TOKEN, "expires_in": 3600, "api_domain": "https://www.zohoapis.eu",
                        "token_type": "Bearer"})


def _engine(description: dict, function: str, arguments: dict, region: str = "eu") -> list[dict]:
    tokens.TOKENS = tokens.TokenCache()  # each call asks its token: the fixture restores the module's cache
    vendor = engine_fake.Vendor(_token_answer(), answer(200, {"status": "success", "data": {}}))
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

    def request(method, url, headers=None, params=None, **kwargs):
        calls.append({"method": method, "url": url, "headers": dict(headers or {}), "params": dict(params or {})})
        return _Resp({"status": "success", "data": {}})

    monkeypatch.setattr(zauth.requests, "post", post)
    monkeypatch.setattr(za_client.requests, "request", request)
    api, accounts = REGIONS[region]
    client = ZohoAnalyticsClient(**CREDENTIAL, org_id=ORG, api_domain=api, accounts_url=accounts)
    getattr(client, function)(**arguments)
    return calls


def _client_arguments(function: str, arguments: dict) -> dict:
    """Les arguments de la méthode du client pour ceux d'une fonction : les clés de `config` une à une."""
    out = {k: v for k, v in arguments.items() if k != "config"}
    mapping = CONFIG[function] or {}
    for theirs, key in mapping.items():
        if key in arguments.get("config", {}):
            out[theirs] = arguments["config"][key]
    return out


def _config(query: list | dict) -> object:
    pairs = query.items() if isinstance(query, dict) else query
    values = [v for k, v in pairs if k == "CONFIG"]
    assert len(values) <= 1
    return json.loads(values[0]) if values else None


def test_the_description_is_version_1_0_0_and_passes_the_fabrique(description):
    assert description["connector"]["version"] == "1.0.0"
    check(description, SOURCE)


def test_each_method_of_the_client_is_a_function_or_named_with_its_reason(description):
    methods = {n for n, _ in inspect.getmembers(ZohoAnalyticsClient, inspect.isfunction) if not n.startswith("_")}
    assert methods - set(_functions(description)) == set(LEFT_OUT)
    assert set(_functions(description)) <= methods
    assert set(CONFIG) == set(_functions(description))


def test_the_region_gives_both_addresses_from_one_setting(description):
    """L'adresse de l'API et celle du jeton suivent le même réglage, valeur par valeur : jamais un jeton d'une région
    envoyé à l'API d'une autre."""
    connector = description["connector"]
    auth = connector["auth"]
    assert connector["base_urls"]["setting"] == auth["token_urls"]["setting"] == "data_center"
    regions = {s["name"]: s for s in connector["settings"]}["data_center"]
    assert set(regions["choices"]) == set(connector["base_urls"]["values"]) == set(auth["token_urls"]["values"]) \
        == set(REGIONS)
    assert "default" not in regions
    for region, (api, accounts) in REGIONS.items():
        assert connector["base_urls"]["values"][region] == f"{api}/restapi/v2"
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
    assert connector["headers"] == {"ZANALYTICS-ORGID": "{org_id}"}


@pytest.mark.parametrize("region", sorted(REGIONS))
def test_the_token_request_is_the_clients_in_each_region(description, region, monkeypatch):
    ours = _engine(description, "list_workspaces", {}, region)
    theirs = _client("list_workspaces", {}, monkeypatch, region)
    token, call = ours
    assert token["method"] == "POST" and token["url"] == theirs[0]["url"] == f"{REGIONS[region][1]}/oauth/v2/token"
    assert token["query"] == [] and theirs[0]["params"] is None
    assert dict(parse_qsl(token["body"])) == theirs[0]["form"]
    assert call["url"].startswith(f"{REGIONS[region][0]}/restapi/v2/")


def test_each_example_sends_what_the_client_sends(description, monkeypatch):
    for name, function in _functions(description).items():
        for example in function["examples"]:
            jsonschema.validate(example["input"], function["input"])
            _, ours = _engine(description, name, example["input"])
            _, theirs = _client(name, _client_arguments(name, example["input"]), monkeypatch)
            assert (ours["method"], ours["url"]) == (theirs["method"], urlsplit(theirs["url"])._replace(
                query="").geturl()), (name, example["title"])
            assert _config(ours["query"]) == _config(theirs["params"]), (name, example["title"])
            assert [k for k, _ in ours["query"]] == list(theirs["params"]), (name, example["title"])
            assert ours["headers"]["authorization"] == theirs["headers"]["Authorization"] == f"Zoho-oauthtoken {TOKEN}"
            assert ours["headers"]["zanalytics-orgid"] == theirs["headers"]["ZANALYTICS-ORGID"] == ORG


def test_the_options_are_the_clients_one_by_one(description):
    """`config` porte, sous les clés de Zoho, les options que le client prend une à une."""
    for name, function in _functions(description).items():
        parameters = set(inspect.signature(getattr(ZohoAnalyticsClient, name)).parameters) - {"self"}
        properties = set(function["input"]["properties"])
        mapping = CONFIG[name]
        if mapping is None:
            assert "config" not in properties, name
            continue
        assert set(function["input"]["properties"]["config"]["properties"]) == set(mapping.values()), name
        assert properties - {"config"} == parameters - set(mapping), name
        assert function["call"]["encode"] == {"config": "json"} and function["call"]["query"]["CONFIG"] == "config"


def test_view_details_always_asks_for_the_columns(description, monkeypatch):
    _, ours = _engine(description, "get_view_details", {"view_id": "1"})
    _, theirs = _client("get_view_details", {"view_id": "1"}, monkeypatch)
    assert _config(ours["query"]) == _config(theirs["params"]) == {"withInvolvedMetaInfo": True}


def test_every_function_reads_and_declares_no_cost(description):
    for name, function in _functions(description).items():
        assert function["class"] == "read" and function["call"]["method"] == "GET", name
        assert "cost" not in function and "act" not in function, name
    assert description["connector"]["probe"] == {"function": "list_workspaces"}


def test_the_units_of_the_day_mark_the_account(description):
    errors = description["connector"]["errors"]
    first = errors[0]
    assert first["body"] == {"path": "data.errorCode", "equals": [6043, 6044]}
    assert first["marks_account"] == "quota_exhausted" and first["retryable"] is False
    assert not [e for e in errors if e.get("marks_account") == "credential_rejected"]


def test_the_python_table_is_up_to_date(description):
    checked = check(description, SOURCE)
    assert DECLARED.get("zohoanalytics") == python.declared([checked]).get("zohoanalytics"), \
        "oto/connectors/declared.py is out of date: run `python -m fabrique`"
