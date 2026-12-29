"""Les cas communs du fichier dans un corps JSON (`connectors/_cases/inline_file.yaml`), côté Python, une ligne par cas.

Le moteur de la lib n'exécute pas `call.inline_files` : il refuse la fonction avant tout envoi (`Unsupported`). Les cas se
vérifient ici contre une référence bâtie à côté du moteur : la même fonction sans `inline_files`, chaque identifiant
remplacé par l'objet de son gabarit (le nom, le type et les octets en base64 standard du faux magasin), envoyée par le
moteur à un faux tiers ; un appel refusé l'est pour un identifiant inconnu (`not_found`) ou un total d'octets décodés
au-delà de `max_bytes` (`file_too_large`). Le paquet de l'hôte joue les mêmes cas, sortis par la fabrique dans
`ts/src/inline-file-cases.ts`, contre son moteur. Les fonctions refusées le sont par la fabrique (règle 29), avec leur
code.
"""
from __future__ import annotations

import base64
import copy
import re

import pytest
from jsonschema import Draft202012Validator

import engine_fake
from fabrique import inline_file_cases
from fabrique.descriptions import (INLINE_FILE_DEFAULT_MAX_BYTES, INLINE_FILE_REFUSALS, DescriptionError,
                                   check_rules, inline_file_refusal)
from oto.connectors import engine
from test_body_cases import sent

LOADED = inline_file_cases.load()
FUNCTIONS = {function["name"]: function for function in LOADED.description.data["functions"]}
WHERE = "connectors/_cases/inline_file.yaml"
MARKERS = {"{name}": "name", "{type}": "type"}


def _encoded(item: dict, stored: dict) -> dict:
    """L'objet que devient un fichier : chaque marqueur remplacé, chaque constante telle quelle."""
    octets = base64.b64encode(stored["text"].encode("utf-8")).decode("ascii")
    return {key: (octets if value == "{base64}" else stored[MARKERS[value]] if value in MARKERS else value)
            for key, value in item.items()}


def _reference(function: dict, given: dict) -> dict:
    """Ce que doit faire l'hôte, par référence : le refus de l'appel, ou la requête que le moteur envoie pour la même
    fonction sans `inline_files`, chaque identifiant remplacé par son objet."""
    declared = function["call"]["inline_files"]
    plain = copy.deepcopy(function)
    del plain["call"]["inline_files"]
    arguments = copy.deepcopy(given)
    for argument, ids in inline_file_cases.file_ids(function, given).items():
        if any(file_id not in LOADED.files for file_id in ids):
            return {"refusal": "not_found"}
        stored = [LOADED.files[file_id] for file_id in ids]
        types = declared[argument].get("types")
        if types is not None and any(s["type"] not in types for s in stored):
            return {"refusal": "file_type_refused"}
        if sum(len(s["text"].encode("utf-8")) for s in stored) > declared[argument].get("max_bytes", INLINE_FILE_DEFAULT_MAX_BYTES):
            return {"refusal": "file_too_large"}
        objects = [_encoded(declared[argument]["item"], s) for s in stored]
        first = declared[argument].get("first")
        if first is not None:
            text = arguments.pop(first["argument"])
            del plain["input"]["properties"][first["argument"]]
            plain["input"]["required"].remove(first["argument"])
            objects.insert(0, {key: text if value == "{value}" else value for key, value in first["item"].items()})
        arguments[argument] = objects if isinstance(given[argument], list) else objects[0]
        plain["input"]["properties"][argument] = {}
    description = {**LOADED.description.data, "functions": [plain]}
    return {"request": sent(description, plain, arguments)}


@pytest.mark.parametrize("case", LOADED.cases, ids=[case["name"] for case in LOADED.cases])
def test_inline_file_case(case):
    function = case["function"]
    assert Draft202012Validator(function["input"]).is_valid(case["input"])
    expected = {"refusal": case["refusal"]} if "refusal" in case else {"request": case["request"]}
    assert _reference(function, case["input"]) == expected


@pytest.mark.parametrize("function", LOADED.description.data["functions"], ids=list(FUNCTIONS))
def test_the_python_engine_refuses_the_function_before_anything_is_sent(function):
    case = next(case for case in LOADED.cases if case["function"]["name"] == function["name"])
    vendor = engine_fake.Vendor()
    with pytest.raises(engine.Unsupported, match=r"call\.inline_files"):
        engine.call(LOADED.description.data, function["name"], case["input"], credential={"api_key": "test-key-not-real"},
                    session=engine_fake.session(vendor))
    assert vendor.requests == []


def test_base64_is_standard_and_padded():
    """Les cas couvrent les trois longueurs modulo 3, donc un remplissage de zéro, un et deux `=`."""
    sizes = {len(stored["text"].encode("utf-8")) % 3 for stored in LOADED.files.values()}
    assert sizes == {0, 1, 2}
    bodies = [str(case["request"]["body"]) for case in LOADED.cases if "request" in case]
    assert any("==" in body for body in bodies) and not any("\\n" in body for body in bodies)


def test_every_call_refusal_has_a_case():
    assert {case["refusal"] for case in LOADED.cases if "refusal" in case} == set(inline_file_cases.CALL_REFUSALS)


@pytest.mark.parametrize("rejected", LOADED.rejected, ids=[rejected["name"] for rejected in LOADED.rejected])
def test_rejected_input_is_refused_by_the_schema(rejected):
    assert not Draft202012Validator(FUNCTIONS[rejected["function"]]["input"]).is_valid(rejected["input"])


@pytest.mark.parametrize("refused", LOADED.refused, ids=[refused["name"] for refused in LOADED.refused])
def test_refused_function_is_refused_by_rule_29(refused):
    function = refused["function"]
    code, argument, _reason = inline_file_refusal(function)
    assert code == refused["refusal"]
    expected = f"function {function['name']}: call.inline_files {argument!r}: {code}: "
    with pytest.raises(DescriptionError, match=re.escape(expected)):
        check_rules(inline_file_cases.alone(LOADED, function), WHERE)


def test_every_refusal_has_a_refused_function_in_order():
    assert INLINE_FILE_REFUSALS == ("inline_file_not_placed", "inline_file_multipart", "inline_file_method",
                                    "inline_file_paginated", "inline_file_argument_type", "inline_file_template",
                                    "inline_file_first", "inline_file_max_bytes")
    assert [refused["refusal"] for refused in LOADED.refused] == list(INLINE_FILE_REFUSALS)


@pytest.mark.parametrize("item", [
    {}, {"name": "{name}"}, {"a": "{base64}", "b": "{base64}"}, {"name": "{size}", "content": "{base64}"},
    {"name": "{name}.pdf", "content": "{base64}"}, {"content": " {base64}"},
], ids=["empty", "without_base64", "base64_twice", "unknown_marker", "interpolated", "base64_in_a_longer_text"])
def test_a_template_the_rule_refuses(item):
    function = copy.deepcopy(FUNCTIONS["send_message"])
    function["call"]["inline_files"]["document"]["item"] = item
    assert inline_file_refusal(function)[0] == "inline_file_template"


@pytest.mark.parametrize("item", [
    {"content": "{base64}"}, {"@odata.type": "#example.fileAttachment", "size": 1, "inline": True, "content": "{base64}"},
    {"content": "{base64}", "note": "a { brace"},
], ids=["base64_alone", "constants", "a_lone_brace"])
def test_a_template_the_rule_accepts(item):
    function = copy.deepcopy(FUNCTIONS["send_message"])
    function["call"]["inline_files"]["document"]["item"] = item
    assert inline_file_refusal(function) is None


def test_the_bounds_of_all_the_arguments_total_25_mib():
    function = copy.deepcopy(FUNCTIONS["send_message"])
    function["input"]["properties"]["other"] = {"type": "string"}
    function["call"]["body"]["other"] = "other"
    declared = function["call"]["inline_files"]
    declared["document"]["max_bytes"] = 26214399
    declared["other"] = {"item": {"content": "{base64}"}, "max_bytes": 1}
    assert inline_file_refusal(function) is None
    declared["other"]["max_bytes"] = 2
    assert inline_file_refusal(function)[0] == "inline_file_max_bytes"


def _described(change) -> dict:
    function = copy.deepcopy(FUNCTIONS["describe_files"])
    change(function, function["call"]["inline_files"]["documents"]["first"])
    return function


@pytest.mark.parametrize("change", [
    lambda function, first: function["input"]["required"].remove("question"),
    lambda function, first: function["input"]["required"].remove("documents"),
    lambda function, first: function["input"]["properties"]["question"].update(type="integer"),
    lambda function, first: first.update(item={"type": "text"}),
    lambda function, first: first.update(item={"a": "{value}", "b": "{value}"}),
    lambda function, first: first.update(item={"text": "Question: {value}"}),
    lambda function, first: first.update(item={"text": "{value}", "name": "{name}"}),
], ids=["text_optional", "files_optional", "not_a_text", "without_value", "value_twice", "interpolated", "a_file_marker"])
def test_a_first_element_the_rule_refuses(change):
    assert inline_file_refusal(_described(change))[0] == "inline_file_first"


def test_the_text_before_the_files_has_no_other_place():
    function = _described(lambda function, first: function["call"]["body"].update(question="question"))
    with pytest.raises(DescriptionError, match="'question' goes to two places"):
        check_rules(inline_file_cases.alone(LOADED, function), WHERE)


@pytest.mark.parametrize("max_bytes, code", [(1, None), (26214400, None), (0, "inline_file_max_bytes"),
                                             (26214401, "inline_file_max_bytes")])
def test_max_bytes_bounds(max_bytes, code):
    function = copy.deepcopy(FUNCTIONS["send_message"])
    function["call"]["inline_files"]["document"]["max_bytes"] = max_bytes
    assert (inline_file_refusal(function) or (None,))[0] == code


@pytest.mark.parametrize("change", [
    lambda fn: fn["call"].update(encode={"document": "json"}),
    lambda fn: fn["input"]["properties"].update(document={"type": "integer"}),
    lambda fn: fn["input"]["properties"].update(document={"type": "array", "items": {"type": "integer"}, "maxItems": 2}),
], ids=["encoded", "not_a_text", "list_of_numbers"])
def test_an_argument_type_the_rule_refuses(change):
    function = copy.deepcopy(FUNCTIONS["send_message"])
    change(function)
    assert inline_file_refusal(function)[0] == "inline_file_argument_type"


def test_the_whole_body_argument_need_not_be_an_object():
    """L'argument du corps entier qui porte un fichier est un identifiant : la règle 20 ne lui demande pas d'être un objet
    strict ; sans `inline_files`, le même argument est refusé (`body_argument_not_strict`)."""
    function = copy.deepcopy(FUNCTIONS["add_attachment"])
    check_rules(inline_file_cases.alone(LOADED, function), WHERE)
    del function["call"]["inline_files"]
    with pytest.raises(DescriptionError, match="body_argument_not_strict"):
        check_rules(inline_file_cases.alone(LOADED, function), WHERE)


def test_typescript_carries_the_resolved_inline_files():
    source = inline_file_cases.typescript_source(LOADED)
    assert '    inlineFiles: {"document": {"item": {"name": "{name}", "content": "{base64}"}, "maxBytes": 16}},\n' in source
    assert '    inlineFiles: {"file": {"item": {"@odata.type": "#example.fileAttachment", "name": "{name}", ' in source
    assert '"contentBytes": "{base64}"}, "maxBytes": 4194304}},\n' in source
    assert "export const inlineFileRefusedFunctions: readonly InlineFileRefusedFunction[]" in source
