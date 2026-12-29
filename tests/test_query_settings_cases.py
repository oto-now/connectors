"""Les cas communs d'un réglage du compte en query (`connectors/_cases/query_settings.yaml`), joués contre le moteur de
la lib, une ligne par cas ; le paquet de l'hôte joue les mêmes (`ts/src/query-settings-cases.ts`)."""
from __future__ import annotations

import copy
import re

import pytest

import engine_fake
from fabrique import query_settings_cases
from fabrique.descriptions import DescriptionError, check_rules
from oto.connectors import engine
from oto.connectors.engine import request as engine_request

LOADED = query_settings_cases.load()
DATA = LOADED.description.data
WHERE = "connectors/_cases/query_settings.yaml"
TOKEN = ["token", "test-key-not-real"]


@pytest.mark.parametrize("case", LOADED.cases, ids=[case["name"] for case in LOADED.cases])
def test_query_settings_case(case):
    answers = [engine_fake.answer(200, body) for body in case["answers"]]
    _, vendor = engine_fake.play(DATA, case["function"]["name"], case["input"], *answers, settings=case["settings"])
    sent = [engine_fake.sent(request, DATA["connector"]["base_url"]) for request in vendor.requests]
    assert [{"path": s["path"], "query": s["query"]} for s in sent] == [
        {"path": r["path"], "query": [*r["query"], TOKEN]} for r in case["requests"]]


@pytest.mark.parametrize("unsent", LOADED.unsent, ids=[unsent["name"] for unsent in LOADED.unsent])
def test_a_refused_setting_sends_nothing(unsent):
    vendor = engine_fake.Vendor()
    with pytest.raises(engine.AccountSettingError, match=unsent["setting"]):
        engine.call(DATA, unsent["function"], unsent["input"], credential={"api_token": "test-key-not-real"},
                    settings=unsent["settings"], session=engine_fake.session(vendor))
    assert vendor.requests == []


@pytest.mark.parametrize("refused", LOADED.refused, ids=[refused["name"] for refused in LOADED.refused])
def test_refused_function_is_refused_by_rule_39(refused):
    with pytest.raises(DescriptionError, match=re.escape(f"function {refused['function']['name']}: call.query_settings ")
                       + f".*: {refused['refusal']}: "):
        check_rules(query_settings_cases.with_refused(LOADED, refused), WHERE)


def test_a_setting_nothing_cites_is_still_refused():
    """Règle 6 : `call.query_settings` compte comme une citation, son absence laisse le réglage sans emploi."""
    description = copy.deepcopy(DATA)
    for function in description["functions"]:
        function["call"].pop("query_settings", None)
    with pytest.raises(DescriptionError, match=re.escape("setting(s) account_id, region cited by no URL")):
        check_rules(description, WHERE)


@pytest.mark.parametrize("cited", ["api_token", "brand_id"])
def test_the_engine_refuses_what_is_not_a_setting(cited):
    """Une description que la fabrique refuse n'est pas envoyée non plus par le moteur, jamais un secret en query."""
    function = {"name": "list_tags", "call": {"method": "GET", "path": "/tags", "query_settings": {"key": cited}}}
    with pytest.raises(engine.AccountSettingError, match=cited):
        engine_request.build(DATA["connector"], function, {}, settings={"account_id": "1", "region": "eu"})


def test_typescript_carries_the_settings():
    assert '    querySettings: {"accountId": "account_id", "zone": "region"},\n' in query_settings_cases.typescript_source(LOADED)
