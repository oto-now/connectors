"""Identifiers placed in a path are validated before a request."""
import jsonschema
import pytest
import requests

from oto.connectors import descriptions
from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.folk.client import FolkClient


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda client, value: client.delete_person(value),
    lambda client, value: client.delete_note(value),
    lambda client, value: client.update_group(value, name="x"),
])
def test_an_invalid_identifier_is_refused_before_a_request(monkeypatch, call, value):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))
    with pytest.raises(PathSegmentRefused):
        call(FolkClient(api_key="k", min_interval_s=0), value)


@pytest.fixture
def no_network(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise AssertionError("a request was sent")
    monkeypatch.setattr("requests.sessions.Session.request", refuse)


GROUP, OBJECT = (f"{prefix}_00000000-0000-4000-8000-000000000001" for prefix in ("grp", "obj"))


@pytest.mark.parametrize("word", ["members", "custom-fields", "person", "Company", " MEMBERS "])
def test_a_reserved_word_is_no_object_type(word, no_network):
    with pytest.raises(ValueError, match="reserved"):
        FolkClient(api_key="k").get_deal(GROUP, OBJECT, object_type=word)
    function = next(f for f in descriptions.load("folk")["functions"] if f["name"] == "get_deal")
    given = {"group_id": GROUP, "object_type": word, "deal_id": OBJECT}
    assert not jsonschema.Draft202012Validator(function["input"]).is_valid(given)
    assert jsonschema.Draft202012Validator(function["input"]).is_valid(given | {"object_type": "Deals / 2026"})


@pytest.mark.parametrize("group, one", [("grp_1", OBJECT), (GROUP, "obj_1"), (GROUP[:-1] + ".", OBJECT), ("..", OBJECT), (GROUP, ".."),
                                        (GROUP, None)])
def test_a_folk_identifier_has_the_documented_form(group, one, no_network):
    client = FolkClient(api_key="k")
    for call in (client.get_deal, client.update_deal, client.delete_deal):
        with pytest.raises(PathSegmentRefused, match="group_id|id "):
            call(group, one)


@pytest.mark.parametrize("name", ["people", "companies", "notes"])
def test_an_object_type_stays_under_its_group(name, monkeypatch):
    sent = []

    class Answer:
        status_code, ok, content, headers, text = 200, True, b"{}", {}, "{}"

        def json(self):
            return {}

    def record(_session, method, url, **_kwargs):
        sent.append((method, url.split("/v1/")[1]))
        return Answer()

    monkeypatch.setattr("requests.sessions.Session.request", record)
    client = FolkClient(api_key="k")
    client.update_deal(GROUP, OBJECT, object_type=name, name="x")
    client.delete_deal(GROUP, OBJECT, object_type=name)
    assert sent == [("PATCH", f"groups/{GROUP}/{name}/{OBJECT}"), ("DELETE", f"groups/{GROUP}/{name}/{OBJECT}")]
    for call in (lambda v: client.update_deal(v, OBJECT, object_type=name, name="x"),
                 lambda v: client.delete_deal(v, OBJECT, object_type=name)):
        with pytest.raises(ValueError):
            call("..")
    assert len(sent) == 2
