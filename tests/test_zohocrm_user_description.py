"""La description `zohocrm_user` : les lectures de `zohocrm`, chaque personne avec son compte, jouée par le moteur.

Chaque exemple envoie la requête de `zohocrm`, à la région de l'application. Les droits demandés sont exactement ceux des
fonctions, module par module, et ceux qui disent qui se connecte. Non essayé avec un vrai Zoho.
"""
from __future__ import annotations

import jsonschema
import pytest

import engine_fake
from engine_fake import answer, sent
from oto.connectors import descriptions, engine
from oto.connectors.engine import tokens, transport

KEY = {"client_id": "test-client-id-not-real", "client_secret": "test-client-secret-not-real",
       "refresh_token": "test-refresh-token-not-real"}
TOKEN = "test-access-token-not-real"
WRITES = {"create_record", "update_record", "create_note"}
MODULE_FUNCTIONS = {"list_fields", "list_records", "get_record", "search_records", "list_notes"}
# Le droit de chaque chose lue, tel que Zoho le documente ; `users` et `org` ne servent qu'au consentement.
FUNCTION_SCOPES = {"ZohoCRM.settings.modules.READ", "ZohoCRM.settings.fields.READ", "ZohoCRM.modules.notes.READ",
                   "ZohoCRM.coql.READ", "ZohoSearch.securesearch.READ"}
CONSENT_SCOPES = {"ZohoCRM.users.READ", "ZohoCRM.org.READ"}
PERSON, SHARED = descriptions.load("zohocrm_user"), descriptions.load("zohocrm")
FUNCTIONS = {f["name"]: f for f in PERSON["functions"]}


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    monkeypatch.setattr(transport, "_sleep", lambda seconds: None)
    monkeypatch.setattr(tokens, "TOKENS", tokens.TokenCache())


def _sent(description, function, arguments, answers, **account):
    vendor = engine_fake.Vendor(*answers)
    engine.call(description, function, arguments, session=engine_fake.session(vendor), **account)
    return sent(vendor.requests[-1])


def test_it_serves_the_reads_of_zohocrm_and_no_write():
    assert set(FUNCTIONS) == {f["name"] for f in SHARED["functions"]} - WRITES
    assert {f["class"] for f in FUNCTIONS.values()} == {"read"}
    assert {name for name, f in FUNCTIONS.items() if f["call"]["method"] != "GET"} == {"query_coql"}


@pytest.mark.parametrize("region", ["com", "eu"])
@pytest.mark.parametrize("name, example", [(f["name"], e["input"]) for f in PERSON["functions"] for e in f["examples"]])
def test_an_example_sends_the_request_of_zohocrm(name, example, region):
    ok = answer(200, {"data": []})
    ours = _sent(PERSON, name, example, [ok], credential={}, token=TOKEN, settings={"region": region})
    theirs = _sent(SHARED, name, example, [answer(200, {"access_token": TOKEN, "expires_in": 3600}), ok], credential=KEY,
                   settings={"data_center": region})
    assert ours == theirs


def test_the_scopes_are_one_read_per_module_served_and_no_wider():
    scopes = PERSON["connector"]["auth"]["scopes"]
    modules = FUNCTIONS["list_records"]["input"]["properties"]["module"]["enum"]
    assert set(scopes) == {f"ZohoCRM.modules.{m.lower()}.READ" for m in modules} | FUNCTION_SCOPES | CONSENT_SCOPES
    assert len(scopes) == len(set(scopes))
    assert all(scope.endswith(".READ") for scope in scopes) and "ZohoCRM.modules.READ" not in scopes


@pytest.mark.parametrize("name", sorted(MODULE_FUNCTIONS))
@pytest.mark.parametrize("module", ["Vendors", "CustomModule1", "users", "settings", "Leads/search", "leads"])
def test_another_module_is_refused(name, module):
    schema = FUNCTIONS[name]["input"]
    example = {**FUNCTIONS[name]["examples"][0]["input"], "module": module}
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(example, schema)


def test_the_identity_is_the_person_who_consents():
    """Sans `type=CurrentUser`, Zoho rend les utilisateurs de l'organisation : le premier serait quelqu'un d'autre."""
    identity = PERSON["connector"]["auth"]["identity"]
    assert identity["query"] == {"type": "CurrentUser"}
    assert (identity["path"], identity["subject"], identity["organization"]["path"]) == ("users.0.email", "users.0.zuid", "org.zgid")


def test_each_person_holds_their_own_account():
    assert PERSON["connector"]["modes"] == ["byo_user"] and "credential" not in PERSON["connector"]
