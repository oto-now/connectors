"""Les cas communs du contrôle `same_id` (`connectors/_cases/same_id.yaml`), joués contre le moteur de la lib."""
from __future__ import annotations

import copy
import json

import pytest

import engine_fake
from fabrique import same_id_cases
from fabrique.descriptions import DescriptionError, check_rules
from oto.connectors.engine.errors import Refused

LOADED = same_id_cases.load()


def _play(case: dict):
    return engine_fake.play(LOADED.description.data, "get_member", {"member": case["asked"]},
                            engine_fake.answer(200, text=json.dumps(case["answer"])))


@pytest.mark.parametrize("case", LOADED.cases, ids=lambda case: case["name"])
def test_an_answer_about_another_record_is_replaced_by_the_refusal(case):
    if case["same"]:
        assert _play(case)[0] == case["answer"]
        return
    with pytest.raises(Refused, match="about another member") as error:
        _play(case)
    assert error.value.code == "other_member"


@pytest.mark.parametrize("change, message", [
    ({"argument": "nope"}, "same_id compares 'nope', which must be a required text argument"),
    ({"refusal": "nope"}, "same_id names refusal 'nope'"),
])
def test_the_fabrique_refuses_a_same_id_that_compares_nothing(change, message):
    description = copy.deepcopy(LOADED.description.data)
    description["functions"][0]["expect"][0].update(change)
    with pytest.raises(DescriptionError, match=message):
        check_rules(description, "cases")


def test_an_optional_argument_is_refused():
    description = copy.deepcopy(LOADED.description.data)
    function = description["functions"][0]
    function["input"]["required"] = []
    function["call"].update(path="/members", query={"member": "member"})
    del function["call"]["path_slashes"]
    with pytest.raises(DescriptionError, match="must be a required text argument"):
        check_rules(description, "cases")
