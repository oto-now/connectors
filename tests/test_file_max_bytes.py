"""`max_bytes` on the clients that return a file: nothing changes without it; above it,
`FileTooLarge` before the read when the size is announced, during the read otherwise.
The `requests` clients answer from a real local server, which counts what it sent."""
from __future__ import annotations

import base64
import json
import threading
import tracemalloc
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import httplib2
import pytest
import requests
from googleapiclient.discovery import build

from oto.tools.common import FileTooLarge, UpstreamHTTPError
from oto.tools.common import bounded_read
from oto.tools.elevenlabs import client as elevenlabs
from oto.tools.google.drive.lib import drive_client
from oto.tools.grain.client import GrainClient
from oto.tools.google.gmail.lib.gmail_client import GmailClient
from oto.tools.microsoft import _transport as graph
from oto.tools.microsoft.files import FilesClient
from oto.tools.microsoft.mail import AttachmentTooLarge
from oto.tools.microsoft.teams import TeamsClient
from oto.tools.payfit.client import PayfitClient
from oto.tools.silae import client as silae
from oto.tools.signwell.client import SignWellClient
from oto.tools.threecx import client as threecx
from oto.tools.yousign.client import YousignClient
from oto.tools.zeendoc import client as zeendoc
from oto.tools.zohosign import client as zoho

MB = 1024 * 1024
HOSTED = "/chats/19:a@thread.v2/messages/1/hostedContents/2/$value"


@pytest.fixture
def server():
    """What it answers is set on `state`: `body`, `status`, `kind`, `announced`."""
    state = SimpleNamespace(body=b"", status=200, kind="application/pdf", announced=True,
                            sent=0, calls=0)

    class Handler(BaseHTTPRequestHandler):
        def _answer(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            state.calls += 1
            self.send_response(state.status)
            self.send_header("Content-Type", state.kind)
            if state.announced:
                self.send_header("Content-Length", str(len(state.body)))
            self.end_headers()
            try:
                for i in range(0, len(state.body), 64 * 1024):
                    self.wfile.write(state.body[i:i + 64 * 1024])
                    state.sent += len(state.body[i:i + 64 * 1024])
            except OSError:
                pass

        do_GET = do_POST = _answer

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    state.url = f"http://127.0.0.1:{httpd.server_port}"
    yield state
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture
def readers(server, monkeypatch):
    """`{name: read(**max_bytes) -> bytes}`, each client pointed at the local server."""
    monkeypatch.setattr(graph, "BASE_URL", server.url)
    monkeypatch.setattr(PayfitClient, "BASE_URL", server.url)
    monkeypatch.setattr(PayfitClient, "_company_path", lambda self, suffix="", **_: suffix)
    monkeypatch.setattr(zoho, "get_access_token", lambda *a, **k: "t")
    files, teams, payfit = FilesClient("t"), TeamsClient("t"), PayfitClient("k")
    sign = zoho.ZohoSignClient("i", "s", "r", api_domain=server.url, accounts_url=server.url)
    monkeypatch.setattr(threecx, "assert_public_https_url", lambda url: None)
    monkeypatch.setattr(threecx.auth, "get_access_token", lambda *a, **k: "t")
    monkeypatch.setattr(threecx, "pinned_session", requests.Session)
    pbx = threecx.ThreeCXClient("https://pbx.test", client_id="i", client_secret="s")
    pbx.base_url = server.url
    monkeypatch.setattr(zeendoc.auth, "get_session_cookie", lambda *a, **k: "c")
    ged = zeendoc.ZeendocClient("l", "p", "cab_1")
    ged.root = server.url
    grain, well, you = GrainClient("k"), SignWellClient("k"), YousignClient("k")
    for client in (grain, well, you):
        monkeypatch.setattr(client, "BASE_URL", server.url, raising=False)
    return {
        "grain": lambda **k: grain.download_recording("a", **k),
        "signwell_pdf": lambda **k: well.get_completed_pdf("a", **k),
        "signwell_certificate": lambda **k: well.get_nom151_certificate("a", **k),
        "yousign_document": lambda **k: you.download_document("a", "b", **k),
        "yousign_audit": lambda **k: you.download_audit_trail("a", **k),
        "threecx": lambda **k: pbx.download_recording(1, **k)["content"],
        "sharepoint": lambda **k: files.download("d", item_id="i", **k),
        "sharepoint_pdf": lambda **k: files.download("d", path="a.docx", format="pdf", **k),
        "teams": lambda **k: teams.get_hosted_content(HOSTED, **k),
        "payfit_payslip": lambda **k: payfit.get_payslip("a", "b", "c", **k)["data"],
        "payfit_document": lambda **k: payfit.get_document("a", **k)["data"],
        "payfit_accounting": lambda **k: payfit.get_accounting_export("202611", **k)["data"],
        "payfit_payments": lambda **k: payfit.get_payment_file("202611", **k)["data"],
        "zeendoc_text": lambda **k: ged.get_document_text("coll_2", 7, **k).encode(),
        "zoho_pdf": lambda **k: sign.download_pdf("1", **k)["content"],
        "zoho_certificate":
            lambda **k: sign.download_completion_certificate("1", **k)["content"],
    }


READERS = ["grain", "signwell_pdf", "signwell_certificate", "yousign_document",
           "yousign_audit", "threecx", "sharepoint", "sharepoint_pdf", "teams", "payfit_payslip", "payfit_document",
           "payfit_accounting", "payfit_payments", "zeendoc_text", "zoho_pdf",
           "zoho_certificate"]


@pytest.mark.parametrize("name", READERS)
def test_a_file_at_the_limit_is_returned_whole(server, readers, name):
    server.body = b"%PDF" + b"x" * 200_000
    assert readers[name]() == server.body
    assert readers[name](max_bytes=len(server.body)) == server.body


@pytest.mark.parametrize("name", READERS)
def test_an_announced_size_is_refused_before_the_read(server, readers, name):
    server.body = b"x" * (40 * MB)
    with pytest.raises(FileTooLarge) as e:
        readers[name](max_bytes=MB)
    assert (e.value.size, e.value.max_bytes) == (40 * MB, MB)
    assert server.sent < 20 * MB  # what the sockets held, never the file


@pytest.mark.parametrize("name", READERS)
def test_without_a_size_the_read_stops_at_the_limit(server, readers, name):
    server.body, server.announced = b"x" * (40 * MB), False
    with pytest.raises(FileTooLarge) as e:
        readers[name](max_bytes=MB)
    assert (e.value.size, e.value.max_bytes) == (None, MB)
    assert server.sent < 20 * MB


@pytest.mark.parametrize("name", READERS)
def test_a_refusal_stays_a_refusal(server, readers, name):
    server.status, server.kind = 404, "application/json"
    server.body = json.dumps({"message": "nothing here"}).encode()
    for limit in ({}, {"max_bytes": 5}):
        with pytest.raises(UpstreamHTTPError) as e:
            readers[name](**limit)
        assert e.value.status_code == 404 and "nothing here" in str(e.value)


@pytest.mark.parametrize("name", READERS)
@pytest.mark.parametrize("limit", [0, -1, True, 1.5, "9"])
def test_a_limit_is_a_positive_integer(server, readers, name, limit):
    with pytest.raises(ValueError, match="max_bytes must be a positive integer"):
        readers[name](max_bytes=limit)
    assert server.calls == 0


@pytest.fixture
def paie(server, monkeypatch):
    monkeypatch.setattr(silae.auth, "get_access_token", lambda *a, **k: "t")
    monkeypatch.setattr(silae.SilaeClient, "BASE_URL", server.url)
    server.kind = "application/json"
    client = silae.SilaeClient("i", "s", "k")

    def answers(size, field="document"):
        content = bytes(range(256)) * (size // 256) + b"z" * (size % 256)
        server.body = json.dumps({field: base64.b64encode(content).decode()}).encode()
        return content

    return client, answers


SILAE = {
    "document": [
        lambda c, **k: c.recap_declarations("1", periode="2026-11", **k),
        lambda c, **k: c.edition_tableau_charges(
            "1", periode_debut="2026-11", periode_fin="2026-11", **k),
        lambda c, **k: c.edition_detail_cotisations(
            "1", periode_debut="2026-11", periode_fin="2026-11", **k),
        lambda c, **k: c.statut_edition("tableau_charges", "g", **k)["document"],
    ],
    "contenuPartiel": [
        lambda c, **k: c.contenu_partiel_dsn(
            "1", periode="2026-11", etablissement="E", type_dsn=1, fraction=11, **k),
    ],
}


@pytest.mark.parametrize("field,read", [(f, r) for f, rs in SILAE.items() for r in rs])
@pytest.mark.parametrize("size", [5000, 5001, 5002])
def test_silae_judges_the_document_not_its_base64(paie, field, read, size):
    client, answers = paie
    content = answers(size, field)
    assert read(client)["data"] == read(client, max_bytes=size)["data"] == content
    with pytest.raises(FileTooLarge) as e:
        read(client, max_bytes=size - 1)
    assert (e.value.size, e.value.max_bytes) == (size, size - 1)


@pytest.mark.parametrize("announced", [True, False])
def test_silae_stops_reading_an_answer_that_cannot_hold_the_document(server, paie, announced):
    client, answers = paie
    answers(40 * MB)
    server.announced = announced
    with pytest.raises(FileTooLarge) as e:
        client.recap_declarations("1", periode="2026-11", max_bytes=MB)
    assert (e.value.size, e.value.max_bytes) == (None, MB)
    assert server.sent < 20 * MB


class _Google:
    """The HTTP transport of a Google client: one Drive file served by ranges, one Gmail
    message with an attachment. `announced` is the size their metadata give."""

    def __init__(self, content, announced):
        self.content, self.announced, self.served = content, announced, 0

    def request(self, uri, method="GET", body=None, headers=None, **_):
        if "attachments/" in uri:
            self.served += len(self.content)
            return self._json({"data": base64.urlsafe_b64encode(self.content).decode()})
        if "/messages/" in uri:
            size = {} if self.announced is None else {"size": self.announced}
            return self._json({"payload": {"parts": [{
                "filename": "scan.pdf", "mimeType": "application/pdf",
                "body": {"attachmentId": "a", **size}}]}})
        if "alt=media" not in uri:
            size = {} if self.announced is None else {"size": str(self.announced)}
            return self._json({"id": "f", "name": "scan.pdf", "mimeType": "application/pdf",
                               "webViewLink": "https://drive.test/f", **size})
        asked = {k.lower(): v for k, v in (headers or {}).items()}.get("range")
        if asked is None:
            self.served += len(self.content)
            return httplib2.Response({"status": "200"}), self.content
        first, last = (int(n) for n in asked.removeprefix("bytes=").split("-"))
        total = len(self.content)
        if first >= total:
            return httplib2.Response({"status": "416", "content-range": f"bytes */{total}"}), b""
        part = self.content[first:last + 1]
        self.served += len(part)
        return httplib2.Response({
            "status": "206", "content-length": str(len(part)),
            "content-range": f"bytes {first}-{first + len(part) - 1}/{total}"}), part

    @staticmethod
    def _json(body):
        return httplib2.Response({"status": "200", "content-type": "application/json"}), \
            json.dumps(body).encode()


def _drive(content, announced):
    http = _Google(content, announced)
    client = object.__new__(drive_client.DriveClient)
    client.service = build("drive", "v3", http=http, static_discovery=True)
    return http, client.get_file_bytes


def _gmail(content, announced):
    http = _Google(content, announced)
    client = object.__new__(GmailClient)
    client.service = build("gmail", "v1", http=http, static_discovery=True)
    return http, lambda _id, **k: client.get_attachment("m", "scan.pdf", **k)


@pytest.mark.parametrize("client", [_drive, _gmail])
@pytest.mark.parametrize("size", [0, 1, 1000, 1001, 3000])
def test_google_returns_a_file_at_the_limit(client, size, monkeypatch):
    monkeypatch.setattr(drive_client, "_MEDIA_CHUNK", 1000)
    content = bytes(range(256)) * 12
    http, read = client(content[:size], size)
    assert read("f")["data"] == read("f", max_bytes=max(size, 1))["data"] == content[:size]


@pytest.mark.parametrize("client", [_drive, _gmail])
def test_google_refuses_an_announced_size_before_the_download(client):
    http, read = client(b"x" * 3000, 3000)
    with pytest.raises(FileTooLarge) as e:
        read("f", max_bytes=2999)
    assert (e.value.name, e.value.size, e.value.max_bytes) == ("scan.pdf", 3000, 2999)
    assert http.served == 0


@pytest.mark.parametrize("announced", [None, 10])
def test_drive_stops_without_a_true_size(announced, monkeypatch):
    monkeypatch.setattr(drive_client, "_MEDIA_CHUNK", 1000)
    http, read = _drive(b"x" * 50_000, announced)
    with pytest.raises(FileTooLarge) as e:
        read("f", max_bytes=2000)
    assert e.value.link == "https://drive.test/f"
    assert http.served <= 3000


@pytest.mark.parametrize("announced", [None, 10])
def test_gmail_still_refuses_without_a_true_size(announced):
    _, read = _gmail(b"x" * 3000, announced)
    with pytest.raises(FileTooLarge) as e:
        read("f", max_bytes=2000)
    assert e.value.size == 3000


def test_a_file_is_held_once(server):
    server.body, server.announced = b"x" * (32 * MB), False
    with requests.get(server.url, stream=True, timeout=30) as resp:
        tracemalloc.start()
        try:
            content = bounded_read.read_bounded(resp, "f", 64 * MB)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
    assert len(content) == 32 * MB
    assert peak < 48 * MB


def test_the_outlook_error_is_a_file_too_large():
    error = AttachmentTooLarge("a.pdf", 5, size=9)
    assert isinstance(error, FileTooLarge)
    assert str(error) == "attachment 'a.pdf' is 9 bytes: the limit is 5 bytes"


# --- ElevenLabs: a generation is billed before it is read ---------------------

@pytest.fixture
def voices(server, monkeypatch):
    monkeypatch.setattr(elevenlabs, "BASE_URL", server.url)
    return elevenlabs.ElevenLabsClient("k")


GENERATIONS = {
    "speech": lambda client, **k: client.create_speech("v1", "hello", **k),
    "music": lambda client, **k: client.create_music(prompt="calm", **k),
    "sound": lambda client, **k: client.create_sound("rain", **k),
}


@pytest.mark.parametrize("name", GENERATIONS)
@pytest.mark.parametrize("announced", [True, False])
def test_a_generation_above_the_limit_is_cut(server, voices, name, announced):
    server.body, server.kind, server.announced = b"x" * (8 * MB), "audio/mpeg", announced
    with pytest.raises(FileTooLarge) as refused:
        GENERATIONS[name](voices, max_bytes=MB)
    assert refused.value.size == (8 * MB if announced else None)
    assert server.calls == 1  # never replayed: it would be billed twice
    assert GENERATIONS[name](voices, max_bytes=8 * MB)["content"] == server.body
    assert GENERATIONS[name](voices)["content"] == server.body


def _json(server, body):
    server.body, server.kind = json.dumps(body).encode(), "application/json"


def _encoded(size):
    return base64.b64encode(b"x" * size).decode()


def test_a_timed_speech_is_judged_on_its_audio_not_on_its_alignments(server, voices):
    text = "a" * 20000
    alignment = {"characters": list(text), "character_start_times_seconds": [1234.567] * len(text),
                 "character_end_times_seconds": [1234.567] * len(text)}
    _json(server, {"audio_base64": _encoded(MB), "alignment": alignment, "normalized_alignment": alignment})
    out = voices.create_speech("v1", text, timestamps=True, max_bytes=MB)
    assert len(out["content"]) == MB and out["alignment"] == alignment
    with pytest.raises(FileTooLarge) as refused:
        voices.create_speech("v1", text, timestamps=True, max_bytes=MB - 1)
    assert refused.value.size == MB


def test_a_timed_speech_far_above_the_limit_is_not_read_whole(server, voices):
    _json(server, {"audio_base64": _encoded(24 * MB)})
    server.announced = False
    with pytest.raises(FileTooLarge):
        voices.create_speech("v1", "hello", timestamps=True, max_bytes=MB)
    assert server.sent < len(server.body)


def test_the_previews_of_a_voice_count_together(server, voices):
    _json(server, {"text": "hi", "previews": [{"generated_voice_id": str(i), "audio_base_64": _encoded(1000)}
                                              for i in range(3)]})
    assert len(voices.create_voice_design("calm", max_bytes=3000)["previews"]) == 3
    with pytest.raises(FileTooLarge):
        voices.create_voice_design("calm", max_bytes=2999)


def test_a_refused_generation_stays_the_upstream_error(server, voices):
    _json(server, {"detail": {"status": "quota_exceeded", "message": "no credits"}})
    server.status = 401
    with pytest.raises(UpstreamHTTPError) as refused:
        voices.create_sound("rain", max_bytes=1)
    assert "quota_exceeded" in str(refused.value.body)


@pytest.mark.parametrize("call", [
    *GENERATIONS.values(),
    lambda client, **k: client.create_speech("v1", "hello", timestamps=True, **k),
    lambda client, **k: client.create_voice_design("calm", **k),
])
def test_a_wrong_limit_is_refused_before_anything_is_billed(server, voices, call):
    with pytest.raises(ValueError, match="max_bytes"):
        call(voices, max_bytes=0)
    assert server.calls == 0
