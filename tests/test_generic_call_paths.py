"""The generic methods, which take a whole path, validate it before a request."""
import pytest
import requests

from oto.tools.common import FieldFilter
from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.common.plain_path import plain_path
from oto.tools.pennylane import PennylaneClient
from oto.tools.sellsy.client import SellsyClient
from oto.tools.silae.client import SilaeClient

PENNYLANE = lambda: PennylaneClient(api_key="k", field_filter=FieldFilter())  # noqa: E731


@pytest.mark.parametrize("path", ["..", "customers/../me", "customers/%2e%2e/me", "", "a\\..\\b", "a\\b", "a//b", "//a", "a?x=1", "a#b", "a%2Fb", "a b"])
@pytest.mark.parametrize("call", [
    lambda path: PENNYLANE().fetch(path),
    lambda path: PENNYLANE().post(path, {}),
    lambda path: PENNYLANE().put(path, {}),
    lambda path: PENNYLANE().delete(path),
    lambda path: SilaeClient("i", "s", "k", field_filter=FieldFilter()).call(path),
    lambda path: SellsyClient(client_id="i", client_secret="s").request("DELETE", path),
])
def test_a_path_that_leaves_its_place_is_refused_before_a_request(monkeypatch, call, path):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))
    monkeypatch.setattr(requests, "post", lambda *a, **k: pytest.fail("a request was sent"))
    with pytest.raises(PathSegmentRefused):
        call(path)


@pytest.mark.parametrize("path", ["v1/InfosSalaries/Liste", "customers/12", "credit-notes/12/contacts"])
def test_a_plain_path_leaves_as_given(path):
    assert plain_path(path, "path") == path
