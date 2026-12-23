"""Identifiers placed in a path are validated before a request."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.microsoft import (
    CalendarClient,
    DirectoryClient,
    FilesClient,
    MailClient,
    OneNoteClient,
    TeamsClient,
    WorkbookClient,
)


@pytest.fixture(autouse=True)
def no_request(monkeypatch):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda value: DirectoryClient("token").remove_group_member("g1", value),
    lambda value: DirectoryClient("token").set_account_enabled(value, False),
    lambda value: OneNoteClient("token").delete_page(value),
    lambda value: FilesClient("token").upload(value, "note.txt", b"x"),
    lambda value: TeamsClient("token").post_chat_message(value, html="<p>x</p>"),
])
def test_an_invalid_identifier_is_refused_before_a_request(call, value):
    with pytest.raises(PathSegmentRefused):
        call(value)


@pytest.mark.parametrize("value", ["..", ".", "", "a/../b"])
@pytest.mark.parametrize("call", [
    lambda value: MailClient("token").delete(value),
    lambda value: MailClient("token").send_draft(value),
    lambda value: CalendarClient("token").delete_event(value),
])
def test_an_invalid_outlook_identifier_is_refused_before_a_request(call, value):
    with pytest.raises(PathSegmentRefused):
        call(value)


@pytest.mark.parametrize("path", ["Contracts/../nda.docx", "..", "Contracts//nda.docx", "a\\b.docx"])
def test_an_invalid_path_is_refused_before_a_request(path):
    with pytest.raises(PathSegmentRefused):
        FilesClient("token").create_folder("d1", "2026", parent_path=path)


@pytest.mark.parametrize("value", ["..", ".", "", "a/../b"])
@pytest.mark.parametrize("call", [
    lambda value: CalendarClient("token").update_event(value, {"subject": "x"}),
    lambda value: DirectoryClient("token").assign_licenses(value, add=["sku1"]),
    lambda value: MailClient("token").get_message(value, mailbox="shared@example.com"),
])
def test_an_invalid_identifier_is_refused_beside_a_valid_one(call, value):
    with pytest.raises(PathSegmentRefused):
        call(value)


@pytest.mark.parametrize("value", ["..", ".", "a/../b", "%2e%2e"])
def test_an_invalid_mailbox_is_refused_before_a_request(value):
    with pytest.raises(PathSegmentRefused):
        MailClient("token").get_message("m1", mailbox=value)


@pytest.mark.parametrize("call", [
    lambda: FilesClient("token").upload("d1", "note.txt", b"x", parent_id=""),
    lambda: FilesClient("token").create_folder("d1", "2026", parent_id=""),
    lambda: WorkbookClient("token").update_range("d1", "Sheet1", "A1", [["x"]]),
    lambda: WorkbookClient("token").update_range("d1", "Sheet1", "A1", [["x"]], item_id="", path=""),
    lambda: CalendarClient("token").create_event(subject="x", start="2026-01-05T10:00:00",
                                                 end="2026-01-05T11:00:00", calendar_id=""),
])
def test_a_blank_identifier_is_not_an_omitted_one(call):
    with pytest.raises(ValueError, match="must not be empty|is required"):
        call()
