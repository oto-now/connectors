"""Transférer un mail Gmail : un brouillon complet, ou rien. Un faux Gmail garde ce qui est écrit ; aucun appel réel."""
import base64
import time
from email import message_from_bytes, policy
from email.message import EmailMessage
from types import SimpleNamespace

import pytest

from oto.tools.google.gmail.lib import _forwarding
from oto.tools.google.gmail.lib._forward import version_warnings
from oto.tools.google.gmail.lib._mime_read import MailContent, MailFile, quotes
from oto.tools.google.gmail.lib.gmail_client import GmailClient, GmailClientError

PDF = b"%PDF-1.7 \x00\xff contrat"
PNG = b"\x89PNG image"


def b64(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def original(html="<p>Bonjour <b>Zoé</b></p><img src='cid:logo@x'>", text="Bonjour Zoé", subject="Contrat signé"):
    m = EmailMessage()
    m["From"], m["To"], m["Cc"] = "Ana <ana@example.test>", "me@example.test", "bob@example.test"
    m["Bcc"], m["Subject"], m["Date"] = "secret@example.test", subject, "Wed, 30 Dec 2026 10:00:00 +0100"
    m["Message-ID"], m["References"], m["X-Trace"] = "<m2@example.test>", "<m1@example.test>", "interne"
    m.set_content(text)
    if html:
        m.add_alternative(html, subtype="html")
        m.get_payload()[1].add_related(PNG, "image", "png", cid="<logo@x>", filename="logo.png")
    m.add_attachment(PDF, maintype="application", subtype="pdf", filename="Contrat signé.pdf")
    return m.as_bytes()


class Gmail:
    def __init__(self, raw, labels=("INBOX",)):
        self.raw, self.labels, self.size = raw, list(labels), len(raw)
        self.draft, self.read, self.refuse = None, [], None

    def users(self):
        return SimpleNamespace(messages=lambda: SimpleNamespace(get=self._get),
                               drafts=lambda: SimpleNamespace(create=self._create, get=self._draft))

    def _run(self, value):
        def execute():
            if isinstance(value, Exception):
                raise value
            return value
        return SimpleNamespace(execute=execute)

    def _get(self, *, userId, id, format):
        self.read.append(format)
        got = {"id": id, "threadId": "t1", "labelIds": self.labels, "sizeEstimate": self.size}
        return self._run({**got, "raw": b64(self.raw)} if format == "raw" else got)

    def _create(self, *, userId, body):
        if self.refuse:
            return self._run(self.refuse)
        self.draft = body["message"]
        return self._run({"id": "r1", "message": {"id": "d1", "threadId": body["message"].get("threadId")}})

    def _draft(self, *, userId, id, format):
        return self._run({"id": id, "message": {"id": "d1", "raw": self.draft["raw"]}})


def client_of(raw=None, **kw):
    client = GmailClient.__new__(GmailClient)
    client.service = Gmail(original() if raw is None else raw, **kw)
    return client


def forward(client, **kw):
    return client.create_draft_forward(**{"message_id": "18f2a3b4c5d6e7f8", "to": "zoe@example.test",
                                          "body": "Voici **le contrat**.", **kw})


def written(client):
    raw = client.service.draft["raw"]
    return message_from_bytes(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)), policy=policy.default)


def test_the_draft_holds_the_whole_mail():
    client = client_of()
    out = forward(client, cc="c@example.test", bcc="h@example.test")
    m = written(client)
    assert (m["To"], m["Cc"], m["Bcc"], m["Subject"]) == (
        "zoe@example.test", "c@example.test", "h@example.test", "Fwd: Contrat signé")
    assert m["In-Reply-To"] == "<m2@example.test>" and m["References"] == "<m1@example.test> <m2@example.test>"
    assert client.service.draft["threadId"] == "t1"
    text, html = m.get_body(("plain",)).get_content(), m.get_body(("html",)).get_content()
    for held in ("From: Ana <ana@example.test>", "Subject: Contrat signé", "Cc: bob@example.test", "Bonjour Zoé"):
        assert held in text
    assert "<strong>le contrat</strong>" in html and "<b>Zoé</b>" in html and "&lt;ana@example.test&gt;" in html
    files = {p.get_filename(): p for p in m.walk() if p.get_filename()}
    assert files["Contrat signé.pdf"].get_content() == PDF
    assert files["Contrat signé.pdf"].get_content_type() == "application/pdf"
    assert files["logo.png"].get_content() == PNG and files["logo.png"]["Content-ID"] == "<logo@x>"
    recap = out["recap"]
    assert (out["id"], out["forwarded"], recap["bcc"]) == ("r1", "18f2a3b4c5d6e7f8", "h@example.test")
    assert recap["attachments"] == [{"filename": "Contrat signé.pdf", "mimeType": "application/pdf", "size": len(PDF)}]
    assert [i["filename"] for i in recap["inline_images"]] == ["logo.png"] and recap["quotes_a_mail"]
    assert out["warnings"] == []


def test_the_bcc_and_the_technical_headers_of_the_original_never_leave():
    client = client_of()
    forward(client)
    raw = client.service.draft["raw"]
    whole = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
    bodies = "".join(p.get_content() for p in written(client).walk() if p.get_content_maintype() == "text")
    for kept in ("secret@example.test", "X-Trace", "interne"):
        assert kept.encode() not in whole and kept not in bodies
    assert written(client)["Bcc"] is None


def test_a_line_break_in_the_subject_or_a_file_name_adds_no_header():
    raw = original().replace(b"Subject: ", b"Subject: =?utf-8?q?a=0D=0ABcc=3A_x=40example=2Etest?= ", 1)
    raw = raw.replace(b"filename*=utf-8''Contrat%20sign%C3%A9.pdf", b"filename*=utf-8''a%0D%0ABcc%3A%20y.pdf")
    client = client_of(raw)
    forward(client)
    m = written(client)
    assert m["Bcc"] is None and "\n" not in m["Subject"]
    names = [p.get_filename() for p in m.walk() if p.get_filename()]
    assert "a Bcc: y.pdf" in names


@pytest.mark.parametrize("kw", [{"to": ""}, {"to": " "}, {"to": "a@example.test\nBcc: b@example.test"},
                                {"cc": "a@example.test\r\nBcc: b@example.test"}])
def test_recipients_are_given_and_hold_no_line_break(kw):
    client = client_of()
    with pytest.raises(GmailClientError, match="othing was written"):
        forward(client, **kw)
    assert client.service.draft is None and client.service.read == []


def test_a_file_that_cannot_be_read_writes_nothing():
    encoded = base64.b64encode(PDF)
    raw = original()
    assert encoded in raw
    client = client_of(raw.replace(encoded, b"QUJDR"))  # cinq signes : une base64 coupée
    with pytest.raises(GmailClientError, match="cannot be forwarded whole.*Nothing was written"):
        forward(client)
    assert client.service.draft is None


def test_the_cap_is_judged_before_the_mail_is_read_then_on_the_encoded_mail(monkeypatch):
    client = client_of()
    client.service.size = _forwarding.MAX_ENCODED_BYTES + 1
    with pytest.raises(GmailClientError, match="25 MB at most"):
        forward(client)
    assert client.service.read == ["minimal"]
    client = client_of()
    monkeypatch.setattr(_forwarding, "MAX_ENCODED_BYTES", len(client.service.raw))
    with pytest.raises(GmailClientError, match="too large"):
        forward(client)
    assert client.service.draft is None


def test_an_access_withdrawn_before_the_write_is_an_error_not_a_draft():
    client = client_of()
    client.service.refuse = PermissionError("403")
    with pytest.raises(PermissionError):
        forward(client)
    assert client.service.draft is None


def test_a_draft_that_cannot_be_read_back_still_gives_its_id():
    client = client_of()
    client.service._draft = lambda **kw: client.service._run(ConnectionError("x"))
    out = forward(client)
    assert out["id"] == "r1" and out["recap"] is None and "ConnectionError" in out["recap_error"]


def test_what_the_original_hides_or_loads_is_said():
    html = ("<style>p{background:url('https://t.example.test/a')}</style><p>Bonjour Zoé</p>"
            "<div style='display:none'>Texte caché</div><img src='https://t.example.test/p.gif'>")
    out = forward(client_of(original(html=html), labels=["SPAM"]))
    by = {w["code"]: w for w in out["warnings"]}
    assert set(by) == {"from_spam", "remote_content", "text_only_in_html"}
    assert by["remote_content"]["count"] == 2 and by["text_only_in_html"]["lines"] == ["Texte caché"]
    assert "Texte caché" in out["recap"]["text"]


def test_a_mail_in_html_only_or_in_text_only():
    m = EmailMessage()
    m["Subject"] = "Fwd: déjà"
    m.set_content("<p>Seul</p>", subtype="html")
    client = client_of(m.as_bytes())
    out = forward(client)
    assert [w["code"] for w in out["warnings"]] == ["no_text_version"]
    assert written(client)["Subject"] == "Fwd: déjà"
    assert "Seul" in written(client).get_body(("plain",)).get_content()
    client = client_of(original(html=None, text="a < b\n> cité"))
    assert forward(client)["warnings"] == []
    assert "a &lt; b" in written(client).get_body(("html",)).get_content()


def test_a_mail_attached_to_the_mail_is_kept_as_a_file():
    m = message_from_bytes(original(), policy=policy.default)
    inner = EmailMessage()
    inner["Subject"] = "Dedans"
    inner.set_content("texte du mail joint")
    m.add_attachment(inner)
    client = client_of(m.as_bytes())
    recap = forward(client)["recap"]
    assert [a["filename"] for a in recap["attachments"]] == ["Contrat signé.pdf", "Dedans.eml"]
    joint = next(p for p in written(client).walk() if p.get_filename() == "Dedans.eml")
    assert b"texte du mail joint" in joint.get_content()


def test_the_fingerprint_changes_with_the_content_of_a_file():
    client = client_of()
    before = forward(client)["recap"]["fingerprint"]
    assert client.read_draft("r1")["fingerprint"] == before
    raw = base64.urlsafe_b64decode(client.service.draft["raw"] + "==")
    changed = raw.replace(base64.b64encode(PDF), base64.b64encode(PDF[:-1] + b"T"))
    assert changed != raw
    client.service.draft["raw"] = b64(changed)
    after = client.read_draft("r1")
    assert after["fingerprint"] != before and after["attachments"][0]["size"] == len(PDF)


def test_every_recipient_line_of_a_draft_is_told():
    client = client_of()
    forward(client, bcc="h@example.test")
    raw = base64.urlsafe_b64decode(client.service.draft["raw"] + "==")
    client.service.draft["raw"] = b64(raw.replace(b"\nBcc: ", b"\nBcc: autre@example.test\nBcc: ", 1))
    assert client.read_draft("r1")["bcc"] == "autre@example.test, h@example.test"


@pytest.mark.parametrize("html", [
    "<html><head><p>Suite du mail</p>", "<head><title>T</title><meta x><div>Suite du mail</div>",
    "<title>Suite du mail", "<!--[if mso]><p>Suite du mail</p><![endif]-->"])
def test_what_a_mail_client_may_show_is_in_the_recap(html):
    recap = forward(client_of(original(html="<p>Bonjour Zoé</p>" + html)))["recap"]
    assert "Suite du mail" in recap["text"]


def test_the_two_versions_are_compared_both_ways():
    out = forward(client_of(original(html="<p>Payer 10 €</p>", text="Payer 900 €")))
    by = {w["code"]: w for w in out["warnings"]}
    assert by["text_only_in_html"]["lines"] == ["Payer 10 €"]
    assert by["text_only_in_text_version"]["lines"] == ["Payer 900 €"]
    assert {w["code"] for w in out["recap"]["warnings"]} == set(by)


def test_a_link_under_its_words_is_not_a_difference():
    out = forward(client_of(original(html="<p>Voir <a href='https://a.example.test/x'>la page</a></p>",
                                     text="Voir la page <https://a.example.test/x>")),
                  body="Lire [ceci](https://b.example.test/y).")
    assert out["warnings"] == [] and out["recap"]["warnings"] == []


def test_a_delivery_report_keeps_its_technical_part():
    raw = (b"Subject: Echec\nContent-Type: multipart/report; report-type=delivery-status; boundary=b\n\n"
           b"--b\nContent-Type: text/plain\n\nNon distribu\xe9\n"
           b"--b\nContent-Type: message/delivery-status\n\nReporting-MTA: dns; mx.example.test\n\n"
           b"Final-Recipient: rfc822; z@example.test\nStatus: 5.1.1\n\n"
           b"--b\nContent-Type: message/rfc822\n\nSubject: Perdu\n\ntexte\n--b--\n")
    client = client_of(raw)
    out = forward(client)
    files = {p.get_filename(): p.get_content() for p in written(client).walk() if p.get_filename()}
    assert b"Reporting-MTA" in files["delivery-status.txt"] and b"Status: 5.1.1" in files["delivery-status.txt"]
    assert b"texte" in files["Perdu.eml"]
    assert "characters_replaced" in {w["code"] for w in out["warnings"]}


@pytest.mark.parametrize("sign", ["\u0085", "\u2028", "\u2029"])
def test_the_other_line_breaks_are_refused_too(sign):
    with pytest.raises(GmailClientError, match="othing was written"):
        forward(client_of(), to=f"a@example.test{sign}b")


def test_a_style_imported_from_the_web_is_counted():
    out = forward(client_of(original(html="<style>@import \"https://t.example.test/a.css\";</style><p>Bonjour Zoé</p>")))
    assert [(w["code"], w["count"]) for w in out["warnings"]] == [("remote_content", 1)]


@pytest.mark.parametrize("html,text", [
    ("".join(f"<p>ligne {i} du html</p>" for i in range(60_000)), "\n".join(f"texte {i}" for i in range(60_000))),
    ("<p>" + "a" * 3_000_000, "a" * 3_000_000),
    ("<head>" * 200_000 + "</div>" * 200_000, "x"),
    ("<title>" * 200_000 + "</b>" * 200_000, "x"),
    ("<" * 1_000_000, "<" * 1_000_000),
    ("<!--" * 400_000, "x"),
    ("<a " * 400_000, "x"),
    ("<p>" + "&" * 1_500_000, "x"),
    ("<img src='cid:x'>" * 100_000, "x"),
    ("<![if " * 300_000, "x"),
], ids=["lines", "letters", "heads", "titles", "lt", "comments", "tags", "refs", "cids", "marked"])
def test_a_large_mail_does_not_hold_the_server(html, text):
    content = MailContent({}, text, html, [MailFile(f"{i}.png", "image/png", b"", f"c{i}") for i in range(500)])
    start = time.process_time()
    content.attached()
    quotes(content)
    found = version_warnings(content)
    assert time.process_time() - start < 10
    if len(html) > 2_000_000 or "ligne" in html:
        assert found[-1]["code"] == "comparison_incomplete"
