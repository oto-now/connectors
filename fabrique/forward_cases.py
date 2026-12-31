"""Les cas communs du transfert d'un message : `connectors/_cases/forward.yaml`, joués par le paquet de l'hôte.

Le fichier porte un connecteur et des fonctions synthétiques, contrôlés comme une description, puis :

- des appels (`cases`) de la fonction qui transfère : le message d'origine que rend le faux tiers (`original`, sa réponse),
  les octets de ses pièces (`files`, par identifiant, en texte UTF-8), et soit les chemins lus (`reads`) et le message
  composé (`message`, ses lignes, sous les frontières `boundaries`), soit le refus de l'appel, rien n'étant écrit ;
- des fonctions refusées (`refused`) : chacune remplace celle de même nom, valide contre le schéma et refusée par la règle
  42, avec son code.

La fabrique en tire `ts/src/forward-cases.ts`, exposé sous `./forward-cases` : des données de test, que l'index ne réexporte
pas. Le client Python n'a rien à jouer, la fonction n'y étant pas servie : `tests/test_forward.py` relit chaque message
attendu avec le paquet `email`. `python -m fabrique --check` échoue quand le module commité ne suit plus le fichier.
"""
from __future__ import annotations

import copy
import pathlib
from dataclasses import dataclass

import yaml
from jsonschema import Draft202012Validator

from .body_cases import _entries, _refused_identifier, _refused_source, _relative
from .descriptions import CONNECTORS, Description, DescriptionError, check_rules, check_schema
from .forward import FORWARD_REFUSALS, forward_refusal
from .message_cases import BOUNDARY, boundary_problem
from .typescript import camel, connector_module, function_definition, js, js_block

CASES = CONNECTORS / "_cases" / "forward.yaml"
OUTPUT_NAME = "forward-cases.ts"
REFUSALS = FORWARD_REFUSALS
#: Les refus d'un appel, avant toute écriture : l'original ne se lit pas entier ; une des deux lectures est refusée
#: (dit à côté du refus de cette lecture) ; textes et pièces dépassent `max_bytes`.
CALL_REFUSALS = ("forward_unreadable", "forward_read_failed", "forward_too_large")

_NAME = {"type": "string", "pattern": "^[a-z][a-z0-9_]*$"}
_LINES = {"type": "array", "minItems": 1, "items": {"type": "string", "pattern": "^[^\r\n]*$"}}

# La forme du fichier ; `connector` et `functions` se valident ensuite comme une description.
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["connector", "functions", "cases", "refused"],
    "properties": {
        "connector": {"type": "object"},
        "functions": {"type": "array", "minItems": 1, "items": {"type": "object"}},
        "cases": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["name", "function", "input", "original", "files"],
                "properties": {
                    "name": _NAME, "function": _NAME, "input": {"type": "object"}, "original": {"type": "object"},
                    "files": {"type": "object", "additionalProperties": {"type": "string"}},
                    "reads": {"type": "array", "minItems": 1, "items": {"type": "string"}},
                    "boundaries": {"type": "array", "items": {"type": "string", "pattern": BOUNDARY.pattern}},
                    "message": _LINES,
                    "refusal": {"enum": list(CALL_REFUSALS)},
                },
                "oneOf": [{"required": ["reads", "boundaries", "message"], "not": {"required": ["refusal"]}},
                          {"required": ["refusal"], "not": {"anyOf": [{"required": [key]} for key in ("reads", "boundaries", "message")]}}],
            },
        },
        "refused": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["name", "function", "refusal"],
                "properties": {"name": _NAME, "function": {"type": "object"}, "refusal": {"enum": list(REFUSALS)}},
            },
        },
    },
}

TYPES = '''
/** The refusals of a forward at declaration (rule 42 of the fabrique), the same on both sides, in the order they are judged. */
export const forwardRefusals = {refusals} as const

/** The refusals of a call, nothing being written: the message is not read whole; one of the reads failed; texts and files are beyond `maxBytes`. */
export const forwardCallRefusals = {call_refusals} as const

/**
 * A common case of a forward (connectors/_cases/forward.yaml): the arguments of a call, the answer of the vendor for the
 * message forwarded (`original`), the bytes of its files as UTF-8 text by id (`files`, one absent answers 404), and either
 * the paths read, in order, with the message composed (`message`, its lines, each one ended by CRLF, under `boundaries`,
 * injected in place of the random ones, in the order they are drawn), or the refusal of the call.
 */
export type ForwardCase = {{
  readonly name: string
  readonly function: (typeof connector.functions)[number]
  readonly input: {{ readonly [argument: string]: unknown }}
  readonly original: unknown
  readonly files: {{ readonly [id: string]: string }}
  readonly reads?: readonly string[]
  readonly boundaries?: readonly string[]
  readonly message?: readonly string[]
  readonly refusal?: (typeof forwardCallRefusals)[number]
}}

/** A function that rule 42 refuses in place of the one of the same name, and the refusal. Never in `connector.functions`. */
export type ForwardRefusedFunction = {{
  readonly name: string
  readonly function: ConnectorFunction
  readonly refusal: (typeof forwardRefusals)[number]
}}
'''


@dataclass(frozen=True)
class ForwardCases:
    description: Description
    cases: list[dict]
    refused: list[dict]


def with_refused(description: dict, refused: dict) -> dict:
    """La description des cas, la fonction refusée à la place de celle de même nom."""
    changed = copy.deepcopy(description)
    name = refused["function"]["name"]
    changed["functions"] = [copy.deepcopy(refused["function"]) if f["name"] == name else f for f in changed["functions"]]
    return changed


def _check_case(case: dict, functions: dict[str, dict], where: str) -> None:
    at = f"{where}: case {case['name']}"
    function = functions.get(case["function"])
    if function is None or "forward" not in function["call"].get("message", {}):
        raise DescriptionError(f"{at}: names {case['function']!r}, which is not a function that forwards")
    error = next(Draft202012Validator(function["input"]).iter_errors(case["input"]), None)
    if error is not None:
        raise DescriptionError(f"{at}: input does not match the function input: {error.message}")
    problem = boundary_problem(case.get("message", []), case.get("boundaries", []))
    if problem is not None:
        raise DescriptionError(f"{at}: {problem}")


def _check_refused(description: dict, refused: dict, where: str) -> None:
    at = f"{where}: refused function {refused['name']}"
    changed = with_refused(description, refused)
    try:
        check_schema(changed, where)
    except DescriptionError as error:
        raise DescriptionError(f"{at} must match the description schema: {error}") from None
    expected = forward_refusal(refused["function"], changed["functions"])
    if expected is None or expected[0] != refused["refusal"]:
        raise DescriptionError(f"{at}: the fabrique answers {expected and expected[0]}, the file says {refused['refusal']}")
    try:
        check_rules(changed, where)
    except DescriptionError as error:
        if f": {expected[0]}: " not in str(error):
            raise DescriptionError(f"{at} is refused by another rule than 42: {error}") from None


def load(path: pathlib.Path = CASES) -> ForwardCases:
    where = _relative(path)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    error = next(Draft202012Validator(SCHEMA).iter_errors(data), None)
    if error is not None:
        at = "/".join(str(p) for p in error.absolute_path) or "(root)"
        raise DescriptionError(f"{where}: does not match the forward cases form at {at}: {error.message}")
    names = [entry["name"] for entry in data["cases"] + data["refused"]]
    if len(set(names)) != len(names):
        raise DescriptionError(f"{where}: a case name is declared twice")
    description = {"connector": data["connector"], "functions": data["functions"]}
    check_schema(description, where)
    check_rules(description, where)
    functions = {function["name"]: function for function in data["functions"]}
    for case in data["cases"]:
        _check_case(case, functions, where)
    for refused in data["refused"]:
        _check_refused(description, refused, where)
    given = {entry["refusal"] for entry in data["cases"] + data["refused"] if "refusal" in entry}
    missing = [code for code in (*REFUSALS, *CALL_REFUSALS) if code not in given]
    if missing:
        raise DescriptionError(f"{where}: no case for {', '.join(missing)}")
    return ForwardCases(description=Description(path=path, data=description), cases=data["cases"], refused=data["refused"])


def _case_source(case: dict) -> str:
    entries = [("name", js(case["name"])), ("function", camel(case["function"]))]
    entries += [(key, js_block(case[key], 2)) for key in ("input", "original", "files", "reads", "boundaries", "message") if key in case]
    if "refusal" in case:
        entries.append(("refusal", js(case["refusal"])))
    return _entries(entries)


def typescript_source(loaded: ForwardCases) -> str:
    """`ts/src/forward-cases.ts` : le module du connecteur des cas, les refus, les types, puis les appels et les fonctions
    refusées."""
    source = _relative(loaded.description.path)
    module = connector_module(loaded.description, source=source)
    imported = 'import { defineConnector, defineFunction } from "./types"'
    if module.skipped or imported not in module.source:
        raise DescriptionError(f"{source}: the generated module is not the one expected")
    head = module.source.replace(imported, 'import { defineConnector, defineFunction, type ConnectorFunction } from "./types"', 1)
    definitions = "\n".join(
        f"export const {_refused_identifier(one)} = {function_definition(loaded.description.name, one['function'])}\n"
        for one in loaded.refused)
    cases = ",\n".join(_case_source(case) for case in loaded.cases)
    refused = ",\n".join(_refused_source(one) for one in loaded.refused)
    return (head + TYPES.format(refusals=js(list(REFUSALS)), call_refusals=js(list(CALL_REFUSALS)))
            + "\n// The functions rule 42 refuses, each in place of the one of the same name, never in connector.functions.\n"
            + definitions
            + f"\nexport const forwardCases: readonly ForwardCase[] = [\n{cases},\n]\n"
            + f"\nexport const forwardRefusedFunctions: readonly ForwardRefusedFunction[] = [\n{refused},\n]\n")
