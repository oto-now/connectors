"""La description `companies_house` jouée par le moteur contre un faux tiers : chaque fonction envoie la requête que dit
la spécification de l'API (chemin, query, clé seule dans l'en-tête Authorization), rend la réponse entière
(totaux compris, que l'agent lit pour avancer `start_index`), et nomme ses refus (clé refusée, 404 propres à une liste,
rythme)."""
from __future__ import annotations

import pytest
from jsonschema import Draft202012Validator

from engine_fake import answer, play, sent
from oto.connectors import descriptions, engine

BASE = "https://api.company-information.service.gov.uk"
DESCRIPTION = descriptions.load("companies_house")
FUNCTIONS = {f["name"]: f for f in DESCRIPTION["functions"]}
KEY = "test-key-not-real"


def _one(vendor) -> dict:
    assert len(vendor.requests) == 1
    return sent(vendor.requests[0], BASE)


def _play(function: str, arguments: dict, *answers):
    return play(DESCRIPTION, function, arguments, *(answers or (answer(200, {"items": []}),)),
                credential={"api_key": KEY})


def test_the_key_is_the_whole_authorization_header():
    _, vendor = _play("get_company", {"company_number": "00445790"}, answer(200, {"company_number": "00445790"}))
    assert _one(vendor)["headers"]["authorization"] == KEY


def test_an_empty_key_is_refused_before_anything_is_sent():
    with pytest.raises(engine.MissingCredential, match="api_key"):
        play(DESCRIPTION, "get_company", {"company_number": "00445790"}, credential={"api_key": ""})


def test_every_function_is_a_read_of_the_one_address():
    assert DESCRIPTION["connector"]["base_url"] == BASE
    assert DESCRIPTION["connector"]["modes"] == ["platform", "byo_user", "byo_org"]
    for f in DESCRIPTION["functions"]:
        assert f["class"] == "read" and "act" not in f and f["call"]["method"] == "GET", f["name"]
        if f["name"] != "advanced_search_companies":
            assert "output" not in f, f"{f['name']}: the whole answer is kept, totals included"


@pytest.mark.parametrize("function, arguments, path, query", [
    ("search_companies", {"q": "tesco", "items_per_page": 5, "start_index": 10, "restrictions": "active-companies"},
     "/search/companies", [["q", "tesco"], ["items_per_page", "5"], ["start_index", "10"],
                           ["restrictions", "active-companies"]]),
    ("advanced_search_companies",
     {"sic_codes": ["62012", "62020"], "company_status": ["active"], "company_type": ["ltd", "plc"],
      "location": "Manchester", "incorporated_from": "2024-01-01", "incorporated_to": "2024-12-31",
      "size": 5000, "start_index": 5000},
     "/advanced-search/companies",
     [["company_status", "active"], ["company_type", "ltd,plc"], ["sic_codes", "62012,62020"],
      ["location", "Manchester"], ["incorporated_from", "2024-01-01"], ["incorporated_to", "2024-12-31"],
      ["size", "5000"], ["start_index", "5000"]]),
    ("get_company", {"company_number": "SC123456"}, "/company/SC123456", []),
    ("list_officers", {"company_number": "00445790", "register_type": "directors", "order_by": "surname",
                       "items_per_page": 100, "start_index": 35},
     "/company/00445790/officers", [["register_type", "directors"], ["order_by", "surname"],
                                    ["items_per_page", "100"], ["start_index", "35"]]),
    ("get_officer_appointments", {"officer_id": "exampleOfficerId0000000000"},
     "/officers/exampleOfficerId0000000000/appointments", []),
    ("search_officers", {"q": "Jane Smith"}, "/search/officers", [["q", "Jane Smith"]]),
    ("list_persons_with_significant_control", {"company_number": "00445790"},
     "/company/00445790/persons-with-significant-control", []),
    ("list_psc_statements", {"company_number": "00445790"},
     "/company/00445790/persons-with-significant-control-statements", []),
    ("list_filing_history", {"company_number": "00445790", "category": ["officers", "capital"]},
     "/company/00445790/filing-history", [["category", "officers,capital"]]),
    ("get_filing", {"company_number": "00445790", "transaction_id": "exampleTransactionId0000"},
     "/company/00445790/filing-history/exampleTransactionId0000", []),
    ("list_charges", {"company_number": "00445790"}, "/company/00445790/charges", []),
    ("get_insolvency", {"company_number": "00445790"}, "/company/00445790/insolvency", []),
    ("list_uk_establishments", {"company_number": "FC013908"}, "/company/FC013908/uk-establishments", []),
    ("search_disqualified_officers", {"q": "Smith"}, "/search/disqualified-officers", [["q", "Smith"]]),
    ("get_disqualified_officer", {"kind": "corporate", "officer_id": "exampleDisqualifiedId00000"},
     "/disqualified-officers/corporate/exampleDisqualifiedId00000", []),
    ("check_access", {}, "/search/companies", [["q", "tesco"], ["items_per_page", "1"]]),
])
def test_each_function_sends_the_request_of_the_specification(function, arguments, path, query):
    _, vendor = _play(function, arguments)
    parts = _one(vendor)
    assert (parts["method"], parts["path"], parts["query"], parts["body"]) == ("GET", path, query, None)
    assert parts["headers"]["accept"] == "application/json"


def test_every_function_is_covered_by_the_request_test():
    covered = {case[0] for case in test_each_function_sends_the_request_of_the_specification.pytestmark[0].args[1]}
    assert covered == set(FUNCTIONS)


def test_the_advanced_search_keeps_its_total_and_drops_what_repeats():
    item = {"company_number": "01234567", "company_name": "ACME SOFTWARE LTD", "sic_codes": ["62012"]}
    body = {"etag": "e", "kind": "search#advanced-search", "hits": 7342, "top_hit": dict(item),
            "items": [{**item, "kind": "search-results#company", "links": {"company_profile": "/company/01234567"}}]}
    result, _ = _play("advanced_search_companies", {"sic_codes": ["62012"]}, answer(200, body))
    assert result == {"hits": 7342, "items": [item]}


def test_a_list_answer_comes_back_whole_with_its_total():
    body = {"total_results": 12, "active_count": 9, "resigned_count": 3, "items": [{"name": "SMITH, Jane"}],
            "kind": "officer-list"}
    result, _ = _play("list_officers", {"company_number": "00445790"}, answer(200, body))
    assert result == body


@pytest.mark.parametrize("arguments", [
    {"company_number": "445790"},       # leading zeros dropped: the register answers 404
    {"company_number": "sc123456"},     # lower case prefix
    {"company_number": "00445790 "},
])
def test_a_company_number_not_of_eight_characters_is_refused_before_anything_is_sent(arguments):
    errors = list(Draft202012Validator(FUNCTIONS["get_company"]["input"]).iter_errors(arguments))
    assert errors


def test_the_advanced_search_needs_one_criterion_and_caps_its_page():
    validator = Draft202012Validator(FUNCTIONS["advanced_search_companies"]["input"])
    assert list(validator.iter_errors({}))
    assert list(validator.iter_errors({"location": "Leeds", "size": 5001}))
    assert list(validator.iter_errors({"sic_codes": ["6201a"]}))
    assert list(validator.iter_errors({"incorporated_from": "01/01/2024"}))
    assert not list(validator.iter_errors({"sic_codes": ["62012"], "size": 5000}))


def test_a_refused_key_marks_the_account():
    with pytest.raises(engine.Refused) as refused:
        _play("get_company", {"company_number": "00445790"}, answer(401, {"error": "Invalid Authorization"}))
    assert (refused.value.code, refused.value.marks_account, refused.value.retryable) == (
        "key_refused", "credential_rejected", False)


@pytest.mark.parametrize("function, code", [
    ("get_insolvency", "no_insolvency"),
    ("list_psc_statements", "no_statement"),
    ("get_company", "not_found"),
])
def test_a_404_is_named_by_what_is_missing(function, code):
    with pytest.raises(engine.Refused) as refused:
        _play(function, {"company_number": "00445790"}, answer(404, {"errors": [{"error": "company-profile-not-found"}]}))
    assert refused.value.code == code and refused.value.marks_account is None


def test_no_company_for_the_criteria_is_named():
    with pytest.raises(engine.Refused) as refused:
        _play("advanced_search_companies", {"location": "Nowhere"}, answer(404, {}))
    assert refused.value.code == "no_company_found"


@pytest.mark.parametrize("function", ["list_charges", "list_persons_with_significant_control"])
def test_none_on_record_is_an_empty_list_not_a_refusal(function):
    empty = {"items": [], "total_count": 0, "total_results": 0}
    result, _ = _play(function, {"company_number": "00445790"}, answer(200, empty))
    assert result == empty


def test_the_rate_limit_is_declared_and_its_refusal_retryable():
    rate = DESCRIPTION["connector"]["rate_limit"]
    assert rate["requests"] * 300 / rate["seconds"] <= 600, "never above the register's 600 per 5 minutes"
    assert rate["seconds"] <= 10, "a short window: a request never waits long for its place on a shared key"
    entry = next(e for e in DESCRIPTION["connector"]["errors"] if e["status"] == 429)
    assert entry["retryable"] is True and "marks_account" not in entry


def test_the_probe_is_an_argument_free_read():
    probe = DESCRIPTION["connector"]["probe"]
    assert probe["function"] == "check_access"
    assert not FUNCTIONS["check_access"]["input"].get("required")


def test_arguments_naming_a_person_are_personal():
    for name, argument in [("search_officers", "q"), ("search_disqualified_officers", "q"),
                           ("get_officer_appointments", "officer_id"), ("get_disqualified_officer", "officer_id")]:
        assert FUNCTIONS[name]["input"]["properties"][argument].get("personal") is True, (name, argument)
