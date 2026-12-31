"""An Outlook identifier that holds a `/` is written only once Microsoft gave back the object of this very id."""
import pytest

from microsoft_fake import G, _Resp, calls  # noqa: F401
from oto.tools.common import UpstreamHTTPError
from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.microsoft import CalendarClient, MailClient, _transport

ID, PATH = "AAMk/x+y==", "AAMk%2Fx%2By%3D%3D"
FILE = {"name": "a.txt", "content_type": "text/plain", "content_bytes": b"x"}
EVENT = {"subject": "A", "start": "2026-01-01T09:00:00", "end": "2026-01-01T10:00:00"}
MESSAGE, ONE, CALENDAR = f"{G}/me/messages/", f"{G}/me/events/", f"{G}/me/calendars/"
WRITES = [
    (lambda i: MailClient("token").delete(i), "DELETE", MESSAGE, ""),
    (lambda i: MailClient("token").send_draft(i), "POST", MESSAGE, "/send"),
    (lambda i: MailClient("token").move(i, "archive"), "POST", MESSAGE, "/move"),
    (lambda i: MailClient("token").add_attachments(i, [FILE, FILE]), "POST", MESSAGE, "/attachments"),
    (lambda i: MailClient("token").create_reply_draft(i, body_html="x"), "POST", MESSAGE, "/createReply"),
    (lambda i: CalendarClient("token").delete_event(i), "DELETE", ONE, ""),
    (lambda i: CalendarClient("token").update_event(i, {"subject": "B"}), "PATCH", ONE, ""),
    (lambda i: CalendarClient("token").create_event(**EVENT, calendar_id=i), "POST", CALENDAR, "/events"),
]


@pytest.mark.parametrize("call, method, root, suffix", WRITES)
def test_it_is_read_at_the_same_path_then_written(calls, call, method, root, suffix):  # noqa: F811
    calls.responses.append(_Resp({"@odata.context": "x", "id": ID}))
    call(ID)
    read, written = calls[0], calls[1]
    assert (read["method"], read["url"], read["allow_redirects"]) == ("GET", root + PATH, False)
    assert (written["method"], written["url"]) == (method, root + PATH + suffix)
    assert {k: read["headers"].get(k) for k in ("Authorization", "Prefer")} == {k: written["headers"].get(k) for k in ("Authorization", "Prefer")}
    assert [c["method"] for c in calls].count("GET") == 1


@pytest.mark.parametrize("call, method, root, suffix", WRITES)
def test_another_identifier_costs_no_read(calls, call, method, root, suffix):  # noqa: F811
    call("AAMk-x_y==")
    assert (calls[0]["method"], calls[0]["url"]) == (method, root + "AAMk-x_y%3D%3D" + suffix)
    assert "GET" not in [c["method"] for c in calls]


@pytest.mark.parametrize("answer", [
    _Resp({"id": "AAMk"}), _Resp({"id": ID.lower()}), _Resp({"id": ID + " "}), _Resp({"id": None}), _Resp({"subject": "x"}),
    _Resp({"value": [{"id": ID}]}), _Resp({"id": ID, "value": []}), _Resp([{"id": ID}]), _Resp(raw=b"<html>"), _Resp(),
    _Resp({"id": ID}, status_code=302), _Resp({"id": ID}, status_code=204), _Resp({"error": {"code": "ErrorInvalidIdMalformed"}}, status_code=400),
    _Resp({"error": {"code": "ErrorItemNotFound"}}, status_code=404),
])
@pytest.mark.parametrize("call", [w[0] for w in WRITES])
def test_any_other_answer_writes_nothing(calls, call, answer):  # noqa: F811
    calls.responses.append(answer)
    with pytest.raises(PathSegmentRefused, match="nothing was written"):
        call(ID)
    assert [c["method"] for c in calls] == ["GET"]


@pytest.mark.parametrize("status", [401, 403, 429, 500])
@pytest.mark.parametrize("call", [w[0] for w in WRITES])
def test_an_error_of_the_read_is_the_one_of_the_call(calls, call, status, monkeypatch):  # noqa: F811
    monkeypatch.setattr(_transport, "_sleep", lambda s: None)
    reads = 3 if status == 429 else 1  # a throttled read is retried twice, never the write
    calls.responses.extend([_Resp({"error": {"code": "x", "message": "y"}}, status_code=status)] * reads)
    with pytest.raises(UpstreamHTTPError):
        call(ID)
    assert [c["method"] for c in calls] == ["GET"] * reads


@pytest.mark.parametrize("value", ["", " ", ".", "..", "a/../b", "../a", "a//b/..", "a%2Fb", "a/b%2Fc", "a%252Fb", "a/%2e%2e", "a/b\\..", True, None])
@pytest.mark.parametrize("call", [w[0] for w in WRITES[:-1]])
def test_an_invalid_one_is_not_even_read(calls, call, value):  # noqa: F811
    with pytest.raises(PathSegmentRefused):
        call(value)
    assert calls == []


@pytest.mark.parametrize("call, lacks", [
    (lambda c: c.create_reply_draft("m1", body_html="x"), "without your text:"),
    (lambda c: c.create_reply_draft("m1", body_html="x", attachments=[FILE]), "without your text nor its attachments:"),
    (lambda c: c.create_draft(to=["ada@example.test"], subject="A", body_html="x", attachments=[FILE]), "with its text but without its attachments:"),
])
def test_a_refusal_after_the_draft_is_created_says_so(calls, call, lacks):  # noqa: F811
    calls.responses.extend([_Resp({"id": "d/1"}), _Resp({"id": "other"})])
    with pytest.raises(PathSegmentRefused) as refused:
        call(MailClient("token"))
    text = str(refused.value)
    assert text.startswith(f"A draft was created, not sent, {lacks}")
    assert "Do not call again" in text and "complete this one or delete it in Outlook" in text
    assert "nothing was written" not in text and "d/1" not in text
    assert [c["method"] for c in calls] == ["POST", "GET"]


def test_the_draft_of_a_reply_is_read_once(calls):  # noqa: F811
    calls.responses.extend([_Resp({"id": "d/1"}), _Resp({"id": "d/1"})])
    MailClient("token").create_reply_draft("m1", body_html="x", attachments=[FILE, FILE])
    draft = f"{G}/me/messages/d%2F1"
    assert [(c["method"], c["url"]) for c in calls] == [
        ("POST", f"{G}/me/messages/m1/createReply"), ("GET", draft), ("PATCH", draft),
        ("POST", f"{draft}/attachments"), ("POST", f"{draft}/attachments")]


def test_a_draft_without_attachments_is_not_read(calls):  # noqa: F811
    calls.responses.append(_Resp({"id": "d/1"}))
    assert MailClient("token").create_draft(to=["ada@example.test"], subject="A", body_html="x") == {"id": "d/1"}
    assert [c["method"] for c in calls] == ["POST"]
