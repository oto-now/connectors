"""Pennylane `list_changes`, joué par le moteur (`oto.connectors.engine`) contre un faux tiers, sans réseau.

`GET /changelogs/{resource}` prend `start_date` ou `cursor`, jamais les deux (400), et rend
`{items, has_more, next_cursor}`. L'hôte sert `{items, next_cursor, pages}` et renvoie chaque page suivante avec tous
les arguments de l'appel plus le curseur. Ici : un appel depuis `start_date` lit une page et sert `next_cursor` ; un
appel depuis `cursor` suit les pages sans jamais envoyer `start_date` ; l'entrée servie refuse `start_date` avec `cursor`
et avec `all_pages`, la seule voie par laquelle l'hôte enverrait les deux.
"""
from __future__ import annotations

import pytest
from jsonschema import Draft202012Validator

from engine_fake import answer, play, sent
from oto.connectors import descriptions
from oto.connectors.engine import transport

BASE = "https://app.pennylane.com/api/external/v2"
START = "2026-11-01T00:00:00Z"


@pytest.fixture(autouse=True)
def _no_wait(monkeypatch):
    monkeypatch.setattr(transport, "_sleep", lambda seconds: None)


@pytest.fixture(scope="module")
def pennylane() -> dict:
    return descriptions.load("pennylane")


def _page(ids: list[int], cursor: str | None, more: bool) -> dict:
    return answer(200, {"items": [{"id": i, "operation": "update", "processed_at": START} for i in ids],
                        "has_more": more, "next_cursor": cursor})


def _query(request) -> dict:
    return dict(sent(request, BASE)["query"])


def test_a_call_from_start_date_reads_one_page_and_serves_the_cursor(pennylane):
    result, vendor = play(pennylane, "list_changes", {"resource": "transactions", "start_date": START},
                          _page([1, 2], "c-2", True))
    assert result == {"items": [{"id": 1, "operation": "update", "processed_at": START},
                                {"id": 2, "operation": "update", "processed_at": START}],
                      "next_cursor": "c-2", "pages": 1}
    (request,) = vendor.requests
    assert sent(request, BASE)["path"] == "/changelogs/transactions"
    assert _query(request) == {"start_date": START}


def test_the_cursor_served_reads_the_following_pages_without_start_date(pennylane):
    result, vendor = play(pennylane, "list_changes", {"resource": "transactions", "cursor": "c-2", "all_pages": True},
                          _page([3], "c-3", True), _page([4], "c-4", True), _page([5], None, False))
    assert [item["id"] for item in result["items"]] == [3, 4, 5]
    assert (result["next_cursor"], result["pages"]) == (None, 3)
    assert [_query(request) for request in vendor.requests] == [{"cursor": "c-2"}, {"cursor": "c-3"}, {"cursor": "c-4"}]


def test_the_last_page_serves_no_cursor_whatever_next_cursor_holds(pennylane):
    result, _ = play(pennylane, "list_changes", {"resource": "transactions", "cursor": "c-9"},
                     _page([9], "c-10", False))
    assert result["next_cursor"] is None


@pytest.mark.parametrize("arguments, valid", [
    ({"resource": "transactions", "start_date": START}, True),
    ({"resource": "transactions", "start_date": START, "all_pages": False}, True),
    ({"resource": "transactions", "start_date": START, "max_pages": 3}, True),
    ({"resource": "transactions", "cursor": "c-2"}, True),
    ({"resource": "transactions", "cursor": "c-2", "all_pages": True, "max_pages": 3}, True),
    ({"resource": "transactions", "start_date": START, "cursor": "c-2"}, False),
    ({"resource": "transactions", "start_date": START, "all_pages": True}, False),
])
def test_the_served_input_never_lets_start_date_leave_with_a_cursor(pennylane, arguments, valid):
    function = next(f for f in pennylane["functions"] if f["name"] == "list_changes")
    assert Draft202012Validator(function["input"]).is_valid(arguments) is valid
