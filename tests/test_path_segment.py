"""Une valeur placée dans un chemin (`oto.tools.common.path_segment`) : les cas communs de
`connectors/_cases/path_segment.yaml`, joués aussi par `ts/test/path-segment.test.ts`, et l'adresse que `requests` prépare."""
import pathlib

import pytest
import requests
import yaml

from oto.tools.common.path_segment import PathSegmentRefused, path_segment

CASES = yaml.safe_load((pathlib.Path(__file__).resolve().parent.parent / "connectors" / "_cases" / "path_segment.yaml")
                       .read_text(encoding="utf-8"))["cases"]


def _play(case):
    return path_segment(case["value"], "item", slashes=case.get("slashes"), pattern=case.get("pattern"))


def test_case_names_are_unique_and_each_case_says_its_outcome():
    assert len({case["name"] for case in CASES}) == len(CASES)
    assert all(("written" in case) != ("refused" in case) for case in CASES)


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_case(case):
    if "written" in case:
        assert _play(case) == case["written"]
        return
    with pytest.raises(PathSegmentRefused) as refused:
        _play(case)
    assert str(refused.value) == f"item {case['refused']}"


@pytest.mark.parametrize("case", [case for case in CASES if "written" in case], ids=lambda case: case["name"])
def test_what_is_written_reaches_the_vendor_unchanged(case):
    url = f"https://api.example.test/lists/l1/items/{_play(case)}/end"
    assert requests.Request("DELETE", url).prepare().url == url


def test_half_a_surrogate_pair_is_refused():
    with pytest.raises(PathSegmentRefused, match="control character"):
        path_segment("a\ud800", "item")


def test_a_refusal_never_repeats_the_value():
    with pytest.raises(PathSegmentRefused) as refused:
        path_segment("ada@example.test/x", "email")
    assert "ada" not in str(refused.value)


def test_a_vendor_may_want_a_character_as_is():
    assert path_segment("ada@example.test", "email", safe="@") == "ada@example.test"


@pytest.mark.parametrize("options", [{"safe": "/"}, {"safe": "%"}, {"safe": "?"}, {"slashes": "yes"}])
def test_an_option_that_would_open_the_path_is_an_error_of_the_code(options):
    with pytest.raises(TypeError):
        path_segment("a", "item", **options)
