"""Le chemin d'une requête, du moteur (`oto.connectors.engine`) et des clients écrits à la main, passe par `path_segment` : un
identifiant invalide est refusé sans que rien ne parte ; une barre oblique légitime est déclarée (`call.path_slashes`,
règle 33)."""
import copy
import pathlib

import pytest
import yaml

from engine_fake import Vendor, answer, session
from fabrique.descriptions import DescriptionError, check_rules
from oto.connectors import descriptions, engine
from oto.connectors.engine import InvalidArguments, request
from oto.tools.airtable import AirtableClient
from oto.tools.attio import AttioClient
from oto.tools.folk import FolkClient
from oto.tools.grain import GrainClient
from oto.tools.hubspot import HubSpotClient
from oto.tools.posthog import PostHogClient
from oto.tools.yousign import YousignClient

CONNECTORS = pathlib.Path(__file__).resolve().parent.parent / "connectors"
INVALID = ("..", ".", "%2e%2e", "../x", "a\\b", "a\nb", " ")


def _call(connector, name, arguments, vendor):
    return engine.call(descriptions.load(connector), name, arguments, credential={"api_key": "k"}, session=session(vendor))


@pytest.mark.parametrize("value", INVALID + ("a/b",))
def test_the_engine_refuses_an_invalid_identifier(value):
    vendor = Vendor(answer(200, {}))
    with pytest.raises(InvalidArguments, match="argument user_id must not"):
        _call("folk", "get_user", {"user_id": value}, vendor)
    assert vendor.requests == []


@pytest.mark.parametrize("value", [["a"], {"id": "a"}, True, 1.5], ids=str)
def test_the_engine_refuses_a_value_that_is_neither_a_text_nor_an_integer(value):
    with pytest.raises(InvalidArguments, match="user_id must be a text or an integer"):
        request._path({"name": "get_user", "call": {"path": "/users/{user_id}"}}, {"user_id": value})


def _examples():
    for name in sorted(path.stem for path in pathlib.Path(descriptions.__path__[0]).glob("[a-z]*.py")):
        for function in descriptions.load(name)["functions"]:
            for example in function.get("examples") or []:
                if "{" in (function.get("call") or {}).get("path", ""):
                    yield pytest.param(function, example["input"], id=f"{name}.{function['name']}: {example['title']}")


@pytest.mark.parametrize("function, given", _examples())
def test_every_example_of_a_description_has_a_valid_path(function, given):
    defaults = {name: schema["default"] for name, schema in function["input"]["properties"].items() if "default" in schema}
    assert request._path(function, defaults | given).startswith("/")


CLIENTS = {
    "airtable": lambda v: AirtableClient(api_key="k").delete_record("app1", "Table", v),
    "attio": lambda v: AttioClient(api_key="k").notes.delete(v),
    "folk": lambda v: FolkClient(api_key="k").delete_note(v),
    "grain": lambda v: GrainClient(api_key="k").delete_hook(v),
    "hubspot": lambda v: HubSpotClient(api_key="k").delete_object("contacts", v),
    "posthog": lambda v: PostHogClient(api_key="k").query("select 1", project_id=v),
    "yousign": lambda v: YousignClient(api_key="k").delete_field("s1", "d1", v),
}


@pytest.fixture
def no_network(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise AssertionError("a request was sent")
    monkeypatch.setattr("requests.sessions.Session.request", refuse)


@pytest.mark.parametrize("value", INVALID)
@pytest.mark.parametrize("client", sorted(CLIENTS))
def test_a_client_refuses_an_invalid_identifier(client, value, no_network):
    with pytest.raises(ValueError, match="must not"):
        CLIENTS[client](value)


def test_path_slashes_names_an_argument_of_the_path():
    description = yaml.safe_load((CONNECTORS / "typeform" / "connector.yaml").read_text(encoding="utf-8"))
    check_rules(description, "typeform")
    wrong = copy.deepcopy(description)
    function = next(f for f in wrong["functions"] if f["name"] == "get_webhook")
    function["call"]["path_slashes"] = {"label": "kept"}
    with pytest.raises(DescriptionError, match="path_slashes names 'label'"):
        check_rules(wrong, "typeform")
