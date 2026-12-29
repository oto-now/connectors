"""`google_drive_files` : les fonctions de `google_drive`, sur les seuls fichiers que la personne ouvre à l'application.

Le format ne sait pas inclure une description dans une autre : les deux fichiers YAML répètent leurs fonctions communes, et
ces essais les comparent, pour qu'une correction faite dans l'un ne manque pas à l'autre. Ne diffèrent que l'accès (un seul
droit, `drive.file`, sans niveaux), `list_shared_drives`, que Google refuse à ce droit, et les textes qui disent ce que la
personne voit. Les fonctions propres à ce connecteur s'essaient dans `tests/test_google_drive_move.py`. Puis le refus d'un
fichier non choisi, joué par le moteur contre un faux tiers, sans réseau.
"""
from __future__ import annotations

import pytest
import yaml

from engine_fake import Vendor, answer, session
from fabrique.descriptions import CONNECTORS, check
from oto.connectors import descriptions, engine

SCOPES = ["https://www.googleapis.com/auth/drive.file", "openid", "email"]
FILE = "1AbCdEfGhIjKlMnOpQrStUvWxYz012345"

# Les fonctions dont la description, ou celle d'un argument, dit la limite aux fichiers ouverts ; ailleurs, mot pour mot celle de `google_drive`.
OWN_DESCRIPTION = {"list_files", "get_file", "create_folder", "upload_file"}
# Les fonctions propres à ce connecteur, essayées dans `tests/test_google_drive_move.py`.
OWN_FUNCTIONS = {"move_file", "get_access", "list_shared_drive_access", "move_file_to_shared_drive"}
OWN_ARGUMENTS = {"file_id", "drive_id", "add_parent_id", "parent_ids"}


def _load(name: str) -> dict:
    return yaml.safe_load((CONNECTORS / name / "connector.yaml").read_text(encoding="utf-8"))


WHOLE, CHOSEN = _load("google_drive"), _load("google_drive_files")
WHOLE_FUNCTIONS = {f["name"]: f for f in WHOLE["functions"]}
CHOSEN_FUNCTIONS = {f["name"]: f for f in CHOSEN["functions"]}


def _shape(function: dict) -> dict:
    """La fonction sans ses droits ni les textes qui peuvent différer : tout le reste doit être égal."""
    shape = {key: value for key, value in function.items() if key not in ("scopes", "description", "input", "refusals")}
    properties = function["input"]["properties"]
    shape["input"] = {**function["input"], "properties": {name: _argument(name, schema) for name, schema in properties.items()}}
    shape["refusals"] = [{key: value for key, value in refusal.items() if not (key == "message" and refusal["when"] == 404)}
                         for refusal in function.get("refusals", [])]
    return shape


def _argument(name: str, schema: dict) -> dict:
    if name not in OWN_ARGUMENTS:
        return schema
    bare = {key: value for key, value in schema.items() if key != "description"}
    return {**bare, "items": _argument("file_id", schema["items"])} if "items" in schema else bare


def test_it_passes_the_fabrique():
    check(CHOSEN, CONNECTORS / "google_drive_files" / "connector.yaml")


def test_it_serves_every_function_of_google_drive_but_the_shared_drives():
    assert [f["name"] for f in WHOLE["functions"] if f["name"] not in {"list_shared_drives", "move_file"}] == [
        f["name"] for f in CHOSEN["functions"] if f["name"] not in OWN_FUNCTIONS]
    assert len(CHOSEN_FUNCTIONS) == 20


@pytest.mark.parametrize("name", sorted(CHOSEN_FUNCTIONS.keys() - OWN_FUNCTIONS))
def test_a_shared_function_never_diverges_from_google_drive(name):
    whole, chosen = WHOLE_FUNCTIONS[name], CHOSEN_FUNCTIONS[name]
    assert _shape(chosen) == _shape(whole)
    assert (chosen["description"] != whole["description"]) == (name in OWN_DESCRIPTION)


def test_the_connector_differs_by_its_access_alone():
    own = {"name", "label", "namespace", "version", "auth", "errors"}
    assert {k: v for k, v in CHOSEN["connector"].items() if k not in own} == {k: v for k, v in WHOLE["connector"].items() if k not in own}
    access = {"access_levels", "scope_implies", "scopes", "identity", "revoke"}
    whole, chosen = WHOLE["connector"]["auth"], CHOSEN["connector"]["auth"]
    assert {k: v for k, v in chosen.items() if k not in access} == {k: v for k, v in whole.items() if k not in access}
    # Un refus de plus : celui d'un fichier que la personne n'a pas ouvert à l'application.
    not_opened = [error for error in CHOSEN["connector"]["errors"] if error.get("body", {}).get("equals") == ["appNotAuthorizedToFile"]]
    assert [error["code"] for error in not_opened] == ["not_found"]
    shared = [error for error in CHOSEN["connector"]["errors"] if error not in not_opened]
    said = [{k: v for k, v in error.items() if k != "message"} for error in shared]
    assert said == [{k: v for k, v in error.items() if k != "message"} for error in WHOLE["connector"]["errors"]]
    for mine, theirs in zip(shared, WHOLE["connector"]["errors"]):
        assert (mine["message"] != theirs["message"]) == (mine["code"] in ("scope_missing", "not_found")), mine["code"]


def test_a_single_scope_without_levels_and_the_identity_of_the_other_google_consents():
    auth, sheets = CHOSEN["connector"]["auth"], _load("google_sheets")["connector"]["auth"]
    assert auth["scopes"] == SCOPES and "access_levels" not in auth
    assert not [f["name"] for f in CHOSEN["functions"] if "scopes" in f]
    assert (auth["identity"], auth["revoke"]) == (sheets["identity"], sheets["revoke"])


def test_no_text_sends_to_a_function_or_a_level_it_has_not():
    text = yaml.safe_dump(CHOSEN, allow_unicode=True)
    assert "list_shared_drives" not in text and "at a level" not in text and "drive.readonly" not in text


def test_the_list_says_its_limit():
    said = CHOSEN_FUNCTIONS["list_files"]["description"]
    assert "only those the person selected or that this connector created" in said and "ask the person to select it" in said


@pytest.mark.parametrize("name", sorted(n for n, f in CHOSEN_FUNCTIONS.items() if "{" in f["call"]["path"] or "parent_ids" in f["input"]["properties"]))
def test_every_404_has_the_person_select_the_file(name):
    messages = [r["message"] for r in CHOSEN_FUNCTIONS[name]["refusals"] if r["when"] == 404]
    assert len(messages) == 1
    assert "opened to this application" in messages[0] and "select" in messages[0]


def test_a_file_that_was_not_selected_is_refused_with_the_way_out():
    vendor = Vendor(answer(404, {"error": {"code": 404, "message": f"File not found: {FILE}."}}))
    with pytest.raises(engine.Refused) as raised:
        engine.call(descriptions.load("google_drive_files"), "get_file", {"file_id": FILE}, credential={}, token="ya29.test-token-not-real",
                    session=session(vendor))
    assert (raised.value.code, raised.value.retryable) == ("file_not_found", False)
    assert "Ask them to select it" in str(raised.value)


def test_a_file_the_application_may_not_open_answers_as_a_file_that_was_not_selected():
    vendor = Vendor(answer(403, {"error": {"code": 403, "errors": [{"domain": "global", "reason": "appNotAuthorizedToFile"}]}}))
    with pytest.raises(engine.Refused) as raised:
        engine.call(descriptions.load("google_drive_files"), "get_file", {"file_id": FILE}, credential={}, token="ya29.test-token-not-real",
                    session=session(vendor))
    assert (raised.value.code, raised.value.retryable) == ("not_found", False)
    assert "Ask the person to select the file" in str(raised.value)
