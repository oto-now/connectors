"""A `/` in an identifier: a write sends one only to a service that documents it; a read, where a real value holds one."""
import pytest
import requests

from oto.tools.airtable.client import AirtableClient
from oto.tools.allo.client import AlloClient
from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.folk.client import FolkClient
from oto.tools.github.client import GitHubClient
from oto.tools.grain.client import GrainClient
from oto.tools.lemlist.client import LemlistClient
from oto.tools.microsoft import CalendarClient, FilesClient, MailClient, OneNoteClient, PowerBIClient
from oto.tools.posthog.client import PostHogClient
from oto.tools.typeform.client import TypeformClient
from oto.tools.unipile import UnipileClient

GROUP, OBJECT = (f"{prefix}_00000000-0000-4000-8000-000000000001" for prefix in ("grp", "obj"))


class Answer:
    status_code, ok, content, headers, text, reason, url = 200, True, b"{}", {}, "{}", "OK", ""

    def json(self):
        return {}

    def raise_for_status(self):
        return None


@pytest.fixture
def sent(monkeypatch):
    urls = []
    monkeypatch.setattr(requests.Session, "request", lambda self, method, url, **k: urls.append(url) or Answer())
    return urls


def folk():
    return FolkClient(api_key="k", min_interval_s=0)


@pytest.mark.parametrize("value", ["a/b", "a%2fb", "a%252Fb"])
@pytest.mark.parametrize("call", [
    lambda v: AirtableClient("k").delete_record("app1", v, "rec1"),
    lambda v: AirtableClient("k").create_records("app1", v, [{"fields": {}}]),
    lambda v: AlloClient("k").delete_tag(v),
    lambda v: folk().delete_deal(GROUP, OBJECT, object_type=v),
    lambda v: folk().update_group_custom_field(GROUP, "person", v, name="x"),
    lambda v: folk().delete_interaction(v, "per_1"),
    lambda v: GitHubClient(token="t").remove_label("o", "r", 3, v),
    lambda v: GrainClient("k").remove_tag("r1", v),
    lambda v: LemlistClient("k").delete_contact(v),
    lambda v: MailClient("token").list_folders(mailbox=v),
    lambda v: TypeformClient("k").delete_webhook("f1", v),
])
def test_a_write_refuses_it(sent, call, value):
    with pytest.raises(PathSegmentRefused, match="must not hold a slash"):
        call(value)
    assert sent == []


@pytest.mark.parametrize("call, path", [
    (lambda: AirtableClient("k").get_record("app1", "Leads / 2026", "rec1"), "/app1/Leads%20%2F%202026/rec1"),
    (lambda: folk().get_deal(GROUP, OBJECT, object_type="Deals / 2026"), f"/groups/{GROUP}/Deals%20%2F%202026/{OBJECT}"),
    (lambda: LemlistClient("k").get_unsubscribed_variable("https://www.example.com/in/jane"), "/variables/https%3A%2F%2Fwww.example.com%2Fin%2Fjane"),
    (lambda: LemlistClient("k").resubscribe_variable("https://www.example.com/in/jane"), "/variables/https%3A%2F%2Fwww.example.com%2Fin%2Fjane"),
    (lambda: MailClient("token").get_message("a/b=="), "/me/messages/a%2Fb%3D%3D"),
    (lambda: CalendarClient("token").get_event("a/b=="), "/me/events/a%2Fb%3D%3D"),
    (lambda: FilesClient("token").search_items("d1", "quote/invoice 10%"), "/drives/d1/root/search(q='quote%2Finvoice%2010%25')"),
    (lambda: TypeformClient("k").get_webhook("f1", "crm/eu"), "/forms/f1/webhooks/crm%2Feu"),
])
def test_it_is_sent_encoded_where_a_real_value_holds_one(sent, call, path):
    call()
    assert sent[0].split("?")[0].endswith(path)


def test_airtable_names_the_id_to_give(sent):
    with pytest.raises(PathSegmentRefused, match="`tbl…`"):
        AirtableClient("k").delete_record("app1", "a/b", "rec1")
    with pytest.raises(PathSegmentRefused, match="`fld…`"):
        AirtableClient("k").upload_attachment("app1", "rec1", "a/b", filename="a.txt", content_type="text/plain", file_b64="eA==")


@pytest.mark.parametrize("build", [
    lambda: PowerBIClient("token").execute_query("d1", "EVALUATE x", workspace_id=""),
    lambda: PostHogClient("phx_k", project_id=""),
    lambda: UnipileClient(api_key="k", account_id="").send_message("c1", "Hello"),
    lambda: OneNoteClient("token", group_id=""),
    lambda: OneNoteClient("token", site_id=""),
    lambda: CalendarClient("token").create_event(subject="A", start="2026-01-01T09:00:00", end="2026-01-01T10:00:00", calendar_id=""),
])
def test_an_empty_identifier_does_not_choose_for_the_person(sent, build):
    with pytest.raises(PathSegmentRefused):
        build()
    assert sent == []
