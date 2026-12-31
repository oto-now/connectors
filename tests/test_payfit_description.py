"""La description `payfit` 2.0.0, jouée par le moteur à côté du client (`oto.tools.payfit`), sans réseau.

Chaque fonction envoie la requête de la méthode du même nom, arguments absents compris ; les méthodes laissées au client
sont nommées. Écarts gardés ici : `fr=True` devient une fonction à part (`*_fr`) ; `get_company` part avec une barre
finale ; la taille de page n'est envoyée que si l'appel la donne (le client en pose toujours une).
Une réponse qui porte tout ce que PayFit peut y mettre ne laisse sortir ni numéro de sécurité sociale, ni IBAN, ni
adresse, ni motif de rupture, ni type d'absence, ni champ que PayFit ajouterait demain.
"""
from __future__ import annotations

import json

import pytest
from jsonschema import Draft202012Validator

from engine_fake import Vendor, answer, play, sent
from oto.connectors import descriptions, engine
from oto.connectors.engine import transport
from oto.tools.payfit import PayfitClient
from oto.tools.payfit import client as payfit_client

DESCRIPTION = descriptions.load("payfit")
FUNCTIONS = {f["name"]: f for f in DESCRIPTION["functions"]}
COMPANY = "000000000000000000000c0c"
BASE = f"https://partner-api.payfit.com/companies/{COMPANY}"
KEY = "test-key-not-real"
PERSON, CONTRACT, OTHER = "00000000-0000-4000-8000-000000000001", "000000000000000000000b0b", "000000000000000000000e0e"
PAGE = {"limit": 50, "cursor": "next-1"}

LEFT_TO_THE_CLIENT = {
    "get_accounting_export", "get_payment_file", "list_income_tax_documents", "list_auto_enrolment_documents",
    "get_document", "request_health_insurance_regularization", "get_company_id", "get_key_scopes"}
WRITES = {"create_collaborator": None, "create_contract": None, "create_absence": None, "cancel_absence": "destroy",
          "set_health_insurance": "destroy", "set_provident_fund": "destroy"}
ABSENCE = {"contract_id": CONTRACT, "absence_type": "fr_rtt", "start_date": "2027-02-01",
           "start_moment": "middle-of-day", "end_date": "2027-02-02", "end_moment": "end-of-day"}
HIRE = {"first_name": "Jane", "last_name": "Doe", "personal_email": "jane.doe@example.com"}
CASES = [
    ("get_payroll_status", {"date": "202601"}),
    ("list_collaborators", PAGE),
    ("list_collaborators", {**PAGE, "email": "jane.doe@example.com"}),
    ("get_collaborator", {"collaborator_id": PERSON}),
    ("list_contracts", PAGE),
    ("list_contracts", {**PAGE, "include_in_progress": True}),
    ("list_contracts", {**PAGE, "include_in_progress": False}),
    ("get_contract", {"contract_id": CONTRACT}),
    ("list_contracts_fr", {**PAGE, "include_in_progress": True}),
    ("get_contract_fr", {"contract_id": CONTRACT}),
    ("list_worked_time", {**PAGE, "date": "202601"}),
    ("list_absences", PAGE),
    ("list_absences", {**PAGE, "contract_id": CONTRACT, "status": ["approved", "declined"],
                       "begin_date": "2026-10-12", "end_date": "2026-10-16"}),
    ("list_payslips", {"collaborator_id": PERSON}),
    ("list_meal_vouchers", {**PAGE, "date": "202601"}),
    ("list_accounting_entries", {"date": "202601"}),
    ("list_health_insurance_contracts", {}),
    ("list_provident_fund_contracts", {}),
    ("create_collaborator", HIRE),
    ("create_collaborator", {
        **HIRE, "other_name": "Smith",
        "personal_address": {"streetNumber": 1, "addressFirstLine": "Example street", "city": "Example",
                             "postCode": "00000", "country": "FR"},
        "birth_information": {"birthDate": "2000-01-01", "birthCountry": "FR"}, "personal_phone_number": "0000000000",
        "number_of_children": 0, "gender": "FEMALE"}),
    ("create_contract", {"collaborator_id": PERSON, "job_title": "Office manager", "start_date": "2027-02-01"}),
    ("create_absence", ABSENCE),
    ("cancel_absence", {"absence_id": OTHER, "comment": "Entered twice"}),
    ("cancel_absence", {"absence_id": OTHER}),
    ("set_health_insurance", {"contract_id": CONTRACT, "health_insurance_contract_ids": [OTHER]}),
    ("set_health_insurance", {"contract_id": CONTRACT, "health_insurance_contract_ids": [OTHER],
                              "employee_is_exempted": False}),
    ("set_provident_fund", {"contract_id": CONTRACT, "provident_fund_contract_ids": [OTHER]}),
]

SECRET = "must-not-come-out"
#: Tout ce que la référence permet à PayFit de mettre dans un salarié ou un contrat, et un champ qu'elle n'a pas encore.
WITHHELD = {name: SECRET for name in (
    "socialSecurityNumber", "temporaryTechnicalNumber", "bic", "iban", "nationalIdentificationNumber",
    "nationalIdentificationType", "nationality", "countryOfBirth", "birthName", "birthDate", "gender", "phoneNumbers",
    "addresses", "address", "city", "postalCode", "contactEmail", "annualGrossSalary", "motifRuptureDeContratDsn",
    "numeroSecuriteSociale", "numeroTechniqueTemporaire", "type", "payslipUrl", "aFieldAddedTomorrow")}


def _answer(function: str) -> dict:
    output = FUNCTIONS[function].get("output", {})
    return answer(200, {output["items"]: []} if "items" in output else {})


def _engine(function: str, arguments: dict, *answers):
    Draft202012Validator(FUNCTIONS[function]["input"]).validate(arguments)
    return play(DESCRIPTION, function, arguments, *(answers or (_answer(function),)),
                credential={"api_key": KEY}, settings={"company_id": COMPANY})


@pytest.fixture
def client():
    built = PayfitClient(api_key=KEY)
    slot = payfit_client._cred_key(KEY)
    payfit_client._COMPANY_IDS[slot] = COMPANY
    yield built
    payfit_client._COMPANY_IDS.pop(slot, None)


def _client_request(client, function: str, arguments: dict) -> dict:
    vendor = Vendor(_answer(function))
    client.session.mount("https://", vendor)
    arguments = dict(arguments)
    if function.endswith("_fr"):
        function, arguments["fr"] = function[:-3], True
    getattr(client, function)(**arguments)
    return sent(vendor.requests[0], BASE)


@pytest.mark.parametrize("function, arguments", CASES)
def test_the_description_sends_the_request_of_the_client(client, function, arguments):
    theirs = _client_request(client, function, arguments)
    _, vendor = _engine(function, arguments)
    assert len(vendor.requests) == 1
    ours = sent(vendor.requests[0], BASE)
    for part in ("method", "path"):
        assert ours[part] == theirs[part], part
    assert sorted(ours["query"]) == sorted(theirs["query"])
    assert (ours["body"] or None) == theirs["body"]
    assert ours["headers"]["authorization"] == theirs["headers"]["authorization"] == f"Bearer {KEY}"


def test_the_payslip_is_read_at_the_address_of_the_client_and_kept_as_a_pdf(client):
    """Le moteur Python ne rend pas de fichier : l'adresse se compare sur le gabarit."""
    arguments = {"collaborator_id": PERSON, "contract_id": CONTRACT, "payslip_id": OTHER}
    vendor = Vendor(answer(200, text="%PDF-1.4", headers={"Content-Type": "application/pdf"}))
    client.session.mount("https://", vendor)
    served = client.get_payslip(**arguments)
    function = FUNCTIONS["get_payslip"]
    assert sent(vendor.requests[0], BASE)["path"] == function["call"]["path"].format(**arguments)
    file = function["output"]["file"]
    assert file["from"] == "body" and file["types"] == {"pdf": [served["mimetype"]]}
    assert file["name"]["template"].format(**arguments) == served["filename"]


def test_every_function_is_compared_and_every_method_is_described_or_named():
    assert {name for name, _ in CASES} | {"get_company", "get_payslip"} == set(FUNCTIONS)
    methods = {n for n in dir(PayfitClient) if not n.startswith("_") and callable(getattr(PayfitClient, n))}
    assert methods - {n.removesuffix("_fr") for n in FUNCTIONS} == LEFT_TO_THE_CLIENT


def test_the_company_is_read_under_the_address_of_the_account_with_a_final_slash():
    result, vendor = _engine("get_company", {}, answer(200, {"id": COMPANY, "country": "FR", **WITHHELD}))
    assert sent(vendor.requests[0], BASE)["path"] == "/"
    assert result["id"] == COMPANY and "aFieldAddedTomorrow" not in result


def test_the_company_id_is_a_setting_of_the_account_never_an_argument():
    assert [s["name"] for s in DESCRIPTION["connector"]["settings"]] == ["company_id"]
    assert not any("company_id" in f["input"]["properties"] for f in FUNCTIONS.values())
    assert DESCRIPTION["connector"]["probe"] == {"function": "get_company", "non_empty": ["id"]}


@pytest.mark.parametrize("function, arguments", [c for c in CASES if FUNCTIONS[c[0]]["class"] == "read"])
def test_no_withheld_field_comes_out(function, arguments):
    output = FUNCTIONS[function]["output"]
    if function == "list_accounting_entries":
        return
    kept = {"id": "i-0", "contractId": "c-0"}
    record = {**WITHHELD, **{k: v for k, v in kept.items() if k in output["projection"]}}
    result, _ = _engine(function, arguments, answer(200, {output["items"]: [record]} if "items" in output else record))
    assert SECRET not in json.dumps(result), function


def test_a_projection_is_the_only_way_out_and_keep_is_never_relied_on():
    for name, function in FUNCTIONS.items():
        output = function.get("output")
        assert "keep" not in (output or {}), name
        if function["class"] == "read":
            assert "projection" in output or name in ("get_payslip", "list_accounting_entries"), name


def test_an_accounting_entry_loses_the_name_and_keeps_its_contract():
    entry = {"accountId": "641100", "debit": 10, "credit": None, "contractId": CONTRACT, "employeeFullName": SECRET}
    result, _ = _engine("list_accounting_entries", {"date": "202601"}, answer(200, [entry, dict(entry)]))
    assert SECRET not in json.dumps(result)
    assert json.dumps(result).count(CONTRACT) == 2


def test_the_next_page_is_followed_by_the_token_of_the_service():
    pages = [answer(200, {"collaborators": [{"id": "p-1"}], "meta": {"nextPageToken": "t-2", "count": 2}}),
             answer(200, {"collaborators": [{"id": "p-2"}], "meta": {"nextPageToken": None, "count": 2}})]
    result, vendor = play(DESCRIPTION, "list_collaborators", {"all_pages": True}, *pages,
                          credential={"api_key": KEY}, settings={"company_id": COMPANY})
    assert [i["id"] for i in result["items"]] == ["p-1", "p-2"] and result["next_cursor"] is None
    assert sent(vendor.requests[1], BASE)["query"] == [["nextPageToken", "t-2"]]


def test_every_write_is_confirmed_and_nothing_else_is():
    assert {n: f.get("effect") for n, f in FUNCTIONS.items() if f["class"] != "read"} == WRITES
    for name in WRITES:
        assert FUNCTIONS[name]["class"] == "sensitive" and FUNCTIONS[name]["confirm"]["summary"], name
    for name, function in FUNCTIONS.items():
        assert (function["call"]["method"] == "GET") is (name not in WRITES), name


def test_an_argument_about_a_person_is_personal():
    about = {"collaborator_id", "contract_id", "email", "absence_type", "comment", "employee_is_exempted"}
    for name, function in FUNCTIONS.items():
        for argument, schema in function["input"]["properties"].items():
            if argument in about or name == "create_collaborator":
                assert schema.get("personal") is True, (name, argument)


@pytest.mark.parametrize("absence_type", [
    "fr_maladie_ordinaire", "fr_maladie_professionnelle", "fr_accident_travail", "fr_maternite", "fr_pathologique",
    "fr_conjoint_malade_ou_hospitalise", "fr_handicap_enfant", "es_visita_medica", "es_baja_medica", "uk_sick_leave",
    "fr_ceremonie_enfant_communion_solennelle", "es_huelga"])
def test_an_absence_that_tells_of_health_religion_or_a_strike_is_never_taken(absence_type):
    assert list(Draft202012Validator(FUNCTIONS["create_absence"]["input"]).iter_errors({**ABSENCE, "absence_type": absence_type}))


@pytest.mark.parametrize("function, arguments", [
    ("get_payroll_status", {"date": "2026-01"}),
    ("get_payroll_status", {"date": "202613"}),
    ("get_collaborator", {"collaborator_id": "../payslips"}),
    ("list_contracts", {"limit": 51}),
    ("create_absence", {k: v for k, v in ABSENCE.items() if k != "end_moment"}),
    ("create_collaborator", {**HIRE, "invite_collaborator": True}),
    ("create_collaborator", {**HIRE, "social_security_number": "0" * 15}),
    ("set_health_insurance", {"contract_id": CONTRACT, "health_insurance_contract_ids": []}),
])
def test_what_payfit_would_refuse_is_refused_before_the_call(function, arguments):
    assert list(Draft202012Validator(FUNCTIONS[function]["input"]).iter_errors(arguments))


@pytest.mark.parametrize("function, arguments, status, code, marks", [
    ("list_collaborators", {}, 401, "key_refused", "credential_rejected"),
    ("list_absences", {}, 403, "forbidden", None),
    ("get_contract", {"contract_id": CONTRACT}, 404, "not_found", None),
    ("list_accounting_entries", {"date": "202601"}, 404, "month_not_published", None),
    ("list_collaborators", {}, 429, "rate_limited", None),
])
def test_a_refusal_is_named_and_only_a_refused_key_marks_the_account(monkeypatch, function, arguments, status, code, marks):
    monkeypatch.setattr(transport, "_sleep", lambda _: None)  # le moteur rejoue une lecture refusée par un 429
    refusal = answer(status, {"error": "refused"})
    with pytest.raises(engine.Refused) as refused:
        _engine(function, arguments, *[refusal] * 10)
    assert (refused.value.code, refused.value.marks_account) == (code, marks)
