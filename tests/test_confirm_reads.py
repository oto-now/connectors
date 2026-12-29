"""Les lectures faites avant l'accord (`confirm.reads`, règle 34) : les cas communs contre la fabrique, la sortie
TypeScript, et la sortie Python servie, qui n'en porte aucune."""
from __future__ import annotations

import copy
import re

import pytest

from fabrique import confirm_reads_cases as cases
from fabrique.confirm_reads import CONFIRM_READS_REFUSALS, confirm_reads_refusal
from fabrique.descriptions import Description, DescriptionError, check_rules, check_schema, load_all
from fabrique.served import served
from fabrique.typescript import function_definition
from oto.connectors.rules.checks import check_arguments

LOADED = cases.load()
DATA = LOADED.description.data
WHERE = "confirm_reads"


def _function(name: str, data: dict = DATA) -> dict:
    return next(f for f in data["functions"] if f["name"] == name)


def test_the_functions_of_the_cases_are_accepted():
    check_schema(DATA, WHERE)
    check_rules(DATA, WHERE)
    assert [f["name"] for f in DATA["functions"] if "reads" in f.get("confirm", {})] == [
        "send_draft", "send_message", "close_chat", "send_to_number", "cancel_meeting"]


@pytest.mark.parametrize("refused", LOADED.refused, ids=[refused["name"] for refused in LOADED.refused])
def test_a_refused_case_is_refused_and_its_function_without_reads_is_not(refused):
    changed = cases.with_refused(DATA, refused)
    if refused["refusal"] == cases.FORM:
        with pytest.raises(DescriptionError, match="does not match the description schema at functions/"):
            check_schema(changed, WHERE)
    else:
        check_schema(changed, WHERE)
        expected = f"function {refused['of']}: confirm.reads (rule 34): {refused['refusal']}: "
        with pytest.raises(DescriptionError, match=re.escape(expected)):
            check_rules(changed, WHERE)
    _function(refused["of"], changed)["confirm"] = {"summary": "S"}
    check_schema(changed, WHERE)
    check_rules(changed, WHERE)


def test_every_refusal_of_the_rule_has_a_case():
    assert {refused["refusal"] for refused in LOADED.refused} == {cases.FORM, *CONFIRM_READS_REFUSALS}


def test_a_case_that_the_fabrique_accepts_is_not_a_refused_case(tmp_path):
    text = cases.CASES.read_text(encoding="utf-8")
    broken = text.replace("reads: [{ function: get_billed_chat,", "reads: [{ function: get_chat,")
    assert broken != text
    path = tmp_path / "confirm_reads.yaml"
    path.write_text(broken, encoding="utf-8")
    with pytest.raises(DescriptionError, match="read_billed: the fabrique answers None, the file says confirm_read_function"):
        cases.load(path)


def test_typescript_qualifies_the_read_and_keeps_the_rest():
    source = function_definition("x", _function("send_draft"))
    assert '''  confirm: {
    summary: "Send draft {draft_id}.",
    reads: [
      {
        "function": "x.get_draft",
        "arguments": {"draft_id": {"argument": "draft_id"}, "format": {"value": "full"}},
        "show": {"draft": {"kind": "mail", "path": "message.payload", "label": "Draft"}}
      }
    ],
  },
''' in source
    without = copy.deepcopy(_function("send_draft"))
    del without["confirm"]["reads"]
    assert '  confirm: { summary: "Send draft {draft_id}." },\n' in function_definition("x", without)


def test_a_condition_on_a_number_is_named_as_the_host_reads_it():
    source = re.sub(r"\s+", " ", function_definition("x", _function("send_to_number")))
    assert '{"path": "is_group", "equals": false, "message": "this conversation is a group."}' in source
    assert '{ "path": "contact", "sameNumberAs": "to", "message": "this conversation is with another number' in source
    assert "same_number_as" not in source


@pytest.mark.parametrize("condition, told", [
    ({"path": "contact"}, "write { path, equals, message } or { path, same_number_as, message }, one of the two"),
    ({"path": "contact", "same_number_as": "note"}, "same_number_as 'note' must be a required argument of 'send_to_number', type: string"),
    ({"path": "contact", "same_number_as": "text"}, "write pattern: '^\\\\+[1-9][0-9]{7,14}$', or a stricter one that starts with ^\\+"),
])
def test_a_refused_condition_says_what_to_write(condition, told):
    function = copy.deepcopy(_function("send_to_number"))
    function["confirm"]["reads"][0]["require"] = [{**condition, "message": "M"}]
    assert told in confirm_reads_refusal(function, DATA["functions"])[1]


def test_the_python_description_is_the_one_of_the_same_file_without_reads():
    """Le moteur Python ne fait pas ces lectures : la description servie est celle du fichier qui ne les déclare pas."""
    without = copy.deepcopy(DATA)
    for function in without["functions"]:
        function.get("confirm", {}).pop("reads", None)
    path = LOADED.description.path
    assert served(Description(path=path, data=DATA)) == served(Description(path=path, data=without))
    assert "reads" in _function("send_draft")["confirm"]


def test_no_served_description_carries_reads():
    for description in load_all():
        for function in served(description)["functions"]:
            assert "reads" not in function.get("confirm", {}), f"{description.name}.{function['name']}"


def test_a_function_without_reads_is_not_judged_by_rule_34():
    assert confirm_reads_refusal(_function("get_chat"), DATA["functions"]) is None
    assert confirm_reads_refusal({**_function("get_chat"), "confirm": {"by": "host"}}, []) is None


def test_an_empty_404_follows_a_read_that_found_the_same_object():
    listed = {"kind": "list", "path": "data", "label": "Earlier", "empty": "none", "filled": "yes"}
    first = {"function": "get_chat", "arguments": {"chat_id": {"argument": "chat_id"}},
             "show": {"name": {"kind": "value", "path": "name", "label": "Conversation"}}}
    second = {"function": "list_chats", "arguments": {"user_id": {"argument": "chat_id"}}, "show": {"history": listed},
              "not_found": "empty"}

    def refusal(*reads):
        return confirm_reads_refusal({**_function("close_chat"), "confirm": {"summary": "S", "reads": list(reads)}}, DATA["functions"])

    assert refusal(first, second) is None
    assert refusal(second)[0] == "confirm_read_not_found"


@pytest.mark.parametrize("pattern, imposed", [
    (r"^\+[1-9][0-9]{7,14}$", True), (r"^\+33[1-9][0-9]{8}$", True), (r"^\+\d{8,15}$", True),
    (None, False), ("", False), (r"^[0-9]+$", False), (r"\+[0-9]+", False), (r"^[+][0-9]+$", False),
    (r"^\+?[0-9]+$", False), (r"^\+*[0-9]+$", False), (r"^\+{0,1}[0-9]+$", False), (r"^\+[0-9]+$|^0[0-9]{9}$", False),
])
def test_the_pattern_of_a_compared_number_imposes_the_international_form(pattern, imposed):
    data = copy.deepcopy(DATA)
    function = next(f for f in data["functions"] if f["name"] == "send_to_number")
    to = function["input"]["properties"]["to"]
    del to["pattern"]
    if pattern is not None:
        to["pattern"] = pattern
    refusal = confirm_reads_refusal(function, data["functions"])
    assert (refusal is None) is imposed
    assert imposed or refusal[0] == "confirm_read_condition"


def test_a_case_of_the_fabrique_alone_is_not_given_to_the_host():
    alone = [case["name"] for case in LOADED.refused if "fabrique_only" in case]
    source = cases.typescript_source(LOADED)
    assert len(alone) == 4 and not any(f'"{name}"' in source for name in alone)
    assert '"same_number_as_an_unknown_argument"' in source


def _only_compared(summary: str) -> dict:
    """La fonction des cas, dont `to` ne part plus : la lecture désigne la conversation par `chat_id`, qui part."""
    function = copy.deepcopy(_function("send_to_number"))
    function["call"]["body"] = {name: argument for name, argument in function["call"]["body"].items() if argument != "to"}
    function["confirm"]["summary"] = summary
    return function


def test_an_argument_that_is_only_compared_may_go_nowhere_in_the_call():
    function = _only_compared("Send to {to} in {chat_id}: {text}")
    check_arguments(function, "here")
    del function["confirm"]["reads"]
    with pytest.raises(DescriptionError, match="argument\\(s\\) to go nowhere in call"):
        check_arguments(function, "here")


@pytest.mark.parametrize("summary, told", [
    ("Send to {to}: {text}", "confirm.summary must name {chat_id}"),
    ("Send in {chat_id}: {text}", "confirm.summary must name {to}"),
    ("Send {text}", "confirm.summary must name {chat_id} and {to}"),
])
def test_the_summary_names_the_compared_argument_and_the_one_that_leaves(summary, told):
    with pytest.raises(DescriptionError, match=re.escape(told)):
        check_arguments(_only_compared(summary), "here")


def test_the_compared_person_is_read_by_an_argument_that_leaves():
    function = _only_compared("Send to {to} in {chat_id}: {text}")
    function["confirm"]["reads"][0]["arguments"] = {"chat_id": {"value": "c-1"}}
    with pytest.raises(DescriptionError, match="must name the person by an argument that goes in call"):
        check_arguments(function, "here")
