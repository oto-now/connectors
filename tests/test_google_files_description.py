"""Les fichiers de Google : `gmail.get_attachment`, `google_drive.download_file` et `export_file`.

Chacune rend un fichier (`output.file`) dont la réponse ne dit pas le nom : Gmail rend `{attachmentId, size, data}`,
Drive ne nomme pas toujours le contenu qu'il rend. Le gabarit du nom finit donc par `{file_name}`, que l'agent recopie
d'une autre réponse (docs/conception/fichiers.md, « Un nom recopié par l'agent »). Chaque fonction est jouée ici sur une
réponse enregistrée, par `oto.connectors.files.file_output` et la table générée (`oto/connectors/declared.py`) : une
pièce jointe binaire, un PDF téléchargé, un Google Doc exporté en texte. Aucun appel réel.
"""
from __future__ import annotations

import base64
import copy
import io

import pytest
import requests
import yaml
from requests.adapters import HTTPAdapter
from urllib3.response import HTTPResponse

from fabrique import python
from fabrique.descriptions import CONNECTORS, check
from fabrique.typescript import function_source
from oto.connectors.declared import DECLARED
from oto.connectors.files import FileOutputError, file_output

GMAIL = CONNECTORS / "gmail" / "connector.yaml"
DRIVE = CONNECTORS / "google_drive" / "connector.yaml"
GMAIL_BASE = "https://gmail.googleapis.com/gmail/v1"
DRIVE_BASE = "https://www.googleapis.com"
# Les premiers octets d'un PNG : un contenu binaire, qui n'est pas de l'UTF-8.
PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489")
PDF = b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"
DOC_TEXT = "﻿Meeting notes\r\n\r\nNext steps: send the contract.\r\n".encode("utf-8")
FILE_NAME = {"type": "string", "minLength": 1, "maxLength": 255, "personal": True}


def _description(path) -> dict:
    return copy.deepcopy(yaml.safe_load(path.read_text(encoding="utf-8")))


def _fn(description: dict, name: str) -> dict:
    return next(f for f in description["functions"] if f["name"] == name)


def _answer(status: int, headers: dict, body: bytes, url: str) -> requests.Response:
    """Une réponse enregistrée, lue en flux comme celle que reçoit le client."""
    raw = HTTPResponse(body=io.BytesIO(body), headers=headers, status=status, preload_content=False,
                       decode_content=False, enforce_content_length=False)
    return HTTPAdapter().build_response(requests.Request("GET", url).prepare(), raw)


def _gmail_attachment(file_name: str, content: bytes = PNG):
    data = base64.urlsafe_b64encode(content).decode().rstrip("=")
    body = ('{"attachmentId": "ANGjdJ8exampleAttachmentId0001", "size": %d, "data": "%s"}' % (len(content), data)).encode()
    answer = _answer(200, {"Content-Type": "application/json; charset=UTF-8"}, body,
                     f"{GMAIL_BASE}/users/me/messages/18f2a3b4c5d6e7f8/attachments/ANGjdJ8exampleAttachmentId0001")
    args = {"message_id": "18f2a3b4c5d6e7f8", "attachment_id": "ANGjdJ8exampleAttachmentId0001", "file_name": file_name}
    return file_output("gmail", "get_attachment", answer=answer, args=args, session=requests.Session(), base_url=GMAIL_BASE)


def _drive(function: str, headers: dict, body: bytes, **args):
    answer = _answer(200, headers, body, f"{DRIVE_BASE}/drive/v3/files/{args['file_id']}")
    return file_output("google_drive", function, answer=answer, args=args, session=requests.Session(), base_url=DRIVE_BASE)


# --- Les descriptions ----------------------------------------------------------------------------------------------


def test_both_descriptions_pass_the_fabrique():
    gmail, drive = _description(GMAIL), _description(DRIVE)
    check(gmail, GMAIL)
    check(drive, DRIVE)


@pytest.mark.parametrize("path, name", [(GMAIL, "get_attachment"), (DRIVE, "download_file"), (DRIVE, "export_file")])
def test_each_file_is_read_at_level_read_and_named_by_the_copied_name(path, name):
    function = _fn(_description(path), name)
    assert function["class"] == "read"
    read_scope = _description(path)["connector"]["auth"]["access_levels"]["read"]["scopes"]
    # Le consentement demande en plus l'identité, qu'aucune fonction n'exige.
    assert [*function["scopes"], "openid", "email"] == read_scope
    assert function["input"]["properties"]["file_name"] | {"description": None} == FILE_NAME | {"description": None}
    assert "file_name" in function["input"]["required"]
    assert function["output"]["file"]["name"] == {"template": "{file_name}"}
    assert "file of yours" in function["description"] and "Never the bytes" in function["description"]


def test_gmail_keeps_its_types_to_documents_images_archives_and_plain_text():
    types = _fn(_description(GMAIL), "get_attachment")["output"]["file"]["types"]
    assert sorted(types) == sorted(["pdf", "docx", "xlsx", "pptx", "odt", "ods", "csv", "txt", "png", "jpg", "jpeg",
                                    "gif", "webp", "zip"])


def test_the_drive_calls():
    drive = _description(DRIVE)
    download, export = _fn(drive, "download_file"), _fn(drive, "export_file")
    assert download["call"] == {"method": "GET", "path": "/drive/v3/files/{file_id}",
                                "constants": {"query": {"alt": "media", "supportsAllDrives": True}}}
    assert export["call"] == {"method": "GET", "path": "/drive/v3/files/{file_id}/export", "query": {"mimeType": "mime_type"}}
    assert export["output"]["file"]["max_bytes"] == 10_485_760 and "10 MB" in export["description"]
    assert set(export["output"]["file"]["types"]) == {"txt", "csv", "pdf", "docx", "xlsx", "pptx"}
    assert {export["output"]["file"]["types"][e][0] for e in export["output"]["file"]["types"]} == set(
        export["input"]["properties"]["mime_type"]["enum"])


def test_the_python_table_and_the_typescript_output_carry_the_files():
    for path, connector, names in ((GMAIL, "gmail", ["get_attachment"]), (DRIVE, "google_drive", ["download_file", "export_file"])):
        checked = check(_description(path), path)
        table = python.declared([checked])[connector]
        assert DECLARED[connector] == table, "oto/connectors/declared.py is out of date: run `python -m fabrique`"
        functions = {f["name"]: f for f in checked.data["functions"]}
        for name in names:
            source = function_source(connector, functions[name])
            assert 'name: { template: "{file_name}" }' in source, name


# --- Une réponse enregistrée par fonction --------------------------------------------------------------------------


def test_a_binary_gmail_attachment_is_a_file_named_as_the_message_names_it():
    result = _gmail_attachment("chart.png")
    assert (result.name, result.mime, result.content) == ("chart.png", "image/png", PNG)


def test_a_gmail_attachment_with_an_upper_case_extension_keeps_its_name():
    result = _gmail_attachment("Facture.PDF", PDF)
    assert (result.name, result.mime, result.content) == ("Facture.PDF", "application/pdf", PDF)


@pytest.mark.parametrize("file_name", ["setup.exe", "page.html", "drawing.svg", "invoice", ".pdf"])
def test_a_gmail_attachment_with_an_undeclared_extension_is_refused(file_name):
    with pytest.raises(FileOutputError) as raised:
        _gmail_attachment(file_name)
    assert raised.value.code == "file_extension_refused"


def test_a_pdf_downloaded_from_drive():
    result = _drive("download_file", {"Content-Type": "application/pdf", "Content-Length": str(len(PDF))}, PDF,
                    file_id="1AbCdEfGhIjKlMnOpQrStUvWxYz012345", file_name="../Contract 2026.pdf")
    assert (result.name, result.mime, result.content) == ("Contract 2026.pdf", "application/pdf", PDF)


def test_a_drive_download_whose_content_is_not_of_the_named_type_is_refused():
    with pytest.raises(FileOutputError) as raised:
        _drive("download_file", {"Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"},
               b"PK\x03\x04", file_id="1AbCdEfGhIjKlMnOpQrStUvWxYz012345", file_name="Budget.pdf")
    assert raised.value.code == "file_type_refused"


def test_a_google_doc_exported_to_plain_text():
    result = _drive("export_file", {"Content-Type": "text/plain; charset=utf-8"}, DOC_TEXT,
                    file_id="1AbCdEfGhIjKlMnOpQrStUvWxYz012345", mime_type="text/plain", file_name="Meeting notes.txt")
    assert (result.name, result.mime, result.content) == ("Meeting notes.txt", "text/plain", DOC_TEXT)


def test_an_export_named_with_the_extension_of_another_format_is_refused():
    with pytest.raises(FileOutputError) as raised:
        _drive("export_file", {"Content-Type": "text/plain; charset=utf-8"}, DOC_TEXT,
               file_id="1AbCdEfGhIjKlMnOpQrStUvWxYz012345", mime_type="text/plain", file_name="Meeting notes.pdf")
    assert raised.value.code == "file_type_refused"


# --- Règle 1 : la place de `file_name` est le nom du fichier -------------------------------------------------------


def test_the_copied_name_goes_nowhere_in_the_request():
    function = _fn(_description(DRIVE), "download_file")
    assert "file_name" not in str(function["call"])


@pytest.mark.parametrize("mutate, message", [
    (lambda f: f["call"].setdefault("query", {}).update(name="file_name"), "goes to two places"),
    (lambda f: f["output"]["file"]["name"].update(template="{file_name}.pdf"), "go nowhere in call"),
    (lambda f: f["call"].update(encode={"file_name": "json"}), "encode names 'file_name'"),
], ids=["also_in_the_query", "not_at_the_end", "encoded"])
def test_rule_1_places_file_name_only_at_the_end_of_the_name_template(mutate, message):
    from fabrique.descriptions import DescriptionError

    description = _description(DRIVE)
    mutate(_fn(description, "download_file"))
    with pytest.raises(DescriptionError, match=message):
        check(description, DRIVE)
