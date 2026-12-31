"""La description `pipecorn` 1.3.0 : celle du client (`oto.tools.pipecorn`), sur l'hôte principal.

Une fonction par méthode du client, sous son nom, sauf deux, nommées dans la description : `enrich_contact`
(l'enrichissement synchrone, servi sur un autre hôte, quand une description n'a qu'une racine) et `probe` (le nom que
le client donne à `get_credits`, la même requête). Les arguments sont ceux que la méthode nomme, sauf `phone_type`
(que le client envoie en liste d'un élément), `custom` (un objet libre que Pipecorn renvoie) et le `timeout` des
quatre recherches synchrones (le délai propre de l'appelant), laissés au client.
Écarts nommés, gardés ici (`NARROWER`) : une adresse de profil LinkedIn, requise pour un téléphone ; un email sans
profil a ses deux noms et un domaine ou une société ; les codes pays en capitales ; chaque sorte une fois.
Refusé, des deux côtés : l'email personnel d'un tiers ; et, des réponses des quatre recherches synchrones (profil,
société, technologies, offres), tout champ de contact (`output.strip`, `without_contacts` côté client).
Coût : au pire une trouvaille par sorte demandée (`results`), le prix par sorte restant au service qui facture ;
asynchrone, relevé par `get_enrichment` avec le seul `enrichment_id`. Les recherches synchrones, en crédits : 1 par
requête (profil, société), 3 (technologies), au pire 100 pour les offres (le plafond de `limit`, un crédit par offre).
"""
from __future__ import annotations

import copy
import inspect
import json
from unittest.mock import MagicMock

import jsonschema
import pytest
import yaml

from fabrique import python
from fabrique.descriptions import CONNECTORS, check
from fabrique.typescript import connector_module
from oto.connectors.declared import DECLARED
from oto.tools.pipecorn import client as pipecorn_client
from oto.tools.pipecorn._api.companies import COMPANY_LIMIT_MAX
from oto.tools.pipecorn._api.search import SEARCH_LIMIT_MAX, SEARCH_PAGE_MAX
from oto.tools.pipecorn.client import PipecornClient

PIPECORN = CONNECTORS / "pipecorn" / "connector.yaml"

ID = "9d8c7b6a-5f4e-4d3c-8b2a-1f0e9d8c7b6a"
LOOKUPS = {"enrich_person", "enrich_account", "company_stack", "company_hiring"}
SEARCHES = {"search_people_at_company", "get_search", "preview_people", "search_companies", "get_list",
            "preview_companies", "advanced_search"}
#: The account's searches, lists and personas (1.3.0): no credit anywhere.
ACCOUNT = {"list_searches", "update_search_lead_status", "delete_search", "list_lists", "create_list", "update_list",
           "list_personas", "get_persona", "create_persona", "update_persona", "delete_persona"}
#: The id a method takes first, positionally.
POSITIONAL = {"get_enrichment": "enrichment_id", "get_search": "search_id", "get_list": "list_id",
              "update_search_lead_status": "search_id", "delete_search": "search_id", "update_list": "list_id",
              "get_persona": "persona_id", "update_persona": "persona_id", "delete_persona": "persona_id"}
CLASSES = {"read": {"get_enrichment", "get_credits", "get_account_info", "get_search", "preview_people", "get_list",
                    "preview_companies", "list_searches", "list_lists", "list_personas", "get_persona"},
           "write": {"submit_enrichment", "search_people_at_company", "search_companies", "advanced_search",
                     "update_search_lead_status", "create_list", "update_list", "create_persona"} | LOOKUPS,
           # update_persona REPLACES what it is given (a list whole), the old value not kept: sensitive, destroy.
           "sensitive": {"delete_search", "update_persona", "delete_persona"}}
LEFT_TO_THE_CLIENT = {"enrich_contact", "probe"}
LEFT_ARGUMENTS = {"submit_enrichment": {"phone_type", "custom"},
                  **{name: {"timeout"} for name in LOOKUPS},
                  # French NAF codes, sent by the client as `industry_codes` [{system, code}].
                  "search_companies": {"naf_codes"}, "preview_companies": {"naf_codes"}}
URL = "https://www.linkedin.com/in/janedoe/"
COMPANY_PAGE = "https://www.linkedin.com/company/example/"
VALUES = {"enrichment_type": ["phone", "email"], "linkedin_url": URL, "firstname": "Jane", "lastname": "Doe",
          "domain": "example.com", "company_name": "Example", "phone_country_codes": ["FR", "BE"],
          "idempotency_key": "k-1", "enrichment_id": ID, "first_name": "Jane", "last_name": "Doe", "name": "Example",
          "country_code": "FR", "posted_within_days": 90, "limit": 20, "full_description": True,
          "job_title_keywords": ["sales"], "excluded_job_title_keywords": ["intern"], "job_country_codes": ["FR"],
          "search_id": ID, "page": 2, "per_page": 50, "company_linkedin_url": COMPANY_PAGE,
          "company_linkedin_id": "100000002", "job_titles": ["sales"], "excluded_job_titles": ["intern"],
          "seniority_levels": ["300"], "functions": ["25"], "included_locations": ["country:fr"],
          "excluded_locations": ["country:be"], "included_companies": ["100000002"], "keyword": "saas",
          "webhook_url": "https://hooks.example.com/pipecorn", "list_id": ID, "included_industries": ["4"],
          "excluded_industries": ["12"], "company_size": ["51-200"], "min_headcount": 50, "max_headcount": 200,
          "min_year_founded": 2010, "max_year_founded": 2020, "persona_id": ID, "excluded_companies": ["162479"],
          "years_at_current_company": ["2"], "years_in_current_position": ["3"], "enriched": False,
          "cursor": "WyIyMDI2Il0", "lead_ids": [ID], "status": "disqualified", "reason": "Not in our ICP",
          "companies": [{"name": "Example", "domain": "example.com", "country_code": "FR"}],
          "description": "Sales leaders", "ai_expand_job_titles": True, "job_title_languages": ["fr", "en"]}
#: The company sizes of a persona (its own bands, Self-employed included).
PERSONA_VALUES = {"company_size": ["Self-employed", "51-200"]}
#: A company's LinkedIn page, not a profile.
COMPANY_VALUES = {"linkedin_url": COMPANY_PAGE}
#: A person by its profile OR by its names: the client sends the profile alone.
ONE_WAY_IN = {"enrich_person": [("linkedin_url",), ("first_name", "last_name", "company_name")],
              # A company by its page OR its id: the client sends the page alone.
              "search_people_at_company": [
                  ("name", "company_linkedin_url", "job_titles", "excluded_job_titles", "seniority_levels",
                   "functions", "included_locations", "excluded_locations", "limit"),
                  ("name", "company_linkedin_id", "seniority_levels")],
              # A persona brings its own job titles: never both.
              "advanced_search": [
                  ("webhook_url", "name", "keyword", "job_titles", "excluded_job_titles", "first_name", "last_name",
                   "included_locations", "excluded_locations", "included_industries", "excluded_industries",
                   "included_companies", "excluded_companies", "functions", "seniority_levels",
                   "years_at_current_company", "years_in_current_position", "company_size", "limit"),
                  ("webhook_url", "persona_id", "seniority_levels")]}
NARROWER = {
    "submit_enrichment": [
        {"enrichment_type": ["phone"], "linkedin_url": "jane"},
        {"enrichment_type": ["phone"], "firstname": "Jane", "lastname": "Doe", "domain": "example.com"},
        {"enrichment_type": ["email"], "firstname": "Jane", "domain": "example.com", "linkedin_url": "jane"},
        {"enrichment_type": ["phone", "phone"], "linkedin_url": URL},
        {"enrichment_type": ["phone"], "linkedin_url": URL, "phone_country_codes": ["fr"]},
    ],
    "enrich_person": [
        {"linkedin_url": URL, "first_name": "Jane"},
        {"first_name": "Jane", "last_name": "Doe"},
        {"linkedin_url": COMPANY_PAGE},
        {"first_name": " Jane", "last_name": "Doe", "company_name": "Example"},
    ],
    "enrich_account": [{}, {"linkedin_url": URL}, {"domain": "example.com", "country_code": "fr"}],
    "company_stack": [{}, {"name": "Example "}],
    "search_people_at_company": [
        {"name": "Sales", "company_linkedin_url": COMPANY_PAGE},
        {"name": "Sales", "company_linkedin_url": COMPANY_PAGE, "company_linkedin_id": "1", "job_titles": ["a"]},
        {"name": "Sales", "company_linkedin_url": URL, "job_titles": ["sales"]},
        {"name": "Sales", "company_linkedin_id": "1", "seniority_levels": ["999"]},
    ],
    "preview_people": [{}, {"included_companies": ["acme"]}],
    "search_companies": [{"webhook_url": "https://hooks.example.com/x", "name": "x"},
                         {"webhook_url": "https://hooks.example.com/x", "name": "x", "company_size": ["50-200"]}],
    "preview_companies": [{}, {"min_headcount": -1}],
    "advanced_search": [{"webhook_url": "https://hooks.example.com/x"},
                        {"webhook_url": "https://hooks.example.com/x", "persona_id": ID, "job_titles": ["a"]},
                        {"webhook_url": "https://hooks.example.com/x", "years_in_current_position": ["9"]}],
    "update_search_lead_status": [{"search_id": ID, "lead_ids": [], "status": "qualified"},
                                  {"search_id": ID, "lead_ids": [ID], "status": "maybe"}],
    "create_list": [{"name": "x", "companies": []}, {"name": "x", "companies": [{"domain": "example.com"}]},
                    {"name": "x", "companies": [{"name": "x", "country_code": "fr"}]}],
    "update_persona": [{"persona_id": ID}],
    "create_persona": [{"name": "x", "job_titles": []}],
    "company_hiring": [
        {"domain": "example.com", "job_title_keywords": []},
        {"domain": "example.com", "job_country_codes": ["fr"]},
        {"domain": "example.com", "excluded_job_title_keywords": [" intern"]},
    ],
}


def _description() -> dict:
    return copy.deepcopy(yaml.safe_load(PIPECORN.read_text(encoding="utf-8")))


def _functions() -> dict[str, dict]:
    return {f["name"]: f for f in _description()["functions"]}


def _public_methods() -> set[str]:
    return {n for n, _ in inspect.getmembers(PipecornClient, inspect.isfunction) if not n.startswith("_")}


def _parameters(method: str) -> dict[str, inspect.Parameter]:
    return {p: v for p, v in inspect.signature(getattr(PipecornClient, method)).parameters.items() if p != "self"}


def _answer(body=None):
    r = MagicMock()
    r.status_code = 200
    r.headers = {}
    body = {"enrichment_id": ID, "status": "pending"} if body is None else body
    r.content = json.dumps(body).encode()
    r.text = r.content.decode()
    r.json.return_value = copy.deepcopy(body)
    return r


def _argument_sets(name: str, function: dict) -> list[dict]:
    """Every argument the function takes, each with its value — split by way in where there is only one."""
    values = {**VALUES, **(COMPANY_VALUES if name in LOOKUPS - {"enrich_person"} else {}),
              **(PERSONA_VALUES if name in ("create_persona", "update_persona") else {})}
    everything = {a: values[a] for a in function["input"]["properties"]}
    if name not in ONE_WAY_IN:
        return [everything]
    return [{a: everything[a] for a in way} for way in ONE_WAY_IN[name]]


def _sent_by_the_client(name: str, arguments: dict) -> dict:
    client = PipecornClient(api_key="k")
    client.session.request = MagicMock(return_value=_answer())
    arguments = dict(arguments)
    positional = [arguments.pop("enrichment_type")] if "enrichment_type" in arguments else []
    if name in POSITIONAL:
        positional = [arguments.pop(POSITIONAL[name])]
    getattr(client, name)(*positional, **arguments)
    assert client.session.request.call_count == 1, name
    (method, url), kwargs = client.session.request.call_args
    return {"method": method, "url": url, "json": kwargs.get("json"), "headers": kwargs.get("headers"),
            "timeout": kwargs.get("timeout"), "allow_redirects": kwargs.get("allow_redirects"),
            "session_headers": dict(client.session.headers)}


def _q(value) -> str:
    """A query value as the client writes it: a boolean true or false."""
    return str(value).lower() if isinstance(value, bool) else str(value)


def _described(function: dict, arguments: dict) -> tuple:
    call = function["call"]
    path = call["path"].format(**arguments)
    body = {api: arguments[a] for api, a in call.get("body", {}).items() if a in arguments}
    body.update(call.get("constants", {}).get("body", {}))
    query = "&".join(f"{api}={_q(arguments[a])}" for api, a in call.get("query", {}).items() if a in arguments)
    headers = {api: arguments[a] for api, a in call.get("headers", {}).items() if a in arguments}
    url = PipecornClient.BASE_URL + path + (f"?{query}" if query else "")
    return call["method"], url, body or None, headers or None


def _client_view(sent: dict) -> tuple:
    return sent["method"], sent["url"], sent["json"], sent["headers"]


def _valid(function: dict, arguments: dict) -> bool:
    return jsonschema.Draft202012Validator(function["input"]).is_valid(arguments)


def test_the_description_is_version_1_3_3_and_passes_the_fabrique():
    description = _description()
    assert description["connector"]["version"] == "1.3.3"
    check(description, PIPECORN)


def test_one_function_per_client_method_under_its_name_but_two_named():
    assert set(_functions()) == _public_methods() - LEFT_TO_THE_CLIENT
    comment = PIPECORN.read_text(encoding="utf-8").split("\nconnector:", 1)[0]
    for name in LEFT_TO_THE_CLIENT | {"phone_type", "custom", "personal_email", "timeout"}:
        assert name in comment, name


def test_the_connector_says_what_the_client_does():
    """Hôte principal ; clé dans X-API-KEY ; le délai de lecture du client (60 s) ; la clé du client seulement
    (des fonctions agissent sur le compte qui porte la clé) ; aucune redirection suivie."""
    connector = _description()["connector"]
    assert connector["base_url"] == PipecornClient.BASE_URL != PipecornClient.SYNC_URL
    assert connector["auth"] == {"kind": "api_key", "in": "header", "name": "X-API-KEY", "key": "api_key"}
    assert connector["credential"] == [{"name": "api_key", "label": "API key", "secret": True}]
    sent = _sent_by_the_client("get_credits", {})
    assert sent["session_headers"]["X-API-KEY"] == "k"
    assert sent["timeout"] == pipecorn_client.HTTP_TIMEOUT and connector["timeout_s"] == pipecorn_client.HTTP_TIMEOUT[1]
    assert sent["allow_redirects"] is False
    assert connector["modes"] == ["byo_user", "byo_org"]


def test_each_function_takes_the_arguments_its_client_method_names():
    for name, function in _functions().items():
        parameters = {p: v for p, v in _parameters(name).items() if p not in LEFT_ARGUMENTS.get(name, set())}
        assert set(function["input"]["properties"]) == set(parameters), name
        required = {p for p, v in parameters.items() if v.default is inspect.Parameter.empty}
        assert set(function["input"].get("required", [])) == required, name


def test_each_argument_goes_where_the_client_sends_it():
    for name, function in _functions().items():
        for arguments in _argument_sets(name, function):
            assert _valid(function, arguments), (name, arguments)
            assert _client_view(_sent_by_the_client(name, arguments)) == _described(function, arguments), name


def test_each_example_sends_what_the_client_sends_for_it():
    for name, function in _functions().items():
        for example in function["examples"]:
            jsonschema.validate(example["input"], function["input"])
            sent = _sent_by_the_client(name, example["input"])
            assert _client_view(sent) == _described(function, example["input"]), (name, example["title"])


def test_where_the_schema_is_narrower_than_the_client_it_is_named():
    functions = _functions()
    for name, cases in NARROWER.items():
        for case in cases:
            assert not _valid(functions[name], case), (name, case)


def test_a_third_party_personal_email_is_refused_by_the_schema_and_the_client():
    function = _functions()["submit_enrichment"]
    assert function["input"]["properties"]["enrichment_type"]["items"] == {"enum": ["email", "phone"]}
    assert not _valid(function, {"enrichment_type": ["personal_email"], "linkedin_url": URL})
    with pytest.raises(ValueError, match="personal email"):
        _sent_by_the_client("submit_enrichment", {"enrichment_type": ["personal_email"], "linkedin_url": URL})


def test_submit_and_the_lookups_are_paid_writes_and_the_others_are_free_reads():
    functions = _functions()
    assert {c: {n for n, f in functions.items() if f["class"] == c} for c in CLASSES} == CLASSES
    submit = functions["submit_enrichment"]
    assert submit["cost"] == {"per": "item", "items": "enrichment_type", "unit": "results"}
    assert submit["async"] == {"collect": "get_enrichment",
                               "job_id": {"from": "enrichment_id", "to": "enrichment_id"}}
    assert submit["expect"] == [{"kind": "non_empty", "refusal": "enrichment_id_missing", "path": "enrichment_id"}]
    for name in CLASSES["read"]:
        assert "cost" not in functions[name] and "Free" in functions[name]["description"], name
    # Le barème de Pipecorn, dit à l'agent : par trouvaille, rien sur un échec.
    for words in ("3 credits a professional email", "30 a", "only when a mobile is found", "nothing on a miss"):
        assert words in " ".join(submit["description"].split()), words


def test_each_lookup_declares_pipecorn_s_grid_in_credits():
    """Profil et société : 1 crédit par requête (rien sur un échec, 404) ; technologies : 3 ; offres : 1 par offre
    rendue, au pire le plafond de `limit` (100) — le format ne compte pas un argument entier."""
    functions = _functions()
    assert {n: functions[n]["cost"] for n in LOOKUPS} == {
        "enrich_person": {"per": "request", "unit": "credits"},
        "enrich_account": {"per": "request", "unit": "credits"},
        "company_stack": {"per": "request", "quantity": 3, "unit": "credits"},
        "company_hiring": {"per": "request", "quantity": 100, "unit": "credits"},
    }
    assert functions["company_hiring"]["input"]["properties"]["limit"]["maximum"] == 100
    assert list(pipecorn_client.HIRING_WINDOWS) == functions["company_hiring"]["input"]["properties"][
        "posted_within_days"]["enum"]
    for name, words in (("enrich_person", "1 credit when a person is resolved, nothing on a miss"),
                        ("enrich_account", "1 credit when a company is resolved, nothing on a miss"),
                        ("company_stack", "3 credits per request"),
                        ("company_hiring", "1 credit per job returned")):
        assert words in " ".join(functions[name]["description"].split()), name
        assert "async" not in functions[name], name


def test_no_lookup_serves_a_contact_field():
    """Un profil, une société ou l'équipe d'une offre n'est payé pour aucun contact : chaque champ d'email ou de
    téléphone que la description retire est un de ceux que `without_contacts` retire, et le même jeu partout."""
    functions = _functions()
    contacts = functions["enrich_person"]["output"]["strip"]
    assert functions["enrich_account"]["output"]["strip"] == contacts
    assert functions["company_hiring"]["output"]["strip"] == [f"jobs.hiring_team.{k}" for k in contacts]
    assert {"email", "personal_email", "personal_emails", "phone", "mobile_phone"} <= set(contacts)
    assert pipecorn_client.without_contacts({k: "x" for k in contacts}) == {}
    assert "output" not in functions["company_stack"]


def test_every_field_that_names_a_person_or_receives_the_result_is_personal():
    functions = _functions()
    personal = {n: {p for p, s in f["input"]["properties"].items() if s.get("personal")} for n, f in functions.items()}
    expected = {
        "submit_enrichment": {"linkedin_url", "firstname", "lastname"},
        "enrich_person": {"linkedin_url", "first_name", "last_name"},
        "advanced_search": {"first_name", "last_name", "webhook_url"}, "search_companies": {"webhook_url"},
        "create_list": {"webhook_url"}, "update_list": {"webhook_url"}}
    assert all(names <= personal[name] for name, names in expected.items())


def test_the_probe_reads_the_enrichment_balance_and_costs_nothing():
    assert _description()["connector"]["probe"] == {
        "function": "get_credits", "balance": {"path": "credits.enrichment", "min": 1, "unit": "credits"}}
    assert "cost" not in _functions()["get_credits"]


def test_the_marks_and_the_retries():
    """401 marque `credential_rejected` ; crédits épuisés (402, ou le corps d'une relève `failed`) et plafond
    hebdomadaire (403, ou la relève) `quota_exhausted` ; seul le 429 se rejoue."""
    errors = _description()["connector"]["errors"]
    marks = [(e["status"], (e.get("body") or {}).get("equals"), e["marks_account"]) for e in errors
             if "marks_account" in e]
    assert marks == [([200, 402], ["insufficient_credits"], "quota_exhausted"),
                     ([200, 403], ["workspace_limit_exceeded"], "quota_exhausted"),
                     (401, None, "credential_rejected")]
    assert {e["code"] for e in errors if e["retryable"]} == {"rate_limited"}


def test_the_typescript_output_and_the_python_table():
    checked = check(_description(), PIPECORN)
    module = connector_module(checked)
    for name in _functions():
        assert f'name: "pipecorn.{name}",' in module.source, name
    assert not module.skipped
    table = python.declared([checked])["pipecorn"]
    # The table holds what declares a cost or an asynchronous job: the account's synchronous writes declare neither.
    assert set(table) == CLASSES["write"] - {"update_search_lead_status", "update_list", "create_persona"}
    assert DECLARED.get("pipecorn") == table, "oto/connectors/declared.py is out of date: run `python -m fabrique`"


def test_the_searches_run_on_the_database_and_spend_no_credit():
    """Les recherches de personnes : toujours la base de Pipecorn (`live: false`, une constante que l'agent ne voit
    pas), aucune n'est payée en crédits ; la recherche est asynchrone, relevée par `get_search` avec le seul id."""
    functions = _functions()
    for name in ("search_people_at_company", "preview_people", "search_companies", "preview_companies"):
        assert functions[name]["call"]["constants"] == {"body": {"live": False}}, name
        assert "live" not in functions[name]["input"]["properties"], name
    for name in SEARCHES:
        assert "cost" not in functions[name], name
    assert functions["search_people_at_company"]["async"] == {
        "collect": "get_search", "job_id": {"from": "message.id", "to": "search_id"}}
    assert functions["search_people_at_company"]["input"]["properties"]["limit"]["maximum"] == SEARCH_LIMIT_MAX
    assert functions["search_companies"]["async"] == {
        "collect": "get_list", "job_id": {"from": "id", "to": "list_id"}}
    assert functions["search_companies"]["input"]["properties"]["limit"]["maximum"] == COMPANY_LIMIT_MAX
    assert functions["search_companies"]["input"]["required"] == ["webhook_url", "name"]
    assert functions["get_search"]["input"]["properties"]["per_page"]["maximum"] == SEARCH_PAGE_MAX


def test_a_search_serves_no_contact_field():
    """Une piste porte `email`, `email_status` et `phone` : la description les retire, et `without_contacts` aussi."""
    strip = _functions()["get_search"]["output"]["strip"]
    assert strip == ["leads.lead.email", "leads.lead.email_status", "leads.lead.phone"]
    lead = {"leads": [{"lead": {"first_name": "Jane", "email": "j@example.test", "email_status": "valid",
                                "phone": ["+1"]}, "company": {"name": "Example"}}]}
    assert pipecorn_client.without_contacts(lead) == {
        "leads": [{"lead": {"first_name": "Jane"}, "company": {"name": "Example"}}]}
