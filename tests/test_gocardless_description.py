"""La description `gocardless` 1.0.0 : celle du client existant (`oto.tools.gocardless`, `GoCardlessClient`), jouée
par le moteur.

Une fonction par méthode du client qui fait une requête, sous son nom ; chaque exemple, joué par le moteur
(`oto.connectors.engine`) contre un faux tiers, envoie la requête qu'envoie le client pour les mêmes valeurs : méthode,
adresse, query, jeton porteur et en-tête `GoCardless-Version`. Écarts nommés, gardés ici : les curseurs `after` et
`before`, que le client ne prend pas (`CURSORS`) ; `limit`, que le client envoie toujours, à 50 (le défaut de
GoCardless) ou à 500 pour les lignes d'un versement (`CLIENT_ALWAYS`) ; l'environnement, que le client ne connaît pas (il appelle l'hôte live). Restent au client,
nommés dans `LEFT_OUT` : les primitives de transport et les agrégats de plusieurs requêtes.
"""
from __future__ import annotations

import inspect
from urllib.parse import urlsplit

import jsonschema
import pytest

import engine_fake
from engine_fake import answer, play, sent
from fabrique import python
from fabrique.descriptions import CONNECTORS, load
from oto.connectors import descriptions, engine
from oto.connectors.declared import DECLARED
from oto.connectors.engine import transport
from oto.tools.gocardless.client import GoCardlessClient

SOURCE = CONNECTORS / "gocardless" / "connector.yaml"
TOKEN = "test-token-not-real-0123456789"
CREDENTIAL = {"access_token": TOKEN}
LIVE = "https://api.gocardless.com"
SANDBOX = "https://api-sandbox.gocardless.com"
VERSION = "2015-07-06"
LEFT_OUT = {
    "fetch": "a GET on any path, not a function of the service",
    "fetch_all": "a GET on any path, every page, not a function of the service",
    "payout_detail": "two requests joined: the payout and its lines",
    "payment_party": "three requests joined: payment, mandate, customer",
    "failed_payments": "several requests joined per failed payment",
    "failure_reason": "picks and reshapes the latest failed event; list_events returns the events",
}
# Les arguments que la description ajoute et que la méthode du client ne prend pas : les curseurs partout, et `limit`
# là où le client n'en prend pas (une page de marchands ; les lignes d'un versement, qu'il lit 500 par 500).
CURSORS = {"after", "before"}
DESCRIPTION_ONLY = {"list_creditors": CURSORS | {"limit"}, "list_payout_items": CURSORS | {"limit"}}
# Ce que le client envoie toujours, quand l'appel ne le donne pas : `limit` à 50, le défaut de GoCardless, que la
# description n'envoie pas ; 500 pour les lignes d'un versement.
CLIENT_ALWAYS = {"list_payments": {"limit": "50"}, "list_events": {"limit": "50"}, "list_payouts": {"limit": "50"},
                 "list_payout_items": {"limit": "500"}}
# La clé sous laquelle la réponse porte la ressource, pour chaque fonction.
RESOURCE = {
    "list_creditors": "creditors", "list_payments": "payments", "get_payment": "payments",
    "get_mandate": "mandates", "get_customer": "customers", "list_events": "events", "list_payouts": "payouts",
    "get_payout": "payouts", "list_payout_items": "payout_items",
}


@pytest.fixture(autouse=True)
def _no_wait(monkeypatch):
    monkeypatch.setattr(transport, "_sleep", lambda seconds: None)


@pytest.fixture(scope="module")
def description() -> dict:
    return descriptions.load("gocardless")


def _functions(description: dict) -> dict[str, dict]:
    return {f["name"]: f for f in description["functions"]}


def _body(name: str) -> dict:
    key = RESOURCE[name]
    return {key: {}} if name.startswith("get_") else {key: [], "meta": {"cursors": {"before": None, "after": None},
                                                                       "limit": 50}}


def _engine(description: dict, name: str, arguments: dict, environment: str | None = "live") -> dict:
    settings = {"environment": environment} if environment else None
    _, vendor = play(description, name, arguments, answer(200, _body(name)), credential=CREDENTIAL, settings=settings)
    (request,) = vendor.requests
    return sent(request)


class _Resp:
    def __init__(self, payload):
        self.status_code = 200
        self.ok = True
        self._payload = payload

    def json(self):
        return self._payload


def _client(name: str, arguments: dict) -> list[dict]:
    """Ce qu'envoie la méthode du client, sans réseau : chaque GET, son adresse, sa query et ses en-têtes."""
    client = GoCardlessClient(api_key=TOKEN, rate_limit_delay=0)
    calls: list[dict] = []

    def get(url, params=None, **kwargs):
        calls.append({"url": url, "params": {k: str(v) for k, v in (params or {}).items()},
                      "headers": dict(client.session.headers)})
        return _Resp(_body(name))

    client.session.get = get
    getattr(client, name)(**arguments)
    return calls


def test_the_description_is_version_1_0_0_and_passes_the_fabrique(description):
    assert description["connector"]["version"] == "1.0.0"
    load(SOURCE)


def test_each_method_of_the_client_is_a_function_or_named_with_its_reason(description):
    methods = {n for n, _ in inspect.getmembers(GoCardlessClient, inspect.isfunction) if not n.startswith("_")}
    functions = set(_functions(description))
    assert methods - functions == set(LEFT_OUT)
    assert functions <= methods


def test_every_function_reads_and_nothing_is_written(description):
    for name, function in _functions(description).items():
        assert function["class"] == "read", name
        assert function["call"]["method"] == "GET", name
        assert "cost" not in function and "act" not in function, name
    assert description["connector"]["probe"] == {"function": "list_creditors"}
    assert description["connector"]["modes"] == ["byo_org"]


def test_each_example_sends_what_the_client_sends(description):
    for name, function in _functions(description).items():
        taken = set(inspect.signature(getattr(GoCardlessClient, name)).parameters) - {"self"}
        paged = {"all_pages", "max_pages"} if "pagination" in function else set()
        assert set(function["input"]["properties"]) - taken - paged == \
            (DESCRIPTION_ONLY.get(name, CURSORS) if paged else set()), name
        places = {argument: theirs for theirs, argument in function["call"].get("query", {}).items()}
        for example in function["examples"]:
            arguments = example["input"]
            jsonschema.validate(arguments, function["input"])
            ours = _engine(description, name, arguments)
            theirs = _client(name, {k: v for k, v in arguments.items() if k in taken})
            label = (name, example["title"])
            first = theirs[0]
            assert ours["method"] == "GET", label
            assert ours["url"] == urlsplit(first["url"])._replace(query="").geturl(), label
            assert ours["url"].startswith(f"{LIVE}/"), label
            query = dict(ours["query"])
            assert len(query) == len(ours["query"]), label
            only = {places[k]: str(v) for k, v in arguments.items() if k not in taken}
            assert {k: query[k] for k in only} == only, label
            rest = {k: v for k, v in query.items() if k not in only or first["params"].get(k) == v}
            assert {k: v for k, v in first["params"].items() if k in rest} == rest, label
            extra = {k: v for k, v in first["params"].items() if k not in rest}
            assert extra == {k: v for k, v in CLIENT_ALWAYS.get(name, {}).items() if k not in rest}, label
            assert ours["body"] is None, label
            assert ours["headers"]["authorization"] == first["headers"]["Authorization"] == f"Bearer {TOKEN}"
            assert ours["headers"]["gocardless-version"] == first["headers"]["GoCardless-Version"] == VERSION


def test_a_bare_date_is_refused_where_the_client_rewrites_it(description):
    function = _functions(description)["list_payments"]
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({"created_gt": "2026-05-25"}, function["input"])
    theirs = _client("list_payments", {"created_gt": "2026-05-25T00:00:00.000Z"})
    assert theirs[0]["params"]["created_at[gt]"] == "2026-05-25T00:00:00.000Z"


def test_the_environment_picks_the_host(description):
    connector = description["connector"]
    assert connector["base_urls"] == {"setting": "environment", "values": {"live": LIVE, "sandbox": SANDBOX}}
    (setting,) = connector["settings"]
    assert setting["choices"] == ["live", "sandbox"] and setting["default"] == "live"
    assert GoCardlessClient.BASE_URL == LIVE and GoCardlessClient.API_VERSION == VERSION
    assert connector["headers"] == {"GoCardless-Version": VERSION}
    sandbox = _engine(description, "get_payment", {"payment_id": "PM000789GHI"}, environment="sandbox")
    assert sandbox["url"] == f"{SANDBOX}/payments/PM000789GHI"
    assert sandbox["headers"]["gocardless-version"] == VERSION


def test_lists_page_by_the_after_cursor(description):
    first = {"payments": [{"id": "PM2"}], "meta": {"cursors": {"before": None, "after": "PM2"}, "limit": 1}}
    last = {"payments": [{"id": "PM1"}], "meta": {"cursors": {"before": "PM1", "after": None}, "limit": 1}}
    result, vendor = play(description, "list_payments", {"status": "failed", "limit": 1, "all_pages": True},
                          answer(200, first), answer(200, last), credential=CREDENTIAL,
                          settings={"environment": "live"})
    one, two = (sent(r, LIVE) for r in vendor.requests)
    assert one["query"] == [["status", "failed"], ["limit", "1"]]
    assert two["query"] == [["status", "failed"], ["limit", "1"], ["after", "PM2"]]
    assert (result["items"], result["pages"], result["next_cursor"]) == ([{"id": "PM2"}, {"id": "PM1"}], 2, None)


def _error(status: int, reason: str) -> dict:
    return answer(status, {"error": {"type": "invalid_api_usage", "code": status, "message": "x",
                                     "errors": [{"reason": reason, "message": "x"}], "request_id": "r"}})


@pytest.mark.parametrize("reason", ["unauthorized", "access_token_not_found", "access_token_not_active",
                                    "access_token_revoked"])
def test_a_refused_token_marks_the_account(description, reason):
    with pytest.raises(engine.Refused) as raised:
        play(description, "list_creditors", {}, _error(401, reason), credential=CREDENTIAL,
             settings={"environment": "live"})
    assert (raised.value.code, raised.value.marks_account) == ("token_refused", "credential_rejected")


@pytest.mark.parametrize("status, reason, code, retryable", [
    (401, "missing_authorization_header", "authorization_refused", False),
    (403, "insufficient_permissions", "forbidden", False),
    (404, "resource_not_found", "not_found", False),
    (410, "payout_items_data_archived", "archived", False),
    (400, "invalid_document_structure", "invalid_request", False),
    (422, "validation_failed", "invalid_data", False),
    (504, "request_timed_out", "upstream_unavailable", True),
])
def test_refusals_follow_the_table(description, status, reason, code, retryable):
    with pytest.raises(engine.Refused) as raised:
        play(description, "list_payout_items", {"payout_id": "PO000321JKL"}, _error(status, reason),
             credential=CREDENTIAL, settings={"environment": "live"})
    assert (raised.value.code, raised.value.retryable, raised.value.marks_account) == (code, retryable, None)


def test_a_rate_limit_is_retried_then_refused(description):
    limited = _error(429, "rate_limit_exceeded")
    with pytest.raises(engine.Refused) as raised:
        play(description, "get_payout", {"payout_id": "PO000321JKL"}, limited, limited, limited,
             credential=CREDENTIAL, settings={"environment": "live"})
    assert (raised.value.code, raised.value.retryable) == ("rate_limited", True)


def test_the_python_table_is_up_to_date(description):
    checked = load(SOURCE)
    assert DECLARED.get("gocardless") == python.declared([checked]).get("gocardless"), \
        "oto/connectors/declared.py is out of date: run `python -m fabrique`"
