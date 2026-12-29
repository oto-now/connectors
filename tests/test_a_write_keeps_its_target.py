"""A write reaches the object it names: an identifier that leaves its place, or an empty one that would widen it, is refused."""

import time

import pytest
import requests

from oto.tools.accords.client import AccordsClient
from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.forager.client import ForagerClient
from oto.tools.gemini.client import GeminiClient
from oto.tools.google.drive.lib.drive_client import DriveClient, DriveClientError
from oto.tools.google.sheets.lib.sheets_client import SheetsClient
from oto.tools.google.sheets.lib._common import SheetsClientError
from oto.tools.google.slides.lib.slides_client import SlidesClient
from oto.tools.http.client import _MAX_DECODINGS, HttpConnectorClient
from oto.tools.instagram_business.client import InstagramBusinessClient
from oto.tools.lightfield.client import LightfieldClient
from oto.tools.luma.client import LumaClient
from oto.tools.teamtailor.client import TeamtailorClient
from oto.tools.webflow.client import WebflowClient

L, LF = LightfieldClient, "https://api.lightfield.app/v1"
LIGHTFIELD = [
    (lambda i: L("k").update_account(i, {}), "POST", "accounts/{}"), (lambda i: L("k").update_contact(i, {}), "POST", "contacts/{}"),
    (lambda i: L("k").update_opportunity(i, {}), "POST", "opportunities/{}"), (lambda i: L("k").update_task(i, {}), "POST", "tasks/{}"),
    (lambda i: L("k").update_list(i, {}), "POST", "lists/{}"), (lambda i: L("k").get_account(i), "GET", "accounts/{}"),
    (lambda i: L("k").get_contact(i), "GET", "contacts/{}"), (lambda i: L("k").get_opportunity(i), "GET", "opportunities/{}"),
    (lambda i: L("k").get_list(i), "GET", "lists/{}"), (lambda i: L("k").list_accounts_of_list(i), "GET", "lists/{}/accounts"),
    (lambda i: L("k").list_contacts_of_list(i), "GET", "lists/{}/contacts"), (lambda i: L("k").get_email(i), "GET", "emails/{}"),
    (lambda i: L("k").list_opportunities_of_list(i), "GET", "lists/{}/opportunities"), (lambda i: L("k").get_meeting(i), "GET", "meetings/{}"),
    (lambda i: L("k").object_definitions(i), "GET", "objects/{}/definitions"),
]
OUTSIDE = ["../contacts/abc", "a/b", "..", ".", "", " ", "a%2Fb", "%2e%2e", None, True]


@pytest.fixture
def sent(monkeypatch):
    calls = []

    def send(self, request, **kwargs):
        calls.append(request)
        answer = requests.Response()
        answer.status_code, answer._content, answer.url, answer.request = 200, b'{"data": []}', request.url, request
        return answer
    monkeypatch.setattr(requests.Session, "send", send)
    return calls


@pytest.mark.parametrize("call, method, path", LIGHTFIELD)
def test_lightfield_keeps_its_address(sent, call, method, path):
    call("acc_01HX-y")
    assert [(r.method, r.url.split("?")[0].split("/v1/")[1]) for r in sent] == [(method, path.format("acc_01HX-y"))]


@pytest.mark.parametrize("value", OUTSIDE)
@pytest.mark.parametrize("call", [each[0] for each in LIGHTFIELD])
def test_lightfield_refuses_what_leaves_its_place(sent, call, value):
    with pytest.raises(PathSegmentRefused):
        call(value)
    assert sent == []


def test_instagram_publishes_on_the_account_given(sent):
    InstagramBusinessClient("t", 17841400000000000).publish_container("1")
    assert sent[0].url.split("?")[0].endswith("/17841400000000000/media_publish")


@pytest.mark.parametrize("value", ["../me", "1/2", "..", "1?x=2/..", "%2e%2e"])
def test_instagram_refuses_an_account_that_leaves_its_place(value):
    if "?" in value:
        assert InstagramBusinessClient("t", "1?x").ig_user_id == "1%3Fx"
    with pytest.raises(PathSegmentRefused):
        InstagramBusinessClient("t", value)


@pytest.mark.parametrize("value", ["../models/other", "a/b", "..", ""])
def test_gemini_refuses_a_model_that_leaves_its_place(sent, value):
    with pytest.raises(PathSegmentRefused):
        GeminiClient("k").chat([{"role": "user", "content": "x"}], model=value or "..")
    assert sent == []


def test_gemini_keeps_its_address():
    assert GeminiClient("k")._url("gemini-3-pro-image-preview", "generateContent") == f"{GeminiClient.BASE_URL}/models/gemini-3-pro-image-preview:generateContent"


@pytest.mark.parametrize("value", ["../fr/x", "a/b", "..", ""])
def test_an_agreement_is_read_at_its_place(sent, value):
    client = AccordsClient("https://h.example", "k")
    with pytest.raises(PathSegmentRefused):
        client.get(value)
    assert sent == []
    client.get("ACCOTEXT000051234567")
    assert sent[0].url == "https://h.example/api/fr/accords/ACCOTEXT000051234567"


def test_teamtailor_takes_a_plain_path(sent):
    client = TeamtailorClient("k")
    client.call("PATCH", "/candidates/12", json={})
    assert sent[0].url == f"{client.BASE_URL}/candidates/12"
    for path in ("/candidates/../jobs/1", "/candidates/", "/candidates/1?x=2", "/candidates/%2e%2e"):
        with pytest.raises(PathSegmentRefused):
            client.call("DELETE", path)
    assert len(sent) == 1


@pytest.mark.parametrize("value", ["", 0, True, "a"])
def test_forager_does_not_take_an_empty_account_for_none(value):
    with pytest.raises(PathSegmentRefused):
        ForagerClient("k", account_id=value)
    assert ForagerClient("k")._account_id is None


@pytest.mark.parametrize("call", [
    lambda c, v: c.create_coupon("CODE", {"discount_type": "percent", "percent_off": 10}, event_id=v),
    lambda c, v: c.create_coupon("CODE", {"discount_type": "percent", "percent_off": 10}, event_id="evt-1", ticket_type_id=v),
    lambda c, v: c.update_coupon("CODE", event_id=v)])
def test_luma_does_not_widen_a_coupon_to_the_calendar(sent, call):
    with pytest.raises(ValueError, match="is required"):
        call(LumaClient("k"), "")
    assert sent == []


def test_webflow_does_not_take_an_empty_locale_for_the_primary_one(sent):
    with pytest.raises(ValueError, match="leave it out"):
        WebflowClient("k", site_id="s").update_page("p1", title="x", locale_id="")
    assert sent == []


def test_a_replacement_is_not_widened(monkeypatch):
    sheets, slides = SheetsClient.__new__(SheetsClient), SlidesClient.__new__(SlidesClient)
    monkeypatch.setattr(SheetsClient, "_batch", lambda *_: pytest.fail("sent"))
    slides.slides_service = None
    for value in ("", "  "):
        with pytest.raises(SheetsClientError, match="leave it out"):
            sheets.find_replace("s1", "a", "b", range=value)
    with pytest.raises(ValueError, match="leave it out"):
        slides.replace_all_text("p1", "a", "b", page_object_ids=[])


@pytest.mark.parametrize("value", ["", " ", None])
def test_drive_does_not_remove_someone_unnamed(monkeypatch, value):
    client = DriveClient.__new__(DriveClient)
    monkeypatch.setattr(DriveClient, "list_permissions", lambda *_: [{"id": "anyoneWithLink"}])
    client.service = None
    with pytest.raises(DriveClientError, match="email"):
        client.unshare("f1", value)


@pytest.mark.parametrize("path", ["/../admin", "/a/../../admin", "/..", "/./a", "/%2e%2e/admin", "/%252e%252e/admin", "/..%2fadmin", "/..\\admin", "/a/..?x=1", "/..;/admin", "/..;x=1/admin",
                                  "/..%3b/admin", "/..%253B/admin", "/%2e%2e;x/admin", "/.;/a", "/a;x=%2f../b", "/%25252e%25252e/admin", "/..;a=b/x", "/..%3Fx/admin", "/..%23x/admin", "/a/..%253Fx", "/..%20/admin", "/%20../admin", "/a/..%2520", "/%2525252e%2525252e/x"])
@pytest.mark.parametrize("method", ["GET", "POST", "DELETE", None])
def test_the_generic_client_stays_under_its_base(sent, method, path):
    with pytest.raises(ValueError, match="relative to base_url"):
        client = HttpConnectorClient("https://h.example/api/v2", "none", {})
        client.request(method, path) if method else client.get_raw(path, max_bytes=10)
    assert sent == []


@pytest.mark.parametrize("path", ["/a", "/a/b%2Fc/", "/a..b/...", "/a?next=../x", "/a:run", "/files/v1.2/x.json", "/", "/v1/a;x=1/b", "/v1/a..b/c",
                                  "/v1/.../c", "/v1/a..;x=1", "/v1/;../b", "/a?next=/../x", "/a?x=..;/b", "/a%25b/c", "/a%2Fb;v=1"])
def test_the_generic_client_keeps_every_other_path(sent, path):
    HttpConnectorClient("https://h.example/api/v2", "none", {}).request("POST", path)
    assert sent[0].url == "https://h.example/api/v2" + path


@pytest.mark.parametrize("path", ["/%" + "25" * 40 + "2e./x", "/%" + "25" * 1_000_000, "/a%" + "25" * (_MAX_DECODINGS - 1) + "2F"])
def test_the_generic_client_refuses_a_path_encoded_without_end(sent, path):
    started = time.monotonic()
    with pytest.raises(ValueError, match="encoded too many times"):
        HttpConnectorClient("https://h.example/api/v2", "none", {}).request("POST", path)
    assert sent == [] and time.monotonic() - started < 5


def test_the_generic_client_sends_a_path_encoded_several_times(sent):
    path = "/a%" + "25" * (_MAX_DECODINGS - 2) + "2F"
    HttpConnectorClient("https://h.example/api/v2", "none", {}).request("POST", path)
    assert sent[0].url == "https://h.example/api/v2" + path
