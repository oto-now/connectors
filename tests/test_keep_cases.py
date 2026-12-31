"""Les cas communs de `output.keep` (`connectors/_cases/keep.yaml`), joués côté Python, une ligne par cas.

Ils se jouent contre le moteur de la lib (`oto.connectors.engine`), qui appelle la fonction du cas devant un faux tiers
(`engine_fake`) rendant la réponse du cas, et taille sa sortie par `oto.connectors.serve` (`shaped`, `items_of`), à la
sémantique du format (`docs/conception/sortie.md`) ; le paquet de l'hôte joue les mêmes cas, sortis par la fabrique dans
`ts/src/keep-cases.ts`, contre son moteur. Un cas refusé (`keep_not_an_object`, `keep_path_missing`) fait échouer l'appel (`ServeError`),
sans jamais dire la valeur. Les sorties refusées le sont par la fabrique (règle 32), avec leur code et le chemin
qu'elles nomment ; celles de l'exemple de réponse (`output.sample`) ne valent que pour la fabrique et ne sortent pas en
TypeScript.
"""
from __future__ import annotations

import copy
import itertools
import json
import re

import pytest
from jsonschema import Draft202012Validator

import engine_fake
from fabrique import keep_cases
from fabrique.descriptions import DescriptionError, check_rules, output_refusal_at, schema
from oto.connectors import serve

LOADED = keep_cases.load()
SHAPED = [case for case in LOADED.cases if "shaped" in case]
REFUSED_ANSWERS = [case for case in LOADED.cases if "refusal" in case]


def shaped(answer, output: dict):
    """Ce que sert `oto.connectors.serve` : `strip`, puis `keep`, puis `projection`, sur la réponse, ou sur chaque élément
    de la liste `items`."""
    if "items" in output:
        return serve.items_of({"name": "carrier", "output": output}, [answer])
    return serve.shaped(answer, output)


def served(case: dict):
    """Ce que le moteur rend de la réponse du cas, appelé avec l'exemple de la fonction : la liste `items` taillée, ou la
    réponse taillée (`serve.result` : un objet tel quel, `{}` pour rien, `{"value": …}` pour une autre valeur)."""
    function = case["function"]
    result, _ = engine_fake.play(LOADED.description.data, function["name"], function["examples"][0]["input"],
                                 engine_fake.answer(200, text=json.dumps(case["answer"])))
    if "items" in function["output"]:
        assert set(result) == {"items", "next_cursor", "pages"}
        return result["items"]
    return result


def expected(case: dict):
    shaped_answer = case["shaped"]
    if "items" in case["function"]["output"] or isinstance(shaped_answer, dict):
        return shaped_answer
    return {} if shaped_answer is None else {"value": shaped_answer}


@pytest.mark.parametrize("case", SHAPED, ids=[case["name"] for case in SHAPED])
def test_keep_case(case):
    assert served(case) == expected(case)


@pytest.mark.parametrize("case", SHAPED, ids=[case["name"] for case in SHAPED])
def test_keep_case_by_serve_leaves_the_answer_intact(case):
    answer = copy.deepcopy(case["answer"])
    assert shaped(answer, case["function"]["output"]) == case["shaped"]
    assert answer == case["answer"]


@pytest.mark.parametrize("case", SHAPED, ids=[case["name"] for case in SHAPED])
def test_keep_case_keeps_the_order_of_the_object_received(case):
    """Les clés gardées sortent dans l'ordre de l'objet reçu, jamais dans celui de la liste de `keep`."""
    assert json.dumps(shaped(case["answer"], case["function"]["output"])) == json.dumps(case["shaped"])


@pytest.mark.parametrize("case", LOADED.cases, ids=[case["name"] for case in LOADED.cases])
def test_the_order_of_the_table_never_changes_the_outcome(case):
    output = case["function"]["output"]
    outcomes = []
    for order in itertools.permutations(output["keep"].items()):
        try:
            outcomes.append(shaped(case["answer"], {**output, "keep": dict(order)}))
        except serve.ServeError as refused:
            outcomes.append(str(refused))
    assert all(outcome == outcomes[0] for outcome in outcomes)


def test_a_nested_path_only_reduces():
    """Ce que l'objet du dessus retire ne revient jamais par un chemin du dessous."""
    for case in SHAPED:
        output = case["function"]["output"]
        for path in output["keep"]:
            if any(path.startswith(f"{other}.") for other in output["keep"]):
                without = {**output, "keep": {other: kept for other, kept in output["keep"].items() if other != path}}
                assert _leaves(case["shaped"]) <= _leaves(shaped(case["answer"], without)), case["name"]


def _leaves(value, at=()) -> set:
    if isinstance(value, dict):
        return {at} | {leaf for key, inner in value.items() for leaf in _leaves(inner, (*at, key))}
    if isinstance(value, list):
        return {leaf for index, inner in enumerate(value) for leaf in _leaves(inner, (*at, index))}
    return {(*at, repr(value))}


@pytest.mark.parametrize("case", REFUSED_ANSWERS, ids=[case["name"] for case in REFUSED_ANSWERS])
def test_refused_answer_fails_the_call(case):
    with pytest.raises(serve.ServeError, match=re.escape(case["refusal"])) as raised:
        served(case)
    assert all(word not in str(raised.value) for word in ("Ada", "Grace", "42")), "the value is never said"


@pytest.mark.parametrize("case", REFUSED_ANSWERS, ids=[case["name"] for case in REFUSED_ANSWERS])
def test_refused_answer_by_serve_leaves_the_answer_intact(case):
    answer = copy.deepcopy(case["answer"])
    with pytest.raises(serve.ServeError, match=re.escape(f"{case['refusal']}: output.keep ")):
        shaped(answer, case["function"]["output"])
    assert answer == case["answer"]


def test_cases_cover_both_outcomes():
    assert SHAPED and REFUSED_ANSWERS
    assert {case["refusal"] for case in REFUSED_ANSWERS} == set(keep_cases.ANSWER_REFUSALS)


@pytest.mark.parametrize("refused", LOADED.refused, ids=[refused["name"] for refused in LOADED.refused])
def test_refused_output_is_refused_by_the_fabrique(refused):
    description = keep_cases.carrying(LOADED, refused["output"])
    expected = f"function {keep_cases.CARRIER}: {output_refusal_at(refused['refusal'], refused['path'])}: {refused['refusal']}"
    with pytest.raises(DescriptionError, match=re.escape(expected)):
        check_rules(description, "connectors/_cases/keep.yaml")


@pytest.mark.parametrize("refused", [r for r in LOADED.refused if r["refusal"] in ("keep_path_malformed", "keep_key_malformed")],
                         ids=lambda r: r["name"])
def test_malformed_is_refused_by_the_schema_too(refused):
    description = keep_cases.carrying(LOADED, refused["output"])
    assert next(iter(Draft202012Validator(schema()).iter_errors(description)), None) is not None


@pytest.mark.parametrize("output", [
    {"keep": {}}, {"keep": {"patient": []}}, {"keep": {"patient": ["id", "id"]}}, {"keep": {"patient": "id"}},
    {"keep": ["patient"]}, {"keep": {"patient": ["id"]}, "keep_optional": []},
    {"keep": {"patient": ["id"]}, "keep_optional": ["patient", "patient"]},
    {"keep": {"patient": ["id"]}, "keep_optional": "patient"},
], ids=["empty_table", "empty_list", "key_twice", "list_not_a_list", "table_not_a_table", "optional_empty",
        "optional_twice", "optional_not_a_list"])
def test_schema_refuses_a_malformed_table(output):
    description = keep_cases.carrying(LOADED, {**output, "sample": {"patient": {"id": "p-0"}}})
    assert next(iter(Draft202012Validator(schema()).iter_errors(description)), None) is not None


def test_cases_cover_every_refusal():
    assert sorted({r["refusal"] for r in LOADED.refused}) == sorted(keep_cases.REFUSALS + keep_cases.SAMPLE_REFUSALS)


def test_every_case_carries_a_sample():
    for case in LOADED.cases:
        assert "sample" in case["function"]["output"], case["name"]


def test_sample_is_admitted_with_keep_alone():
    """Un exemple sert aussi `keep` : sans chemin à points de `strip`, il n'est pas refusé (`strip_sample_unused`)."""
    description = keep_cases.carrying(LOADED, {"strip": ["secret"], "keep": {"patient": ["id"]},
                                               "sample": {"secret": "s-0", "patient": {"id": "p-0"}}})
    check_rules(description, "connectors/_cases/keep.yaml")


def test_keep_optional_without_keep_is_refused():
    description = keep_cases.carrying(LOADED, {"keep_optional": ["patient"]})
    with pytest.raises(DescriptionError, match="keep_optional_unknown"):
        check_rules(description, "connectors/_cases/keep.yaml")


def test_strip_path_under_a_keep_path_is_admitted():
    """Retirer une clé de l'objet gardé n'est pas un chevauchement : `strip` passe d'abord."""
    description = keep_cases.carrying(LOADED, {"strip": ["patient.notes"], "keep": {"patient": ["id", "notes"]},
                                               "sample": {"patient": {"id": "p-0", "notes": "n-0"}}})
    check_rules(description, "connectors/_cases/keep.yaml")


def test_overlap_says_the_key_to_add():
    description = keep_cases.carrying(LOADED, {"keep": {"data": ["id"], "data.patient": ["id"]}})
    with pytest.raises(DescriptionError, match="'data', another path of keep, whose list does not hold 'patient': add it there"):
        check_rules(description, "connectors/_cases/keep.yaml")


def test_refused_output_that_the_fabrique_accepts_is_refused_at_load(tmp_path):
    text = keep_cases.CASES.read_text(encoding="utf-8").replace(
        "keep: { patient..address: [city] }", "keep: { patient: [id] }, sample: { patient: { id: p-0 } }", 1)
    path = tmp_path / "keep.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(DescriptionError, match="refused output empty_segment is accepted by the fabrique"):
        keep_cases.load(path)


def test_refused_output_with_another_refusal_is_refused_at_load(tmp_path):
    text = keep_cases.CASES.read_text(encoding="utf-8").replace(
        "path: patient..address\n    refusal: keep_path_malformed", "path: patient..address\n    refusal: keep_path_overlaps", 1)
    path = tmp_path / "keep.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(DescriptionError, match="refused output empty_segment: the fabrique answers keep_path_malformed"):
        keep_cases.load(path)


def test_a_case_with_both_shaped_and_refusal_is_refused_at_load(tmp_path):
    text = keep_cases.CASES.read_text(encoding="utf-8").replace(
        "    refusal: keep_not_an_object\n", "    refusal: keep_not_an_object\n    shaped: {}\n", 1)
    path = tmp_path / "keep.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(DescriptionError, match="does not match the keep cases form"):
        keep_cases.load(path)
