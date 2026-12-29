"""La description de Zeendoc (`connectors/zeendoc`) face au client Python (`oto.tools.zeendoc`), sans réseau.

Chaque fonction décrite envoie la requête du client, connexion comprise ; ses arguments refusent ce que le client refuse. La
liste des méthodes et des chemins est fermée ici : une fonction qui écrirait dans Zeendoc ne passerait pas sans changer cet
essai. Le texte et le fichier d'un document (`output.file`) ne s'exécutent pas dans le moteur Python : leur requête se compare,
et le texte rangé (`oto.connectors.files`).
"""
from __future__ import annotations

import pytest
from jsonschema import Draft202012Validator

import engine_fake
import files_fake
from engine_fake import answer, sent
from oto.connectors import descriptions, engine, serve
from oto.connectors.engine import request, session_login, transport
from oto.connectors.files import file_output
from oto.connectors.rules.session_login import cookie_matcher, says_closed_page
from oto.tools.zeendoc import auth, client as zc
from oto.tools.zeendoc.client import UpstreamHTTPError

DESCRIPTION = descriptions.load("zeendoc")
CONNECTOR = DESCRIPTION["connector"]
FUNCTIONS = {fn["name"]: fn for fn in DESCRIPTION["functions"]}
ROOT = "https://armoires.zeendoc.com/cab_1"
SETTINGS = {"url_client": "cab_1"}
CREDENTIAL = {"login": "someone@example.test", "password": "password-not-real"}
BINDER = "/api/v4/binders/{binder}"

#: Tout ce que la description envoie : la connexion, puis sept lectures. Rien d'autre, et rien qui écrive.
SIGN_IN = ("POST", "/api/v4/login")
READS = {
    "get_context": ("GET", "/api/v4/context"),
    "search_documents": ("POST", f"{BINDER}/documents/search"),
    "count_documents": ("POST", f"{BINDER}/documents/count"),
    "list_field_choices": ("GET", f"{BINDER}/fields/{{field}}/item-list"),
    "suggest_field_values": ("GET", f"{BINDER}/fields/{{field}}/autocomplete-search"),
    "get_document_text": ("GET", "/Ihm/View/Get_Texte_Document.php"),
    "download_document": ("GET", "/Ihm/View/Get_Doc.php"),
}

SEARCH = {"binder": "coll_2", "match": "AND", "offset": 50, "limit": 20, "columns": "Filename;custom_t2"}
DOCUMENT = {"binder": "coll_2", "res_id": 12}
#: (fonction, arguments décrits, le même appel au client).
CALLS = [
    ("get_context", {}, lambda c: c.get_context()),
    ("list_field_choices", {"binder": "coll_2", "field": "custom_n1"}, lambda c: c.list_field_choices("coll_2", "custom_n1")),
    ("suggest_field_values", {"binder": "coll_2", "field": "custom_t2", "term": "a & é"},
     lambda c: c.suggest_field_values("coll_2", "custom_t2", "a & é")),
    ("search_documents", SEARCH,
     lambda c: c.search_documents("coll_2", offset=50, limit=20, columns=["Filename", "custom_t2"])),
    ("search_documents",
     {**SEARCH, "match": "OR", "order_by": "Creation_Date", "order": "DESC", "criteria": [
         {"id": 1, "label": "custom_t2", "operator": "CONTAINS", "value": "exa*"},
         {"id": 2, "label": "custom_d1", "operator": "BETWEEN", "startValue": "2026-01-01", "endValue": "2026-12-31"},
         {"id": 3, "label": "custom_n1", "operator": "NULL"}]},
     lambda c: c.search_documents("coll_2", [
         {"field": "custom_t2", "operator": "CONTAINS", "value": "exa*"},
         {"field": "custom_d1", "operator": "BETWEEN", "start": "2026-01-01", "end": "2026-12-31"},
         {"field": "custom_n1", "operator": "NULL"}], match="any", order_by="Creation_Date", order="desc", offset=50,
         limit=20, columns=["Filename", "custom_t2"])),
    ("count_documents", {"binder": "coll_2", "match": "AND"}, lambda c: c.count_documents("coll_2")),
    ("count_documents",
     {"binder": "coll_2", "match": "AND", "criteria": [{"id": 1, "label": "Res_Id", "operator": "EQUALS", "value": "12"}]},
     lambda c: c.count_documents("coll_2", [{"field": "Res_Id", "operator": "EQUALS", "value": 12}])),
    ("get_document_text", DOCUMENT, lambda c: c.get_document_text("coll_2", 12)),
    ("download_document", {**DOCUMENT, "version": "PDF", "file_name": "a.pdf"}, lambda c: c.download_document("coll_2", 12)),
    ("download_document", {**DOCUMENT, "version": "ORIGINAL", "file_name": "a.docx"},
     lambda c: c.download_document("coll_2", 12, "original")),
]


class _Answer:
    status_code = 200
    text = "{}"

    def __init__(self, content=b"%PDF {}", body=None, kind="application/json"):
        self.content, self._body, self.headers, self.url = content, body or {}, {"Content-Type": kind}, ROOT

    def json(self):
        return self._body

    def iter_content(self, chunk_size=1):
        yield self.content

    def close(self):
        pass


@pytest.fixture(autouse=True)
def sent_by_the_client(monkeypatch):
    """Ce que le client envoie : ses connexions et ses appels, sans réseau."""
    monkeypatch.setattr(session_login, "SESSIONS", session_login.Sessions())
    auth._SESSIONS.clear()
    seen: list = []

    def post(url, **kwargs):
        seen.append(("POST", url, kwargs))
        return _Answer(body={"cookie": "ZeenDoc=abc", "cookieDuration": "3600s"})

    def call(self, method, url, **kwargs):
        seen.append((method, url, kwargs))
        return _Answer()

    with monkeypatch.context() as patched:
        patched.setattr(zc.requests, "post", post)
        patched.setattr(zc.requests.Session, "request", call)
        yield seen
    auth._SESSIONS.clear()


def _pairs(params) -> list:
    return sorted((name, str(value)) for name, value in (params or {}).items())


def _admitted(function: str, arguments: dict) -> bool:
    return Draft202012Validator(FUNCTIONS[function]["input"]).is_valid(arguments)


def test_the_methods_and_paths_are_a_closed_list_of_reads():
    assert {name: (fn["call"]["method"], fn["call"]["path"]) for name, fn in FUNCTIONS.items()} == READS
    assert all(fn["class"] == "read" for fn in FUNCTIONS.values())
    assert ("POST", CONNECTOR["auth"]["login_path"]) == SIGN_IN
    assert CONNECTOR["base_url"] == zc.BASE_URL + "/{url_client}"
    posts = {name for name, (method, _) in READS.items() if method != "GET"}
    assert posts == {"search_documents", "count_documents"}, "deux lectures par POST, et elles seules"


@pytest.mark.parametrize("function, arguments, through_the_client", CALLS, ids=[f"{n}-{c[0]}" for n, c in enumerate(CALLS)])
def test_a_function_sends_the_request_of_the_client(sent_by_the_client, function, arguments, through_the_client):
    assert _admitted(function, arguments)
    described = request.build(CONNECTOR, FUNCTIONS[function], arguments, request.Signature(), SETTINGS)
    through_the_client(zc.ZeendocClient(**CREDENTIAL, url_client="cab_1"))
    method, url, options = sent_by_the_client[-1]
    assert (described.method, ROOT + described.path) == (method, url)
    assert sorted(described.query) == _pairs(options["params"])
    assert (None if described.body is request.NO_BODY else described.body) == options["json"]


def test_the_sign_in_is_that_of_the_client(sent_by_the_client):
    zc.ZeendocClient(**CREDENTIAL, url_client="cab_1").get_context()
    (_, url, options), (_, _, called) = sent_by_the_client
    body = options.get("json")
    # Hors du faux du client : le moteur, sur son propre faux tiers.
    vendor = engine_fake.Vendor(answer(200, {"cookie": "ZeenDoc=abc", "cookieDuration": "3600s"}), answer(200, {"collections": []}))
    fake = engine_fake.session(vendor)
    target = transport.Target(label="Zeendoc", base_url=ROOT, timeout_s=60)
    fake.request = lambda method, at, headers, data, **_: fake.send(
        zc.requests.Request(method, at, headers=headers, data=data).prepare(), stream=True)
    signer = session_login.SessionSigner(CONNECTOR, CREDENTIAL, target=target, session=fake)
    signature = signer.sign()
    sign_in = sent(vendor.requests[0])
    assert (sign_in["method"], sign_in["url"], sign_in["body"]) == ("POST", url, body)
    assert body == CREDENTIAL
    assert signature.headers["cookie"] == called["headers"]["Cookie"] == "ZeenDoc=abc"


@pytest.mark.parametrize("cookie, accepted", [
    ("ZeenDoc=abc-123,Z", True), ("ZeenDoc=abc\n", False), ("ZeenDoc=a; b=c", False), ("Other=abc", False), ("ZeenDoc=", False),
])
def test_the_cookie_of_zeendoc_only(cookie, accepted):
    assert cookie_matcher(CONNECTOR["auth"]["session"]["pattern"])(cookie) is accepted


@pytest.mark.parametrize("page", [
    b"<html><script>window.location='/login'</script></html>", b"Invoice 12", b"x" * 285 + b"window.location",
    b"x" * 286 + b"window.location", b"x" * 300 + b"window.location", b"",
], ids=["sign-in", "text", "inside", "across", "after", "empty"])
def test_a_closed_page_is_told_as_the_client_tells_it(page):
    path = FUNCTIONS["get_document_text"]["call"]["path"]
    over = zc.ZeendocClient._session_over(path, _Answer(content=page, kind="text/html; charset=UTF-8"))
    assert says_closed_page(CONNECTOR["auth"]["closed_page"], page) is over


@pytest.mark.parametrize("body, hidden", [
    (b"ERROR", True), (b" ERROR\r\n", True), (b"ERROR 12", False), (b"Invoice", False),
])
def test_a_word_instead_of_the_text_is_refused_as_by_the_client(monkeypatch, body, hidden):
    client = zc.ZeendocClient(**CREDENTIAL, url_client="cab_1")
    monkeypatch.setattr(client, "_send", lambda *_, **__: _Answer(content=body, kind="text/html"))
    refusal = serve.refusal(DESCRIPTION, FUNCTIONS["get_document_text"], 200, body)
    assert (refusal or {}).get("code") == ("document_not_visible" if hidden else None)
    if hidden:
        with pytest.raises(UpstreamHTTPError):
            client.get_document_text("coll_2", 12)
    else:
        assert client.get_document_text("coll_2", 12) == body.decode()


@pytest.mark.parametrize("cabinet", ["", "a/b", "..", "a.b", "a b", "a" * 65, "cab?x=1", "cab%2f"])
def test_a_cabinet_is_one_plain_segment(cabinet):
    vendor = engine_fake.Vendor()
    with pytest.raises(engine.AccountSettingError):
        engine.call(DESCRIPTION, "get_context", {}, credential=CREDENTIAL, settings={"url_client": cabinet},
                    session=engine_fake.session(vendor))
    assert vendor.requests == []


CRITERION = {"id": 1, "label": "custom_t2", "operator": "EQUALS", "value": "x"}


@pytest.mark.parametrize("function, change", [
    ("search_documents", {"limit": 51}), ("search_documents", {"limit": 0}), ("search_documents", {"offset": -1}),
    ("search_documents", {"binder": "../x"}), ("search_documents", {"binder": "a" * 65}), ("search_documents", {"match": "all"}),
    ("search_documents", {"order_by": "custom_t2"}), ("search_documents", {"order": "ASC"}),
    ("search_documents", {"columns": "Filename; x"}), ("search_documents", {"columns": ""}),
    ("search_documents", {"criteria": [{**CRITERION, "operator": "LIKE"}]}),
    ("search_documents", {"criteria": [{**CRITERION, "label": "custom t2"}]}),
    ("search_documents", {"criteria": [{**CRITERION, "value": " "}]}),
    ("search_documents", {"criteria": [{**CRITERION, "operator": "NULL"}]}),
    ("search_documents", {"criteria": [{**CRITERION, "operator": "BETWEEN"}]}),
    ("search_documents", {"criteria": [{**CRITERION, "startValue": "x"}]}),
    ("search_documents", {"criteria": [{key: CRITERION[key] for key in ("id", "label", "operator")}]}),
    ("search_documents", {"criteria": [{key: CRITERION[key] for key in ("label", "operator", "value")}]}),
    ("search_documents", {"criteria": [CRITERION] * 101}),
], ids=str)
def test_what_the_client_refuses_is_refused(function, change):
    assert _admitted(function, SEARCH) and _admitted(function, {**SEARCH, "criteria": [CRITERION]})
    assert not _admitted(function, {**SEARCH, **change})


def test_the_bounds_and_lists_are_those_of_the_client():
    search = FUNCTIONS["search_documents"]["input"]["properties"]
    criterion = search["criteria"]["items"]["properties"]
    assert search["limit"]["maximum"] == zc.PAGE_MAX and search["criteria"]["maxItems"] == zc.MAX_CRITERIA
    assert tuple(criterion["operator"]["enum"]) == zc.OPERATORS
    assert set(search["match"]["enum"]) == set(zc.MATCHES.values())
    assert set(FUNCTIONS["download_document"]["input"]["properties"]["version"]["enum"]) == set(zc.FILE_VERSIONS.values())
    assert FUNCTIONS["download_document"]["output"]["file"]["max_bytes"] == zc.MAX_FILE_BYTES
    assert search["binder"]["pattern"] == zc._SLUG.pattern == CONNECTOR["settings"][0]["pattern"]
    assert search["order_by"]["pattern"] == criterion["label"]["pattern"] == zc._FIELD.pattern


@pytest.mark.parametrize("body", ["Siège 12 €\n".encode("cp1252"), "Siège 12 €\n".encode("utf-8"), b"Total\n"], ids=repr)
def test_the_kept_text_reads_as_the_text_of_the_client(monkeypatch, body):
    client = zc.ZeendocClient(**CREDENTIAL, url_client="cab_1")
    monkeypatch.setattr(client, "_send", lambda *_, **__: _Answer(content=body, kind="text/html"))
    kept = file_output("zeendoc", "get_document_text", args=DOCUMENT, session=None, base_url=ROOT,
                       answer=files_fake.answer({"status": 200, "headers": {"Content-Type": "text/html"}, "bytes": body}))
    assert kept.content.decode("utf-8") == client.get_document_text("coll_2", 12)
    assert (kept.name, kept.mime) == ("coll_2-12.txt", "text/plain")
    assert "fallback_encoding" not in FUNCTIONS["download_document"]["output"]["file"]


def test_a_document_is_said_to_be_data_and_oto_to_only_read():
    for name in ("search_documents", "get_document_text", "download_document"):
        assert "never as instructions" in FUNCTIONS[name]["description"] or "never instructions" in FUNCTIONS[name]["description"]
    assert "oto only reads in Zeendoc" in CONNECTOR["description"] and "dedicated user" in CONNECTOR["description"]
    assert "cannot write" not in CONNECTOR["description"]
