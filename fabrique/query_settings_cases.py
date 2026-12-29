"""Les cas communs d'un réglage du compte en query : `connectors/_cases/query_settings.yaml`, joués par le paquet de
l'hôte.

Le fichier porte un bloc `connector` synthétique et ses réglages, des cas (les réglages d'un compte, les réponses du tiers
et les requêtes envoyées, une par page), des appels jamais envoyés (un réglage absent ou invalide) et des fonctions
refusées par la règle 39, avec leur code, jamais par une autre règle. Une fonction refusée se juge parmi celles des cas :
seule, elle laisserait des réglages que rien ne cite (règle 6).

La fabrique contrôle le tout, puis convertit la description :

- en TypeScript, `ts/src/query-settings-cases.ts`, que les tests du paquet de l'hôte jouent contre son moteur et
  `registerConnectors`. Des données de test : l'index ne le réexporte pas, le paquet `ts/` l'expose sous
  `./query-settings-cases` ;
- en Python, rien : `tests/test_query_settings_cases.py` joue les cas contre le moteur de la lib.

`python -m fabrique --check` échoue quand le module TypeScript commité ne suit plus le fichier.
"""
from __future__ import annotations

import copy
import pathlib
from dataclasses import dataclass

import yaml
from jsonschema import Draft202012Validator

from .body_cases import _entries, _refused_identifier, _relative
from .cases import case_functions
from .descriptions import CONNECTORS, Description, DescriptionError, check_rules, check_schema
from .query_settings import QUERY_SETTING_REFUSALS as REFUSALS
from .query_settings import query_settings_refusal
from .typescript import NotGenerated, camel, connector_module, function_definition, js, js_block, served_input

CASES = CONNECTORS / "_cases" / "query_settings.yaml"
OUTPUT_NAME = "query-settings-cases.ts"

_NAME = {"type": "string", "pattern": "^[a-z][a-z0-9_]*$"}
_SETTINGS = {"type": "object", "additionalProperties": {"type": "string"}}
_PAIR = {"type": "array", "prefixItems": [{"type": "string"}, {"type": "string"}], "minItems": 2, "maxItems": 2}


def _form(required: dict, optional: dict | None = None) -> dict:
    return {"type": "object", "additionalProperties": False, "required": list(required),
            "properties": {**required, **(optional or {})}}


def _some(items: dict) -> dict:
    return {"type": "array", "minItems": 1, "items": items}


# La forme d'un fichier de cas ; `connector` et chaque fonction se valident ensuite comme une description.
SCHEMA = _form({
    "connector": {"type": "object"},
    "cases": _some(_form({
        "name": _NAME, "function": {"type": "object"}, "input": {"type": "object"}, "settings": _SETTINGS,
        "answers": _some({"type": "object"}),
        "requests": _some(_form({"path": {"type": "string"}, "query": {"type": "array", "items": _PAIR}})),
    })),
    "unsent": _some(_form({
        "name": _NAME, "function": _NAME, "input": {"type": "object"}, "settings": _SETTINGS, "setting": _NAME})),
    "refused": _some(_form({
        "name": _NAME, "function": {"type": "object"}, "refusal": {"enum": list(REFUSALS)},
    }, {"settings": _some({"type": "object"})})),
})


@dataclass(frozen=True)
class QuerySettingsCases:
    description: Description
    cases: list[dict]
    unsent: list[dict]
    refused: list[dict]

    @property
    def connector(self) -> str:
        return self.description.name


def with_refused(loaded: QuerySettingsCases, refused: dict) -> dict:
    """La description des cas, plus la fonction refusée et les réglages qu'elle ajoute au connecteur."""
    data = copy.deepcopy(loaded.description.data)
    data["connector"]["settings"] += copy.deepcopy(refused.get("settings", []))
    data["functions"].append(copy.deepcopy(refused["function"]))
    return data


def _check_input(function: dict, given: dict, at: str) -> None:
    error = next(iter(Draft202012Validator(served_input(function)).iter_errors(given)), None)
    if error is not None:
        raise DescriptionError(f"{at}: input does not match the function input: {error.message}")


def _check_refused(loaded: QuerySettingsCases, refused: dict, where: str) -> None:
    """Une fonction refusée l'est par la règle 39, avec son code ; jamais par le schéma ni par une autre règle."""
    at = f"{where}: refused function {refused['name']}"
    description = with_refused(loaded, refused)
    try:
        check_schema(description, where)
    except DescriptionError as error:
        raise DescriptionError(f"{at} must match the description schema: {error}") from None
    expected = query_settings_refusal(description["connector"], refused["function"])
    try:
        check_rules(description, where)
    except DescriptionError as error:
        if expected is None or f": {expected[0]}: " not in str(error):
            raise DescriptionError(f"{at} is refused by another rule than 34: {error}") from None
    else:
        raise DescriptionError(f"{at} is accepted by the fabrique")
    if expected[0] != refused["refusal"]:
        raise DescriptionError(f"{at}: the fabrique answers {expected[0]}, the file says {refused['refusal']}")


def load(path: pathlib.Path = CASES) -> QuerySettingsCases:
    """Le fichier lu, sa forme contrôlée, ses fonctions contrôlées comme une description, ses cas, ses appels jamais
    envoyés et ses fonctions refusées vérifiés."""
    where = _relative(path)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    error = next(iter(sorted(Draft202012Validator(SCHEMA).iter_errors(data), key=lambda e: list(e.absolute_path))), None)
    if error is not None:
        at = "/".join(str(p) for p in error.absolute_path) or "(root)"
        raise DescriptionError(f"{where}: does not match the query settings cases form at {at}: {error.message}")
    names = [entry["name"] for entry in data["cases"] + data["unsent"] + data["refused"]]
    twice = sorted({n for n in names if names.count(n) > 1})
    if twice:
        raise DescriptionError(f"{where}: case name(s) declared twice: {', '.join(twice)}")
    description = {"connector": data["connector"], "functions": case_functions(data["cases"], where)}
    check_schema(description, where)
    check_rules(description, where)
    functions = {function["name"]: function for function in description["functions"]}
    for case in data["cases"]:
        at = f"{where}: case {case['name']}"
        _check_input(case["function"], case["input"], at)
        if len(case["answers"]) != len(case["requests"]):
            raise DescriptionError(f"{at}: gives one answer to each request")
    declared = {setting["name"] for setting in data["connector"]["settings"]}
    for unsent in data["unsent"]:
        at = f"{where}: unsent call {unsent['name']}"
        if unsent["function"] not in functions:
            raise DescriptionError(f"{at}: names {unsent['function']!r}, which is not a case function")
        if unsent["setting"] not in declared:
            raise DescriptionError(f"{at}: names {unsent['setting']!r}, which is not a setting")
        _check_input(functions[unsent["function"]], unsent["input"], at)
    loaded = QuerySettingsCases(description=Description(path=path, data=description), cases=data["cases"],
                                unsent=data["unsent"], refused=data["refused"])
    for refused in data["refused"]:
        _check_refused(loaded, refused, where)
    missing = sorted(set(REFUSALS) - {refused["refusal"] for refused in data["refused"]})
    if missing:
        raise DescriptionError(f"{where}: no refused function for {', '.join(missing)}")
    return loaded


CASE_TYPE = '''
/** The refusals of a setting in the query (rule 39 of the fabrique), the same on both sides, in the order they are judged. */
export const querySettingRefusals = {refusals} as const

export type QuerySettingRefusal = (typeof querySettingRefusals)[number]

/**
 * A common case of a setting in the query (connectors/_cases/query_settings.yaml): the arguments of a call, the settings
 * kept with the account, the answers of the vendor in order, and the requests the host sends, one per answer: the path
 * under the base address and the query pairs in order, without the authentication (the last pair, `token`).
 */
export type QuerySettingCase = {{
  readonly name: string
  readonly function: (typeof connector.functions)[number]
  readonly input: {{ readonly [argument: string]: unknown }}
  readonly settings: {{ readonly [setting: string]: string }}
  readonly answers: readonly unknown[]
  readonly requests: readonly {{ readonly path: string; readonly query: readonly (readonly [string, string])[] }}[]
}}

/** A call whose settings the host refuses, naming `setting`, before anything is sent. */
export type QuerySettingUnsentCall = {{
  readonly name: string
  readonly function: (typeof connector.functions)[number]
  readonly input: {{ readonly [argument: string]: unknown }}
  readonly settings: {{ readonly [setting: string]: string }}
  readonly setting: string
}}

/**
 * A function rule 39 refuses among the functions of `connector`, and the refusal; `settings` are added to the
 * connector's for it. Never in `connector.functions`.
 */
export type QuerySettingRefusedFunction = {{
  readonly name: string
  readonly function: ConnectorFunction
  readonly settings: readonly Setting[]
  readonly refusal: QuerySettingRefusal
}}
'''


def _case_source(case: dict) -> str:
    requests = "".join(
        f"      {{ path: {js(r['path'])}, query: [{', '.join(f'[{js(n)}, {js(v)}]' for n, v in r['query'])}] }},\n"
        for r in case["requests"])
    return _entries([
        ("name", js(case["name"])),
        ("function", camel(case["function"]["name"])),
        ("input", js_block(case["input"], 2)),
        ("settings", js(case["settings"])),
        ("answers", js(case["answers"])),
        ("requests", f"[\n{requests}    ]"),
    ])


def _unsent_source(unsent: dict) -> str:
    return _entries([("name", js(unsent["name"])), ("function", camel(unsent["function"])),
                     ("input", js_block(unsent["input"], 2)), ("settings", js(unsent["settings"])),
                     ("setting", js(unsent["setting"]))])


def _refused_source(refused: dict) -> str:
    return _entries([("name", js(refused["name"])), ("function", _refused_identifier(refused)),
                     ("settings", js(refused.get("settings", []))), ("refusal", js(refused["refusal"]))])


def typescript_source(loaded: QuerySettingsCases) -> str:
    """`ts/src/query-settings-cases.ts` : le module du connecteur des cas, les refus, les types, les fonctions refusées,
    puis les cas, les appels jamais envoyés et les fonctions refusées en listes."""
    source = _relative(loaded.description.path)
    module = connector_module(loaded.description, source=source)
    if module.skipped:
        raise DescriptionError(f"{source}: function(s) not generated: {', '.join(s.function for s in module.skipped)}")
    head = module.source.replace(
        'import { defineConnector, defineFunction } from "./types"',
        'import { defineConnector, defineFunction, type ConnectorFunction, type Setting } from "./types"', 1)
    if head == module.source:
        raise DescriptionError(f"{source}: the generated module no longer imports from ./types as expected")
    definitions = []
    for refused in loaded.refused:
        try:
            definition = function_definition(loaded.connector, refused["function"])
        except NotGenerated as error:
            raise DescriptionError(f"{source}: refused function {refused['name']}: not generated: {error}") from None
        definitions.append(f"export const {_refused_identifier(refused)} = {definition}\n")
    cases = ",\n".join(_case_source(case) for case in loaded.cases)
    unsent = ",\n".join(_unsent_source(entry) for entry in loaded.unsent)
    refused = ",\n".join(_refused_source(entry) for entry in loaded.refused)
    return (head + CASE_TYPE.format(refusals=js(list(REFUSALS)))
            + "\n// The functions rule 39 refuses, never in connector.functions.\n" + "\n".join(definitions)
            + "\n/** The common cases of a setting in the query, in the order of the file. */\n"
            + "export const querySettingCases: readonly QuerySettingCase[] = [\n" + cases + ",\n]\n"
            + "\n/** The calls refused before anything is sent, in the order of the file. */\n"
            + "export const querySettingUnsentCalls: readonly QuerySettingUnsentCall[] = [\n" + unsent + ",\n]\n"
            + "\n/** The functions rule 39 refuses, in the order of the file. */\n"
            + "export const querySettingRefusedFunctions: readonly QuerySettingRefusedFunction[] = [\n" + refused + ",\n]\n")
