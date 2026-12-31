"""La description `pharow` 1.0.0 : la base de prospection B2B française Pharow, sans client Python.

Gardes : tout appel qui dépense des crédits sur une entreprise ou une personne est un acte (`write`), le solde et les
deux relèves sont des lectures gratuites ; la sonde lit le solde sans coût ; les lots d'enrichissement plafonnent à
dix éléments et sont comptés à l'élément ; ce qui désigne une personne est `personal` ; un 5xx n'est jamais rejoué
(un lancement de lot réserve des crédits) ; la clé refusée et les crédits épuisés marquent le compte.
"""
from __future__ import annotations

import copy

import yaml

from fabrique.descriptions import CONNECTORS, check
from fabrique.typescript import connector_module

PHAROW = CONNECTORS / "pharow" / "connector.yaml"
FREE_READS = {"get_credits", "get_company_enrichment", "get_position_enrichment"}
CREDIT_SPENDERS = {"lookup_company", "search_positions_in_company", "lookup_position",
                   "start_company_enrichment", "start_position_enrichment"}


def _description() -> dict:
    return copy.deepcopy(yaml.safe_load(PHAROW.read_text(encoding="utf-8")))


def _functions() -> dict[str, dict]:
    return {f["name"]: f for f in _description()["functions"]}


def test_description_passes_the_fabrique():
    module = connector_module(check(_description(), PHAROW))
    assert module.generated and module.skipped == []


def test_the_eight_routes_of_the_reference_and_nothing_else():
    routes = {(f["call"]["method"], f["call"]["path"]) for f in _functions().values()}
    assert routes == {
        ("GET", "/v1/credits"),
        ("POST", "/v1/company/lookup"),
        ("POST", "/v1/company/enrich"),
        ("GET", "/v1/company/enrich/{enrichment_uuid}"),
        ("POST", "/v1/position/lookup"),
        ("POST", "/v1/position/search_inside_a_company"),
        ("POST", "/v1/position/enrich"),
        ("GET", "/v1/position/enrich/{enrichment_uuid}"),
    }


def test_every_credit_spender_is_an_act_and_the_rest_free_reads():
    functions = _functions()
    assert set(functions) == FREE_READS | CREDIT_SPENDERS
    for name in CREDIT_SPENDERS:
        assert functions[name]["class"] == "write", name
        assert functions[name].get("act", True) is True, name
    for name in FREE_READS:
        assert functions[name]["class"] == "read", name
        assert functions[name]["call"]["method"] == "GET", name
    assert not any(f["class"] == "sensitive" for f in functions.values())


def test_the_account_is_a_bearer_key_of_the_customer_only():
    connector = _description()["connector"]
    assert connector["auth"] == {"kind": "bearer", "token": "api_key"}
    assert connector["base_url"] == "https://api.pharow.com"
    assert set(connector["modes"]) == {"byo_user", "byo_org"}


def test_the_probe_reads_the_balance_for_free():
    connector = _description()["connector"]
    assert connector["probe"] == {"function": "get_credits",
                                  "balance": {"path": "data.credits.remaining", "min": 0.1, "unit": "credits"}}
    assert "cost" not in _functions()["get_credits"]


def test_batches_are_capped_at_ten_and_counted_per_item():
    functions = _functions()
    for name, unit in (("start_company_enrichment", "companies"), ("start_position_enrichment", "people")):
        items = functions[name]["input"]["properties"]["items"]
        assert items["maxItems"] == 10 and items["minItems"] == 1, name
        assert functions[name]["cost"] == {"per": "item", "items": "items", "unit": unit}, name
        assert "async" not in functions[name], name


def test_what_names_a_person_is_personal():
    props = _functions()["lookup_position"]["input"]["properties"]
    for key in ("person_linkedin_url", "person_first_name", "person_last_name", "email"):
        assert props[key].get("personal") is True, key
    for key in ("company_siren", "company_url", "company_linkedin_url"):
        assert "personal" not in props[key], key


def test_errors_mark_the_account_and_never_replay_a_5xx():
    by_status = {}
    for entry in _description()["connector"]["errors"]:
        for status in entry["status"] if isinstance(entry["status"], list) else [entry["status"]]:
            by_status[status] = entry
    assert by_status[401]["marks_account"] == "credential_rejected"
    assert by_status[402]["marks_account"] == "quota_exhausted"
    assert by_status[429]["retryable"] is True
    for status in (500, 502, 503, 504):
        assert by_status[status]["retryable"] is False, status


def test_every_paged_function_declares_what_it_strips():
    """Un hôte qui sert la description refuse une liste rendue brute : chaque fonction qui prend `page` retire."""
    for name, function in _functions().items():
        if "page" in function["input"]["properties"]:
            assert function.get("output", {}).get("strip"), name


def test_a_person_enrichment_keeps_every_email_and_phone_found():
    from oto.connectors import serve

    fn = serve.function(_description(), "get_position_enrichment")
    answer = fn["output"]["sample"]
    served = serve.shaped(answer, fn["output"])
    position = served["data"][0]["position"]
    assert position["position_email"] == "jane@example.test"
    assert position["position_emails"][0]["value"] == "jane@example.test" and "position_mobile_phones" in position
    assert "company_legal_description" not in served["data"][0]["company"]
    assert served["meta"]["credits"]["consumed"] == 1.2


def test_a_402_on_a_batch_start_is_its_reservation_never_an_empty_account():
    from oto.connectors import serve

    description = _description()
    body = {"error": {"type": "insufficient_credits_error", "code": "insufficient_credits", "message": "m", "param": None}}
    for name in ("start_company_enrichment", "start_position_enrichment"):
        entry = serve.refusal(description, serve.function(description, name), 402, body)
        assert entry["code"] == "reservation_exceeds_balance" and entry["marks_account"] is None, name
        assert "does not cover this batch's reservation" in entry["message"], name
    for name in ("lookup_company", "search_positions_in_company", "lookup_position"):
        entry = serve.refusal(description, serve.function(description, name), 402, body)
        assert entry["marks_account"] == "quota_exhausted", name


def test_a_pending_batch_goes_through_both_getters_unchanged():
    """Tant que le lot tourne, la relève répond 202 sans `data` : les retraits n'y trouvent rien et ne cassent pas."""
    from oto.connectors import serve

    pending = {"status": "pending", "retry_after_seconds": 12}
    for name in ("get_company_enrichment", "get_position_enrichment"):
        fn = serve.function(_description(), name)
        assert serve.shaped(pending, fn["output"]) == pending, name


def test_ids_are_plain_strings_a_bad_one_comes_back_invalid_per_item():
    functions = _functions()
    company_id = functions["search_positions_in_company"]["input"]["properties"]["pharow_company_id"]
    assert {k: company_id[k] for k in ("type", "minLength", "maxLength")} == {"type": "string", "minLength": 1,
                                                                             "maxLength": 64}
    assert "pattern" not in company_id
    item = functions["start_position_enrichment"]["input"]["properties"]["items"]["items"]["properties"]
    assert item["pharow_company_id"] == company_id
    assert {k: item["pharow_people_id"][k] for k in ("minLength", "maxLength")} == {"minLength": 1, "maxLength": 64}


def test_the_pace_stays_under_both_vendor_limits():
    rate = _description()["connector"]["rate_limit"]
    assert rate["requests"] <= 5 and rate["requests"] * 60 / rate["seconds"] < 60
