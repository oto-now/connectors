"""Ce qu'une fonction dit envoyer (`send`, `sends`, `send_limits`, règle 36) : les cas communs contre la fabrique, la sortie
TypeScript, et la sortie Python servie, qui n'en porte rien."""
from __future__ import annotations

import copy
import re

import pytest

from fabrique import sends_cases as cases
from fabrique.descriptions import Description, DescriptionError, check_rules, check_schema, load_all
from fabrique.python import declared
from fabrique.sends import SEND_REFUSALS, limits_fields
from fabrique.served import served
from fabrique.typescript import connector_module, function_definition
from oto.connectors.custom_api.profile import CONNECTOR_KEYS, FUNCTION_KEYS

LOADED = cases.load()
HOSTED = LOADED.accepted["hosted"]
WHERE = "sends"
MARKS = ("send", "sends")


def _function(name: str, data: dict = HOSTED.data) -> dict:
    return next(f for f in data["functions"] if f["name"] == name)


@pytest.mark.parametrize("name", list(LOADED.accepted))
def test_an_accepted_description_passes_every_rule(name):
    check_schema(LOADED.accepted[name].data, WHERE)
    check_rules(LOADED.accepted[name].data, WHERE)


@pytest.mark.parametrize("case", LOADED.refused, ids=[case["name"] for case in LOADED.refused])
def test_a_refused_description_is_refused_by_its_rule(case):
    if case["refusal"] == cases.FORM:
        with pytest.raises(DescriptionError, match="does not match the description schema at (functions|connector)/"):
            check_schema(case["description"], WHERE)
        return
    check_schema(case["description"], WHERE)
    with pytest.raises(DescriptionError, match=rf"\(rule 36\): {case['refusal']}: "):
        check_rules(case["description"], WHERE)


def test_every_refusal_of_the_rule_has_a_case():
    assert {case["refusal"] for case in LOADED.refused} == {cases.FORM, *SEND_REFUSALS}


@pytest.mark.parametrize("name, told", [
    ("hosted_says_nothing", "write send: { kind, target } with its limits in send_limits if it sends something to someone, "
                            "or sends: false if it sends nothing to anyone"),
    ("hosted_shared_limited_says_nothing", "with send_limits, each sensitive function says whether it sends: write send: { kind, target }"),
    ("hosted_shared_limited_sends_without_limits", "a hosted account with send_limits needs send: { kind, target } with its limits in send_limits"),
    ("personal_says_nothing", "write sends: true if it sends something to someone, or sends: false"),
    ("sends_beside_send", "drop sends"),
    ("nothing_sent_by_an_effect_send", "write sends: true if the function sends, or drop effect: send if it sends nothing to anyone"),
    ("hosted_nothing_sent_by_an_effect_send", "write send: { kind, target } with its limits in send_limits if the function sends"),
    ("hosted_sends_without_limits", "needs send: { kind, target } with its limits in send_limits"),
    ("target_missing", "write send.target, the argument that names the recipient, or drop that limit"),
    ("target_optional", "send.target 'quoted_id' must be a required argument of the function, type: string"),
    ("send_from_a_personal_key", "write sends: true instead of send"),
    ("limit_of_a_kind_not_sent", "no function sends the kind invitation"),
    ("no_limits", "write send_limits.kinds.reply: { per_day: … }"),
])
def test_a_refusal_says_what_to_write(name, told):
    description = next(case["description"] for case in LOADED.refused if case["name"] == name)
    with pytest.raises(DescriptionError, match=re.escape(told)):
        check_rules(description, WHERE)


def test_a_case_that_the_fabrique_accepts_is_not_a_refused_case(tmp_path):
    text = cases.CASES.read_text(encoding="utf-8")
    broken = text.replace("functions.0.send.target, value: quoted_id", "functions.0.send.target, value: chat_id")
    assert broken != text
    path = tmp_path / "sends.yaml"
    path.write_text(broken, encoding="utf-8")
    with pytest.raises(DescriptionError, match="target_optional: the fabrique answers None, the file says send_target"):
        cases.load(path)


def test_typescript_carries_the_marks_and_the_limits_in_milliseconds():
    source = connector_module(HOSTED).source
    assert '  send: {"kind": "reply", "target": "chat_id", "messageId": "data.id"},\n' in source
    assert '  send: {"kind": "new_conversation"},\n' in source
    assert ('  sendLimits: {"intervalMs": 20000, "kinds": {"reply": {"perDay": 50, "perTargetPerDay": 20}, '
            '"new_conversation": {"perDay": 3, "afterLinkMs": 86400000}}},\n') in source
    assert limits_fields({"kinds": {"reply": {"per_day": 0}}}) == {"kinds": {"reply": {"perDay": 0}}}
    assert "  sends: true,\n" in connector_module(LOADED.accepted["personal"]).source


def test_nothing_is_deduced_when_a_function_says_nothing():
    """`effect: send` dit ce que fait la fonction ; ce qu'elle envoie sous plafond ou non ne s'en déduit pas."""
    function = {k: v for k, v in _function("delete_draft").items() if k != "sends"}
    source = function_definition("x", {**function, "effect": "send"})
    assert "send:" not in source and "sends:" not in source
    for description in load_all():
        written = sum(key in function for function in description.data["functions"] for key in MARKS)
        assert len(re.findall(r"^  sends?: ", connector_module(description).source, re.M)) == written, description.name


def test_the_python_description_is_the_one_of_the_same_file_without_them():
    """L'hôte Python ne plafonne aucun envoi et n'en tient pas la liste : rien ne le lui fait croire."""
    without = copy.deepcopy(HOSTED.data)
    for key in ("send_limits", "accounts_never_shared"):
        del without["connector"][key]
    for function in without["functions"]:
        for key in MARKS:
            function.pop(key, None)
    plain = Description(path=HOSTED.path, data=without)
    assert served(HOSTED) == served(plain)
    assert declared([HOSTED]) == declared([plain])
    assert "send" in _function("reply")


def test_a_custom_api_admits_none_of_these_keys():
    assert not {"send_limits", "accounts_never_shared"} & set(CONNECTOR_KEYS)
    assert not set(MARKS) & set(FUNCTION_KEYS)


def test_a_case_of_the_fabrique_alone_is_not_given_to_the_host():
    alone = [case["name"] for case in LOADED.refused if "fabrique_only" in case]
    source = cases.typescript_source(LOADED)
    assert len(alone) == 3 and not any(f'"{name}"' in source for name in alone)
    assert "sends_effect" not in source and '"sends_class"' in source
