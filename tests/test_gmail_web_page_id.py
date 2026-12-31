"""Un identifiant copié de la page web de Gmail : refusé avant tout appel, avec la façon de retrouver le mail."""
from unittest.mock import MagicMock

import pytest

from oto.connectors.descriptions.gmail import DESCRIPTION
from oto.connectors.serve import refusal
from oto.tools.google.gmail.lib.gmail_client import GmailClient, GmailClientError

TOKEN = "FMfcgzBCDFGHJKLMNPQRSTVWXZbcdfgh"
WEB = [TOKEN, f" {TOKEN}\n", f"https://mail.google.com/mail/u/0/#inbox/{TOKEN}", f"#search/facture/{TOKEN}",
       "https://mail.google.com/mail/u/0/#inbox/18f2a3b4c5d6e7f8", "thread-f:1234567890123456789",
       "msg-a:r1234567890"]
CALLS = [
    lambda c, i: c.get_message(i),
    lambda c, i: c.get_attachment(i, "a.pdf"),
    lambda c, i: c.download_attachments(i, "unused"),
    lambda c, i: c.reply(i, "text"),
    lambda c, i: c.reply(None, "text", thread_id=i),
    lambda c, i: c.create_draft_reply(i, "text"),
    lambda c, i: c.archive_messages(["18f2a3b4c5d6e7f8", i]),
    lambda c, i: c.trash_message(i),
]


@pytest.fixture
def client():
    client = GmailClient.__new__(GmailClient)
    client.service = MagicMock()
    return client


@pytest.mark.parametrize("call", CALLS)
@pytest.mark.parametrize("web", WEB)
def test_an_id_of_the_web_page_is_refused_before_any_call(client, call, web):
    with pytest.raises(GmailClientError, match="rfc822msgid:") as e:
        call(client, web)
    assert client.service.mock_calls == []
    assert TOKEN not in str(e.value) and "facture" not in str(e.value)


@pytest.mark.parametrize("api_id", ["18f2a3b4c5d6e7f8", "bcdfbcdfbcdfbcdf", "f"])
def test_an_api_id_goes_through(client, api_id):
    client.trash_message(api_id)
    client.service.users().messages().trash.assert_called_once_with(userId="me", id=api_id)


@pytest.mark.parametrize("name", ["get_message", "get_thread"])
@pytest.mark.parametrize("said,code", [("Invalid id value", "web_page_id"), ("Invalid format", "invalid_request")])
def test_only_an_id_gmail_does_not_know_is_told_as_such(name, said, code):
    function = next(f for f in DESCRIPTION["functions"] if f["name"] == name)
    refused = refusal(DESCRIPTION, function, 400, {"error": {"code": 400, "message": said}})
    assert refused["code"] == code
    assert ("rfc822msgid:" in refused["message"]) is (code == "web_page_id")
