"""Les cas communs de `output.keep` : `connectors/_cases/keep.yaml`, joués par le paquet de l'hôte.

Proposé le 2026-12-04 (issue #350), à valider par le mainteneur. Le fichier porte un bloc `connector` synthétique, des
cas et des sorties refusées. Un cas porte sa fonction en forme source (`call`, `output` avec `keep` et son exemple de
réponse `output.sample`, règle 32, que la sortie TypeScript ne porte pas), la réponse JSON simulée de l'API et soit la
sortie taillée qu'en reçoit l'agent (`shaped`), soit le refus de l'appel (`refusal` : `keep_not_an_object`, `keep_path_missing`). Une sortie
refusée porte un bloc `output`, le chemin que le refus nomme (`null` pour un refus de l'exemple lui-même) et un refus de
la règle 32 (sa forme, ou l'exemple) ou l'adresse étrangère d'un exemple (`strip_sample_foreign_address`, jugée comme
pour `strip`). La fabrique assemble les fonctions des cas en une description, contrôlée par le schéma et les règles de
toute description, vérifie que chaque sortie refusée l'est bien, avec ce code et ce chemin, puis convertit la
description comme une description :

- en TypeScript, `ts/src/keep-cases.ts` : le module de ce connecteur (`connector_module`), les quatre refus de la forme
  de `keep`, les deux refus d'une réponse, la liste des cas et celle des sorties refusées par la forme (celles de l'exemple,
  que l'hôte ne voit jamais, ne sortent pas), que les tests du paquet de l'hôte jouent contre son moteur. Des données de
  test : l'index ne le réexporte pas, le paquet `ts/` l'expose sous `./keep-cases` ;
- en Python, rien : `tests/test_keep_cases.py` joue les cas contre le moteur de la lib (`oto.connectors.engine`), un
  faux tiers rendant la réponse de chaque cas.

`python -m fabrique --check` échoue quand le module TypeScript commité ne suit plus le fichier.
"""
from __future__ import annotations

import copy
import pathlib
from dataclasses import dataclass

import yaml
from jsonschema import Draft202012Validator

from oto.connectors.serve import KEEP_NOT_AN_OBJECT, KEEP_PATH_MISSING

from .cases import case_functions
from .descriptions import (CONNECTORS, KEEP_REFUSALS, KEEP_SAMPLE_REFUSALS, REPO, Description, DescriptionError,
                           check_rules, check_schema, output_refusal)
from .typescript import OUTPUT_KEYS, camel, connector_module, js, js_block

CASES = CONNECTORS / "_cases" / "keep.yaml"
OUTPUT_NAME = "keep-cases.ts"
REFUSALS = KEEP_REFUSALS
# Les refus de l'exemple que portent les cas : ceux de la règle 32, et l'adresse étrangère, jugée comme pour `strip`.
SAMPLE_REFUSALS = KEEP_SAMPLE_REFUSALS + ("strip_sample_foreign_address",)
# Les refus d'une réponse, les mêmes des deux côtés : la valeur à un chemin de `keep` n'est pas un objet ; l'objet n'y
# est pas, et `keep_optional` ne le dit pas facultatif.
ANSWER_REFUSALS = (KEEP_NOT_AN_OBJECT, KEEP_PATH_MISSING)
# La fonction qui porte une sortie refusée, le temps de la contrôler : celle du premier cas.
CARRIER = "get_invoice"

# La forme d'un fichier de cas ; `connector` et chaque fonction se valident ensuite comme une description.
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["connector", "cases", "refused"],
    "properties": {
        "connector": {"type": "object"},
        "cases": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["name", "function", "answer"],
                "oneOf": [{"required": ["shaped"]}, {"required": ["refusal"]}],
                "properties": {
                    "name": {"type": "string", "pattern": "^[a-z][a-z0-9_]*$"},
                    "function": {"type": "object"},
                    "answer": {},
                    "shaped": {},
                    "refusal": {"enum": list(ANSWER_REFUSALS)},
                },
            },
        },
        "refused": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["name", "output", "path", "refusal"],
                "properties": {
                    "name": {"type": "string", "pattern": "^[a-z][a-z0-9_]*$"},
                    "output": {"type": "object", "required": ["keep"],
                               "properties": {"keep": {"type": "object",
                                                       "additionalProperties": {"type": "array",
                                                                                "items": {"type": "string"}}}}},
                    "path": {"type": ["string", "null"]},
                    "refusal": {"enum": list(REFUSALS + SAMPLE_REFUSALS)},
                },
            },
        },
    },
}


@dataclass(frozen=True)
class KeepCases:
    description: Description
    cases: list[dict]
    refused: list[dict]

    @property
    def connector(self) -> str:
        return self.description.name


def _relative(path: pathlib.Path) -> str:
    try:
        return str(path.relative_to(REPO))
    except ValueError:
        return str(path)


def carrying(keep_cases: KeepCases, output: dict) -> dict:
    """La description des cas réduite à la fonction porteuse, dont la sortie devient `output`."""
    carrier = copy.deepcopy(next(f for f in keep_cases.description.data["functions"] if f["name"] == CARRIER))
    carrier["output"] = copy.deepcopy(output)
    return {"connector": copy.deepcopy(keep_cases.description.data["connector"]), "functions": [carrier]}


def _check_case(case: dict, where: str) -> None:
    if not (case["function"].get("output") or {}).get("keep"):
        raise DescriptionError(f"{where}: case {case['name']}: a case function keeps (output.keep)")


def _check_refused(loaded: KeepCases, refused: dict, where: str) -> None:
    """Une sortie refusée l'est par la règle 32 (ou l'adresse étrangère de l'exemple), avec son code et son chemin ;
    jamais par une autre règle."""
    at = f"{where}: refused output {refused['name']}"
    expected = output_refusal(refused["output"])
    try:
        check_rules(carrying(loaded, refused["output"]), where)
    except DescriptionError as error:
        if expected is None:
            raise DescriptionError(f"{at} is refused by another rule than 32: {error}") from None
    else:
        raise DescriptionError(f"{at} is accepted by the fabrique")
    code, path, _ = expected
    if (code, path) != (refused["refusal"], refused["path"]):
        raise DescriptionError(
            f"{at}: the fabrique answers {code} on {path!r}, the file says {refused['refusal']} on {refused['path']!r}")


def load(path: pathlib.Path = CASES) -> KeepCases:
    """Le fichier lu, sa forme contrôlée, ses fonctions contrôlées comme une description, ses refus vérifiés."""
    where = _relative(path)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    error = next(iter(sorted(Draft202012Validator(SCHEMA).iter_errors(data), key=lambda e: list(e.absolute_path))), None)
    if error is not None:
        at = "/".join(str(p) for p in error.absolute_path) or "(root)"
        raise DescriptionError(f"{where}: does not match the keep cases form at {at}: {error.message}")
    names = [entry["name"] for entry in data["cases"] + data["refused"]]
    twice = sorted({n for n in names if names.count(n) > 1})
    if twice:
        raise DescriptionError(f"{where}: case name(s) declared twice: {', '.join(twice)}")
    description = {"connector": data["connector"], "functions": case_functions(data["cases"], where)}
    if CARRIER not in {f["name"] for f in description["functions"]}:
        raise DescriptionError(f"{where}: no case carries {CARRIER!r}, the function a refused output is checked on")
    check_schema(description, where)
    check_rules(description, where)
    for case in data["cases"]:
        _check_case(case, where)
    loaded = KeepCases(description=Description(path=path, data=description), cases=data["cases"],
                       refused=data["refused"])
    for refused in data["refused"]:
        _check_refused(loaded, refused, where)
    return loaded


CASE_TYPE = '''
/** The refusals of output.keep (rule 32 of the fabrique), the same on both sides. */
export const keepRefusals = {refusals} as const

export type KeepRefusal = (typeof keepRefusals)[number]

/** The refusals of an answer, the same on both sides: a value at a path of output.keep that is not an object; an object
 * of output.keep that is not there, when keepOptional does not name its path. */
export const keepAnswerRefusals = {answer_refusals} as const

export type KeepAnswerRefusal = (typeof keepAnswerRefusals)[number]

/**
 * A common case of output.keep (connectors/_cases/keep.yaml): the JSON answer of a call of a function of `connector`,
 * and either what the agent receives (`shaped`: `strip`, then `keep`, then `projection`, applied to the answer, or, with
 * `items`, to each element of the list at that path, `shaped` being then that list), or the refusal of the call
 * (`refusal`).
 */
export type KeepCase = {{
  readonly name: string
  readonly function: (typeof connector.functions)[number]
  readonly answer: unknown
}} & ({{ readonly shaped: unknown }} | {{ readonly refusal: KeepAnswerRefusal }})

/** An `output` refused on any function (rule 32), the path the refusal names, and the refusal. */
export type KeepRefusedOutput = {{
  readonly name: string
  readonly output: Output
  readonly path: string
  readonly refusal: KeepRefusal
}}
'''


def _case_source(case: dict) -> str:
    entries = [
        ("name", js(case["name"])),
        ("function", camel(case["function"]["name"])),
        ("answer", js_block(case["answer"], 2)),
    ]
    entries.append(("shaped", js_block(case["shaped"], 2)) if "shaped" in case else ("refusal", js(case["refusal"])))
    return "  {\n" + "\n".join(f"    {key}: {value}," for key, value in entries) + "\n  }"


def _refused_source(refused: dict) -> str:
    output = "{ " + ", ".join(f"{ts}: {js(refused['output'][key])}" for key, ts in OUTPUT_KEYS
                              if key in refused["output"]) + " }"
    entries = [("name", js(refused["name"])), ("output", output), ("path", js(refused["path"])),
               ("refusal", js(refused["refusal"]))]
    return "  {\n" + "\n".join(f"    {key}: {value}," for key, value in entries) + "\n  }"


def typescript_source(keep_cases: KeepCases) -> str:
    """`ts/src/keep-cases.ts` : le module du connecteur des cas, puis les refus, les types, les cas et les refusés."""
    source = _relative(keep_cases.description.path)
    module = connector_module(keep_cases.description, source=source)
    if module.skipped:
        raise DescriptionError(f"{source}: function(s) not generated: {', '.join(s.function for s in module.skipped)}")
    head = module.source.replace('import { defineConnector, defineFunction } from "./types"',
                                 'import { defineConnector, defineFunction, type Output } from "./types"', 1)
    if head == module.source:
        raise DescriptionError(f"{source}: the generated module no longer imports from ./types as expected")
    cases = ",\n".join(_case_source(case) for case in keep_cases.cases)
    refused = ",\n".join(_refused_source(entry) for entry in keep_cases.refused if entry["refusal"] in REFUSALS)
    return (head + CASE_TYPE.format(refusals=js(list(REFUSALS)), answer_refusals=js(list(ANSWER_REFUSALS)))
            + "\n/** The common cases of output.keep, in the order of the file. */\n"
            + "export const keepCases: readonly KeepCase[] = [\n" + cases + ",\n]\n"
            + "\n/** The outputs the fabrique refuses (rule 32), in the order of the file. */\n"
            + "export const keepRefusedOutputs: readonly KeepRefusedOutput[] = [\n" + refused + ",\n]\n")
