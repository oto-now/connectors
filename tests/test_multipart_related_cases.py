"""Les cas communs du corps multipart/related (`connectors/_cases/multipart_related.yaml`), côté Python, une ligne par cas ;
puis les requêtes du dépôt d'un fichier dans Drive (`google_drive.upload_file`) et du remplacement de son contenu
(`google_drive.update_file_content`), au corps exact.

Le moteur de la lib n'exécute pas `call.multipart` : il refuse la fonction avant tout envoi (`Unsupported`). Les cas se
vérifient ici contre une référence bâtie à côté du moteur : la même fonction sans `files` ni `multipart`, envoyée par le
moteur à un faux tiers, donne le chemin, la query, les en-têtes et le JSON de la première partie (`{}` sans corps) ; le
fichier du faux magasin forme la seconde, sous la frontière du cas. Un appel refusé l'est pour un identifiant inconnu
(`not_found`). Le paquet de l'hôte joue les mêmes cas, sortis par la fabrique dans `ts/src/multipart-related-cases.ts`,
contre son moteur. Les fonctions refusées le sont par la fabrique (règle 30), avec leur code.
"""
from __future__ import annotations

import copy
import re

import pytest
from jsonschema import Draft202012Validator

import engine_fake
from fabrique import multipart_related_cases
from fabrique.descriptions import CONNECTORS, MULTIPART_REFUSALS, DescriptionError, check_rules, load, multipart_refusal
from oto.connectors import engine

LOADED = multipart_related_cases.load()
FUNCTIONS = {function["name"]: function for function in LOADED.description.data["functions"]}
WHERE = "connectors/_cases/multipart_related.yaml"
DRIVE = load(CONNECTORS / "google_drive" / "connector.yaml").data
DRIVE_FUNCTIONS = {function["name"]: function for function in DRIVE["functions"]}


def _reference(description: dict, function: dict, given: dict, store: dict, boundary: str) -> dict:
    """Ce que doit faire l'hôte, par référence : le refus de l'appel, ou la requête que le moteur envoie pour la même
    fonction sans fichier, son corps JSON devenu la première partie et le fichier la seconde."""
    argument = multipart_related_cases.file_argument(function)
    if given[argument] not in store:
        return {"refusal": "not_found"}
    plain = copy.deepcopy(function)
    del plain["call"]["files"], plain["call"]["multipart"]
    arguments = {key: value for key, value in given.items() if key != argument}
    vendor = engine_fake.Vendor(engine_fake.answer(200, {}))
    fields = {field["name"]: "test-key-not-real" for field in description["connector"].get("credential", [])}
    # Une connexion d'une personne (`oauth2_user`) signe avec le jeton que passe l'hôte, au niveau qui sert la fonction.
    consent = {"token": "test-token-not-real", "access_level": "full"} if description["connector"]["auth"]["kind"] == "oauth2_user" else {}
    engine.call({**description, "functions": [plain]}, plain["name"], arguments, credential=fields,
                session=engine_fake.session(vendor), **consent)
    (request,) = vendor.requests
    parts = engine_fake.sent(request, description["connector"]["base_url"])
    placed = engine_fake.placed(parts)
    lines = multipart_related_cases.related_lines(boundary, placed["body"] or {}, store[given[argument]])
    return {"url": parts["url"], "request": {"path": placed["path"], "query": placed["query"], "headers": placed["headers"],
                                             "content_type": multipart_related_cases.content_type(boundary), "body": lines}}


@pytest.mark.parametrize("case", LOADED.cases, ids=[case["name"] for case in LOADED.cases])
def test_multipart_related_case(case):
    function = case["function"]
    assert Draft202012Validator(function["input"]).is_valid(case["input"])
    reference = _reference(LOADED.description.data, function, case["input"], LOADED.files, case.get("boundary", "unused"))
    if "refusal" in case:
        assert reference == {"refusal": case["refusal"]}
    else:
        assert reference["request"] == case["request"]


@pytest.mark.parametrize("function", LOADED.description.data["functions"], ids=list(FUNCTIONS))
def test_the_python_engine_refuses_the_function_before_anything_is_sent(function):
    case = next(case for case in LOADED.cases if case["function"]["name"] == function["name"])
    vendor = engine_fake.Vendor()
    with pytest.raises(engine.Unsupported, match=r"call\.multipart"):
        engine.call(LOADED.description.data, function["name"], case["input"], credential={"api_key": "test-key-not-real"},
                    session=engine_fake.session(vendor))
    assert vendor.requests == []


def test_the_exact_body_ends_each_line_with_crlf_and_keeps_a_lf_in_the_file():
    case = next(case for case in LOADED.cases if case["name"] == "empty_metadata")
    assert multipart_related_cases.body_text(case["request"]["body"]) == (
        "--case-boundary-4\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{}\r\n"
        "--case-boundary-4\r\nContent-Type: text/csv\r\n\r\nid,amount\n1,10\n2,20\n\r\n--case-boundary-4--\r\n")


def test_every_call_refusal_has_a_case():
    assert {case["refusal"] for case in LOADED.cases if "refusal" in case} == set(multipart_related_cases.CALL_REFUSALS)


@pytest.mark.parametrize("rejected", LOADED.rejected, ids=[rejected["name"] for rejected in LOADED.rejected])
def test_rejected_input_is_refused_by_the_schema(rejected):
    assert not Draft202012Validator(FUNCTIONS[rejected["function"]]["input"]).is_valid(rejected["input"])


@pytest.mark.parametrize("refused", LOADED.refused, ids=[refused["name"] for refused in LOADED.refused])
def test_refused_function_is_refused_by_rule_30(refused):
    function = refused["function"]
    code, _reason = multipart_refusal(function)
    assert code == refused["refusal"]
    expected = f"function {function['name']}: call.multipart: {code}: "
    with pytest.raises(DescriptionError, match=re.escape(expected)):
        check_rules(multipart_related_cases.alone(LOADED, function), WHERE)


def test_every_refusal_has_a_refused_function_in_order():
    assert MULTIPART_REFUSALS == ("multipart_without_files", "multipart_related_file_count",
                                  "multipart_related_file_optional")
    assert [refused["refusal"] for refused in LOADED.refused] == list(MULTIPART_REFUSALS)


def test_a_case_body_the_fabrique_refuses(tmp_path):
    """Un corps qui n'est pas exactement celui de ses métadonnées et de son fichier (ici, une espace dans le JSON) fait
    refuser le fichier de cas."""
    text = multipart_related_cases.CASES.read_text(encoding="utf-8")
    broken = text.replace("'{\"indexable\":true,\"name\":\"report.pdf\"}'", "'{\"indexable\": true,\"name\":\"report.pdf\"}'", 1)
    assert broken != text
    path = tmp_path / "multipart_related.yaml"
    path.write_text(broken, encoding="utf-8")
    with pytest.raises(DescriptionError, match="case optional_metadata_absent: body must be the nine lines"):
        multipart_related_cases.load(path)


def test_typescript_carries_the_flag_and_the_exact_body():
    source = multipart_related_cases.typescript_source(LOADED)
    assert '    files: {"media": "file"},\n    multipart: "related",\n' in source
    assert ('      body: "--case-boundary-4\\r\\nContent-Type: application/json; charset=UTF-8\\r\\n\\r\\n{}\\r\\n'
            '--case-boundary-4\\r\\nContent-Type: text/csv\\r\\n\\r\\nid,amount\\n1,10\\n2,20\\n\\r\\n'
            '--case-boundary-4--\\r\\n",\n') in source
    assert "export const multipartRelatedRefusedFunctions: readonly MultipartRelatedRefusedFunction[]" in source


# --- google_drive : le dépôt d'un fichier, et l'adresse des autres fonctions --------------------------------------------

def test_google_drive_upload_file_sends_the_exact_related_body():
    """La requête enregistrée : l'adresse de dépôt sous l'hôte seul, les métadonnées en JSON, puis le fichier."""
    store = {"t-contract": {"name": "contract.pdf", "type": "application/pdf", "text": "%PDF-1.7 signé"}}
    given = {"file": "t-contract", "name": "Contrat signé.pdf", "parent_ids": ["1AbCdEfGhIjKlMnOpQrStUvWxYz012345"]}
    function = DRIVE_FUNCTIONS["upload_file"]
    assert Draft202012Validator(function["input"]).is_valid({**given, "file": "0b3f6c1e-5a2d-4e8f-9c7b-1a2b3c4d5e6f"})
    reference = _reference(DRIVE, function, given, store, "oto-drive-1")
    assert reference["url"] == "https://www.googleapis.com/upload/drive/v3/files"
    assert reference["request"]["query"] == [["uploadType", "multipart"], ["supportsAllDrives", "true"],
                                             ["fields", "id,name,mimeType,parents,webViewLink"]]
    assert reference["request"]["content_type"] == 'multipart/related; boundary=oto-drive-1; type="application/json"'
    assert multipart_related_cases.body_text(reference["request"]["body"]) == (
        "--oto-drive-1\r\n"
        "Content-Type: application/json; charset=UTF-8\r\n"
        "\r\n"
        '{"name":"Contrat signé.pdf","parents":["1AbCdEfGhIjKlMnOpQrStUvWxYz012345"]}\r\n'
        "--oto-drive-1\r\n"
        "Content-Type: application/pdf\r\n"
        "\r\n"
        "%PDF-1.7 signé\r\n"
        "--oto-drive-1--\r\n")


def test_google_drive_update_file_content_sends_the_exact_related_body():
    """Le remplacement d'un contenu : l'adresse du fichier lui-même en PATCH, une nouvelle révision gardée, des
    métadonnées vides (nom, dossier et partages restent), puis le fichier."""
    store = {"t-contract": {"name": "contract.docx",
                            "type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                            "text": "PK docx v2"}}
    given = {"file_id": "1AbCdEfGhIjKlMnOpQrStUvWxYz012345", "file": "t-contract"}
    function = DRIVE_FUNCTIONS["update_file_content"]
    assert Draft202012Validator(function["input"]).is_valid({**given, "file": "0b3f6c1e-5a2d-4e8f-9c7b-1a2b3c4d5e6f"})
    assert function["call"]["method"] == "PATCH"
    assert multipart_refusal(function) is None
    reference = _reference(DRIVE, function, given, store, "oto-drive-2")
    assert reference["url"] == "https://www.googleapis.com/upload/drive/v3/files/1AbCdEfGhIjKlMnOpQrStUvWxYz012345"
    assert reference["request"]["query"] == [["uploadType", "multipart"], ["supportsAllDrives", "true"],
                                             ["keepRevisionForever", "true"],
                                             ["fields", "id,name,mimeType,version,modifiedTime,webViewLink"]]
    assert reference["request"]["content_type"] == 'multipart/related; boundary=oto-drive-2; type="application/json"'
    assert multipart_related_cases.body_text(reference["request"]["body"]) == (
        "--oto-drive-2\r\n"
        "Content-Type: application/json; charset=UTF-8\r\n"
        "\r\n"
        "{}\r\n"
        "--oto-drive-2\r\n"
        "Content-Type: application/vnd.openxmlformats-officedocument.wordprocessingml.document\r\n"
        "\r\n"
        "PK docx v2\r\n"
        "--oto-drive-2--\r\n")


def test_google_drive_update_file_content_destroys_and_is_confirmed():
    function = DRIVE_FUNCTIONS["update_file_content"]
    assert (function["class"], function["effect"]) == ("sensitive", "destroy")
    assert "{file_id}" in function["confirm"]["summary"]
    assert "keeps its id" in function["description"]
    assert "Google does not refuse a Google Docs, Sheets or Slides file" in function["description"]


def test_every_sensitive_google_drive_function_says_its_effect():
    """Un hôte qui sert les fonctions sensibles par effet refuse celle qui ne le dit pas : partager envoie l'accès à
    un tiers, comme la réponse à un commentaire, qui notifie son auteur ; la corbeille, le retrait d'un accès et le
    remplacement d'un contenu détruisent."""
    effects = {name: function.get("effect") for name, function in DRIVE_FUNCTIONS.items()
               if function["class"] == "sensitive"}
    assert effects == {"trash_file": "destroy", "share_file": "send", "delete_permission": "destroy",
                       "update_file_content": "destroy", "reply_comment": "send"}
    for name in effects:
        assert "summary" in DRIVE_FUNCTIONS[name]["confirm"], name


@pytest.mark.parametrize("name", ["upload_file", "update_file_content"])
def test_google_drive_upload_functions_are_full_level_only(name):
    levels = DRIVE["connector"]["auth"]["access_levels"]
    function = DRIVE_FUNCTIONS[name]
    assert function["scopes"] == ["https://www.googleapis.com/auth/drive"]
    assert levels["full"]["scopes"] == [*function["scopes"], "openid", "email"]
    assert not set(function["scopes"]) <= set(levels["read"]["scopes"])


@pytest.mark.parametrize("name,given", [
    ("upload_file", {"file": "t-contract", "name": "contract.pdf"}),
    ("update_file_content", {"file_id": "1AbCdEfGhIjKlMnOpQrStUvWxYz012345", "file": "t-contract"}),
])
def test_the_python_engine_refuses_google_drive_uploads(name, given):
    vendor = engine_fake.Vendor()
    with pytest.raises(engine.Unsupported, match=r"call\.multipart"):
        engine.call(DRIVE, name, given, credential={},
                    token="test-token-not-real", access_level="full", session=engine_fake.session(vendor))
    assert vendor.requests == []


def test_google_drive_paths_keep_their_address_under_the_host_alone():
    """`base_url` est l'hôte seul : chaque fonction garde l'adresse qu'elle avait sous `/drive/v3`, le dépôt et le
    remplacement d'un contenu seuls vivent sous `/upload/drive/v3`."""
    assert DRIVE["connector"]["base_url"] == "https://www.googleapis.com"
    for name, function in DRIVE_FUNCTIONS.items():
        prefix = "/upload/drive/v3/" if name in ("upload_file", "update_file_content") else "/drive/v3/"
        assert function["call"]["path"].startswith(prefix), name
