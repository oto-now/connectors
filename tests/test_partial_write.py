"""Un appel qui écrit en plusieurs fois et s'arrête en route dit ce qui est écrit.

Sans cela, l'appelant ne lit que l'échec, recommence, et écrit deux fois. Hors réseau."""
from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

from notion_fake import NEW, PAGE, _Resp, notion  # noqa: F401
from oto.tools.claap.client import ClaapClient
from oto.tools.common.errors import UpstreamHTTPError
from oto.tools.common.partial_write import WITHHELD, PartialWriteError, outcome_unknown
from oto.tools.google.docs.lib.docs_client import DocsClient
from oto.tools.notion.lib.notion_client import NotionAPIError
from oto.tools.salesforce.client import SalesforceClient


def _google(status):
    error = Exception("google")
    error.resp = SimpleNamespace(status=status)
    return error


def _renomme(cause):
    error = Exception("Request failed")
    error.__cause__ = cause
    return error


@pytest.mark.parametrize("error,unknown", [
    (UpstreamHTTPError(400), False), (UpstreamHTTPError(408), True), (UpstreamHTTPError(429), False), (UpstreamHTTPError(502), True),
    (NotionAPIError("x", 403), False), (NotionAPIError("x", 503), True),
    (requests.HTTPError(response=_Resp(404)), False), (requests.HTTPError(response=_Resp(500)), True),
    (_google(403), False), (_google("404"), False), (_google(503), True),
    (requests.ReadTimeout(), True), (requests.ConnectionError(), True),
    (requests.ConnectTimeout(), False), (_renomme(requests.ConnectTimeout()), False),
    (_renomme(requests.ReadTimeout()), True), (ValueError("illisible"), True)])
def test_only_a_refusal_or_no_connection_settles_the_outcome(error, unknown):
    assert outcome_unknown(error) is unknown


# --- le message se montre tel quel ------------------------------------------------

@pytest.mark.parametrize("value", [
    "Marie Durand", "refus du fournisseur", "a@b.co", "https://x.test/?k=1", "é", "", "x" * 101,
    "id\n", None, 1.5, {"a": 1}])
def test_only_numbers_and_ids_reach_the_message(value):
    error = PartialWriteError("vu {a} et {b}", done={"a": value}, also={"b": [3, value]},
                              unconfirmed=False)
    assert error.done == {"a": WITHHELD}
    assert str(error) == f"vu {WITHHELD} et 3, {WITHHELD}"


def test_numbers_and_ids_are_kept():
    error = PartialWriteError("{n} {id} {ts}", done={
        "n": 3, "id": "a1b2c3d4-0000-1111-2222-333344445555", "ts": ["100.1", "100.2"]},
        unconfirmed=True)
    assert str(error) == "3 a1b2c3d4-0000-1111-2222-333344445555 100.1, 100.2"


def test_a_long_base64_id_is_kept_and_a_long_word_is_not():
    outlook = "AAMkAGI2TG93AAA+/_-" * 7 + "AAA="
    assert str(PartialWriteError("{id}", done={"id": outlook}, unconfirmed=True)) == outlook
    for value in ("un-titre-" * 12, "Contrat-de-Marie-Durand-" * 5, "x-2026-" * 15, outlook + "\n"):
        assert str(PartialWriteError("{v}", done={"v": value}, unconfirmed=True)) == WITHHELD


def _litteral(node) -> bool:
    """Une chaîne écrite dans le code : seule, ajoutée à une autre, ou choisie entre deux."""
    if isinstance(node, ast.BinOp):
        return isinstance(node.op, ast.Add) and _litteral(node.left) and _litteral(node.right)
    if isinstance(node, ast.IfExp):
        return _litteral(node.body) and _litteral(node.orelse)
    return isinstance(node, ast.Constant) and isinstance(node.value, str)


def _textes():
    """Le texte de chaque `PartialWriteError` levée par un client, sous-classes comprises."""
    for path in sorted((Path(__file__).parent.parent / "oto").rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        if "PartialWriteError" not in source or path.name == "partial_write.py":
            continue
        tree = ast.parse(source)
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
                 and getattr(n.func, "id", None) == "PartialWriteError"]
        for cls in ast.walk(tree):
            if isinstance(cls, ast.ClassDef) and "PartialWriteError" in map(ast.unparse, cls.bases):
                calls += [n for n in ast.walk(cls) if isinstance(n, ast.Call)
                          and ast.unparse(n.func) == "super().__init__"]
        for call in calls:
            yield f"{path.name}:{call.lineno}", call.args[0]


def test_every_text_is_written_in_the_code():
    textes = dict(_textes())
    assert len(textes) >= 15
    assert [ou for ou, node in textes.items() if not _litteral(node)] == []


# --- Notion --------------------------------------------------------------------

BLOCKS = [{"type": "paragraph", "n": n} for n in range(250)]


def _enfants(rang, reponse):
    """La réponse à la requête n° `rang` ; les autres ajoutent leurs blocs."""
    vus = []

    def answer(kwargs):
        vus.append(kwargs["json"])
        if len(vus) == rang:
            if isinstance(reponse, Exception):
                raise reponse
            return reponse
        return _Resp(200, {"results": [{"id": f"b{len(vus)}-{i}"}
                                       for i, _ in enumerate(kwargs["json"]["children"])]})
    return answer


@pytest.mark.parametrize("reponse,unconfirmed", [
    (_Resp(400, {"message": "SECRET"}), False), (_Resp(503, {"message": "SECRET"}), True),
    (requests.ReadTimeout("lent"), True)])
def test_notion_append_says_how_many_blocks_are_there(notion, reponse, unconfirmed):  # noqa: F811
    client, routes, calls = notion
    routes[("PATCH", f"blocks/{PAGE}/children")] = _enfants(3, reponse)
    with pytest.raises(PartialWriteError) as e:
        client.append_blocks(PAGE, BLOCKS, position="start")
    assert len(calls) == 3
    assert e.value.done == {"page_id": PAGE, "blocks_added": 200, "after": "b2-99"}
    assert e.value.unconfirmed is unconfirmed
    assert "from number 201 on, after block b2-99" in str(e.value)
    assert ("read the page first" in str(e.value)) is unconfirmed
    assert "SECRET" not in str(e.value)


def test_notion_append_first_batch_comes_out_as_it_is(notion):  # noqa: F811
    client, routes, _ = notion
    routes[("PATCH", f"blocks/{PAGE}/children")] = _enfants(1, _Resp(400, {"message": "x"}))
    with pytest.raises(NotionAPIError):
        client.append_blocks(PAGE, BLOCKS)


@pytest.mark.parametrize("rang,added", [(1, 100), (2, 200)])
def test_notion_create_keeps_the_page_it_created(notion, rang, added):  # noqa: F811
    client, routes, calls = notion
    routes[("POST", "pages")] = _Resp(200, {"id": NEW})
    routes[("PATCH", f"blocks/{NEW}/children")] = _enfants(rang, _Resp(400, {"message": "x"}))
    with pytest.raises(PartialWriteError, match="do not create it again") as e:
        client.create_page(PAGE, "page", "Titre", content=BLOCKS)
    assert (e.value.done["page_id"], e.value.done["blocks_added"]) == (NEW, added)
    assert f"from number {added + 1} on" in str(e.value)
    assert sum(c["method"] == "POST" for c in calls) == 1


# --- Salesforce, Claap, Google Docs ----------------------------------------------

@pytest.mark.parametrize("error,unconfirmed", [
    (UpstreamHTTPError(400, "SECRET"), False), (requests.ReadTimeout("lent"), True)])
def test_salesforce_note_created_but_not_linked(monkeypatch, error, unconfirmed):
    client, seen = SalesforceClient.__new__(SalesforceClient), []

    def create_record(self, sobject, fields):
        seen.append(sobject)
        if sobject == "ContentDocumentLink":
            raise error
        return {"id": "069000000000001AAA"}

    monkeypatch.setattr(SalesforceClient, "create_record", create_record)
    with pytest.raises(PartialWriteError) as e:
        client.create_note("001000000000001AAA", "Titre", "Corps")
    assert seen == ["ContentNote", "ContentDocumentLink"]
    assert e.value.done == {"note_id": "069000000000001AAA"}
    assert e.value.unconfirmed is unconfirmed
    assert not any(mot in str(e.value) for mot in ("SECRET", "Titre", "Corps"))


def test_claap_recording_created_and_transcript_cut_off(monkeypatch):
    client = ClaapClient.__new__(ClaapClient)
    monkeypatch.setattr(client, "_request", lambda *a, **k: {"result": {"recording": {
        "id": "rec_9", "upload": {"metaUrl": "https://signed.example/meta?sig=SECRET"}}}}, raising=False)
    monkeypatch.setattr("oto.tools.claap.client.requests.put",
                        lambda *a, **k: (_ for _ in ()).throw(requests.ReadTimeout("sig=SECRET")))
    with pytest.raises(PartialWriteError) as e:
        client.create_recording("a@b.co", transcript={"segments": [
            {"speakerId": "1", "start": 0.5, "end": 1.5, "text": "Bonjour"}], "langIso2": "fr"})
    assert e.value.done == {"recording_id": "rec_9"} and e.value.unconfirmed
    assert "SECRET" not in str(e.value)


@pytest.mark.parametrize("error,unconfirmed", [(_google(400), False), (TimeoutError(), True)])
def test_docs_document_created_without_its_text(error, unconfirmed):
    def echoue():
        raise error

    documents = SimpleNamespace(
        create=lambda body: SimpleNamespace(execute=lambda: {"documentId": "doc1"}),
        batchUpdate=lambda **k: SimpleNamespace(execute=echoue))
    client = DocsClient.__new__(DocsClient)
    client.service = SimpleNamespace(documents=lambda: documents)
    with pytest.raises(PartialWriteError) as e:
        client.create("Titre", "Corps")
    assert e.value.done == {"id": "doc1"} and e.value.unconfirmed is unconfirmed
    assert "Corps" not in str(e.value)
