"""Identifiers placed in a path are validated before a request."""
import httplib2
import pytest
from google.oauth2.credentials import Credentials

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.google._requests import GoogleRequest
from oto.tools.google.calendar.lib.calendar_client import CalendarClient
from oto.tools.google.chat.lib.chat_client import ChatClient
from oto.tools.google.drive.lib.drive_client import DriveClient
from oto.tools.google.gmail.lib.gmail_client import GmailClient
from oto.tools.google.sheets.lib.sheets_client import SheetsClient
from oto.tools.google.slides.lib.slides_client import SlidesClient
from oto.tools.google.tasks.lib.tasks_client import TasksClient

CREDENTIALS = Credentials("token")


@pytest.fixture(autouse=True)
def no_request(monkeypatch):
    monkeypatch.setattr(httplib2.Http, "request", lambda *a, **k: pytest.fail("a request was sent"))


@pytest.mark.parametrize("value", ["..", ".", ""])
@pytest.mark.parametrize("call", [
    lambda value: CalendarClient(CREDENTIALS).delete_event(value),
    lambda value: CalendarClient(CREDENTIALS).delete_event("e1", calendar_id=value),
    lambda value: GmailClient(CREDENTIALS).delete_draft(value),
    lambda value: GmailClient(CREDENTIALS).trash_message(value),
    lambda value: GmailClient(CREDENTIALS).archive_messages(["m1", value]),
    lambda value: SheetsClient(CREDENTIALS).clear(value, "A1:B2"),
    lambda value: TasksClient(CREDENTIALS).delete_task(value),
    lambda value: ChatClient(CREDENTIALS).send(f"spaces/{value}", "text"),
])
def test_an_invalid_identifier_is_refused_before_a_request(call, value):
    with pytest.raises(PathSegmentRefused):
        call(value)


def test_the_name_of_a_tab_may_hold_a_slash_in_a_range():
    request = SheetsClient(CREDENTIALS).sheets.values().get(spreadsheetId="s1", range="Jan/Feb 50%!A1:B2")
    assert request.uri.split("?")[0].endswith("/spreadsheets/s1/values/Jan%2FFeb%2050%25%21A1%3AB2")


@pytest.mark.parametrize("call, name", [
    (lambda: CalendarClient(CREDENTIALS).delete_event("a/b"), "identifier in events"),
    (lambda: SheetsClient(CREDENTIALS).clear("a/b", "A1"), "identifier in spreadsheets"),
    (lambda: SheetsClient(CREDENTIALS).clear("s1", "../x"), "range"),
    (lambda: GmailClient(CREDENTIALS).trash_message("a/b"), "identifier in messages"),
])
def test_a_refusal_names_what_it_refuses(call, name):
    with pytest.raises(PathSegmentRefused, match=f"^{name} must not"):
        call()


@pytest.mark.parametrize("address", ["spaces/a?x=1/messages?alt=json", "spaces/a#/messages?alt=json", "spaces/a/messages?alt=json#b"])
def test_an_address_holds_neither_a_second_query_nor_a_fragment(address):
    with pytest.raises(PathSegmentRefused, match="'#' nor '\\?'"):
        GoogleRequest(None, None, f"https://chat.googleapis.com/v1/{address}")


@pytest.mark.parametrize("call", [
    lambda: DriveClient(credentials=CREDENTIALS).move_file("f1", ""),
    lambda: DriveClient(credentials=CREDENTIALS).create_folder("A", parent_folder_id=""),
    lambda: DriveClient(credentials=CREDENTIALS).upload_bytes(b"x", "a.txt", folder_id=""),
    lambda: DriveClient(credentials=CREDENTIALS).delete_file("a/b"),
    lambda: SheetsClient(CREDENTIALS).copy_sheet("s1", 0, to_spreadsheet_id=""),
    lambda: SlidesClient(credentials=CREDENTIALS).move_to_folder("f1", ""),
    lambda: SlidesClient(credentials=CREDENTIALS).create_folder("A", parent_folder_id=""),
    lambda: SlidesClient(credentials=CREDENTIALS).create_presentation("A", folder_id=""),
])
def test_an_empty_identifier_is_not_an_omitted_one(call):
    with pytest.raises(PathSegmentRefused):
        call()


def test_archive_messages_takes_any_iterable(monkeypatch):
    sent = []

    def answer(self, uri, *args, **kwargs):
        sent.append(uri.split("?")[0].rsplit("/messages/")[-1])
        return httplib2.Response({"status": "200"}), b'{"id": "m"}'

    monkeypatch.setattr(httplib2.Http, "request", answer)
    assert len(GmailClient(CREDENTIALS).archive_messages(iter(["m1", "m2"]))) == 2
    assert sent == ["m1/modify", "m2/modify"]
