"""Les cas communs du fichier dans un corps JSON : `connectors/_cases/inline_file.yaml`, joués par le paquet de l'hôte.

Le fichier porte un bloc `connector` synthétique, un faux magasin de fichiers (`files` : par identifiant, le nom, le type
MIME, les octets en texte UTF-8, et `page: true` pour un fichier joint à une page), des cas, des entrées rejetées et des
fonctions refusées. Un cas porte sa fonction en forme source (`call.inline_files`, l'argument placé dans une table plate
ou emboîtée, ou en corps entier), les arguments d'un appel (`input`), et soit la requête que l'hôte envoie (chemin, query,
en-têtes posés par les arguments, corps JSON où chaque identifiant est devenu l'objet de son gabarit) avec les fichiers en
transit qu'il consomme après l'envoi (`consumed`), soit le refus de l'appel avant tout envoi : `file_too_large` ou
`not_found`. Une fonction refusée est valide contre le schéma des descriptions et refusée par la règle 29, avec son code,
jamais par une autre règle.

La fabrique assemble les fonctions des cas en une description, contrôlée par le schéma et les règles de toute
description, vérifie chaque cas (ses arguments valident l'entrée, chaque identifiant d'une requête envoyée est au
magasin), chaque entrée rejetée et chaque fonction refusée, puis convertit la description :

- en TypeScript, `ts/src/inline-file-cases.ts` : le module de ce connecteur, les sept refus de la règle 29, les deux
  refus d'un appel, le faux magasin, les fonctions refusées, la liste des cas, celle des entrées rejetées et celle des
  fonctions refusées, que les tests du paquet de l'hôte jouent contre son moteur et `registerConnectors`. Des données de
  test : l'index ne le réexporte pas, le paquet `ts/` l'expose sous `./inline-file-cases` ;
- en Python, rien : le moteur de la lib n'exécute pas `inline_files` (`Unsupported`) ; `tests/test_inline_file_cases.py`
  vérifie la forme des cas, le refus du moteur, et chaque requête attendue contre une référence bâtie à côté du moteur.

`python -m fabrique --check` échoue quand le module TypeScript commité ne suit plus le fichier.
"""
from __future__ import annotations

import copy
import pathlib
from dataclasses import dataclass

import yaml
from jsonschema import Draft202012Validator

from .body_cases import SCHEMA as BODY_SCHEMA
from .body_cases import _entries, _refused_identifier, _refused_source, _rejected_source, _relative
from .cases import case_functions
from .descriptions import (CONNECTORS, INLINE_FILE_REFUSALS, Description, DescriptionError, check_rules, check_schema,
                           inline_file_refusal)
from .typescript import NotGenerated, camel, connector_module, function_definition, js, js_block

CASES = CONNECTORS / "_cases" / "inline_file.yaml"
OUTPUT_NAME = "inline-file-cases.ts"
REFUSALS = INLINE_FILE_REFUSALS
# Les refus d'un appel, avant tout envoi, les mêmes des deux côtés : un total d'octets au-delà de `max_bytes` (le code
# d'un fichier rendu trop gros), un fichier d'un type que le tiers ne prend pas (`types`) et un identifiant qui ne nomme aucun fichier que l'appelant peut envoyer (le refus d'un
# fichier inconnu d'oto-core, celui de `call.files`).
CALL_REFUSALS = ("file_too_large", "file_type_refused", "not_found")

_NAME = {"type": "string", "pattern": "^[a-z][a-z0-9_]*$"}
_REQUEST = copy.deepcopy(BODY_SCHEMA["properties"]["cases"]["items"]["properties"]["request"])
_REQUEST["properties"]["body"] = {"type": ["object", "array"]}
_STORED = {
    "type": "object",
    "additionalProperties": False,
    "required": ["name", "type", "text"],
    "properties": {"name": {"type": "string", "minLength": 1}, "type": {"type": "string", "minLength": 1},
                   "text": {"type": "string", "minLength": 1}, "page": {"const": True}},
}

# La forme d'un fichier de cas ; `connector` et chaque fonction se valident ensuite comme une description.
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["connector", "files", "cases", "rejected", "refused"],
    "properties": {
        "connector": {"type": "object"},
        "files": {"type": "object", "minProperties": 1, "additionalProperties": _STORED},
        "cases": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["name", "function", "input"],
                "properties": {
                    "name": _NAME,
                    "function": {"type": "object"},
                    "input": {"type": "object"},
                    "request": _REQUEST,
                    "consumed": {"type": "array", "items": {"type": "string"}, "uniqueItems": True},
                    "refusal": {"enum": list(CALL_REFUSALS)},
                },
                "oneOf": [{"required": ["request", "consumed"], "not": {"required": ["refusal"]}},
                          {"required": ["refusal"], "not": {"anyOf": [{"required": ["request"]}, {"required": ["consumed"]}]}}],
            },
        },
        "rejected": BODY_SCHEMA["properties"]["rejected"],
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


@dataclass(frozen=True)
class InlineFileCases:
    description: Description
    files: dict[str, dict]
    cases: list[dict]
    rejected: list[dict]
    refused: list[dict]

    @property
    def connector(self) -> str:
        return self.description.name


def alone(loaded: InlineFileCases, function: dict) -> dict:
    """Une description qui ne porte que `function`, sous le connecteur des cas."""
    return {"connector": copy.deepcopy(loaded.description.data["connector"]), "functions": [copy.deepcopy(function)]}


def file_ids(function: dict, given: dict) -> dict[str, list[str]]:
    """Les identifiants de fichier d'un appel, par argument de `inline_files` donné, dans l'ordre : un texte en donne un,
    une liste les siens."""
    ids = {}
    for argument in function["call"]["inline_files"]:
        if argument in given:
            value = given[argument]
            ids[argument] = list(value) if isinstance(value, list) else [value]
    return ids


def _check_case(case: dict, files: dict[str, dict], where: str) -> None:
    """Un cas : sa fonction encode un fichier dans son corps, ses arguments valident l'entrée ; une requête envoyée ne
    nomme que des fichiers du magasin, et ne consomme que des fichiers en transit qu'elle envoie."""
    at = f"{where}: case {case['name']}"
    function = case["function"]
    if not function["call"].get("inline_files"):
        raise DescriptionError(f"{at}: a case function encodes a file in its JSON body (call.inline_files)")
    error = next(iter(Draft202012Validator(function["input"]).iter_errors(case["input"])), None)
    if error is not None:
        raise DescriptionError(f"{at}: input does not match the function input: {error.message}")
    if "request" not in case:
        return
    given = [file_id for ids in file_ids(function, case["input"]).values() for file_id in ids]
    unknown = [file_id for file_id in given if file_id not in files]
    if unknown:
        raise DescriptionError(f"{at}: sends {', '.join(unknown)}, which the file store does not hold (refusal: not_found)")
    transit = [file_id for file_id in dict.fromkeys(given) if not files[file_id].get("page")]
    if case["consumed"] != transit:
        raise DescriptionError(f"{at}: consumed must be the transit files sent, in the order given: {transit}")


def _check_rejected(functions: dict[str, dict], rejected: dict, where: str) -> None:
    at = f"{where}: rejected input {rejected['name']}"
    function = functions.get(rejected["function"])
    if function is None:
        raise DescriptionError(f"{at}: names {rejected['function']!r}, which is not a case function")
    if Draft202012Validator(function["input"]).is_valid(rejected["input"]):
        raise DescriptionError(f"{at} is accepted by the input of {rejected['function']!r}")


def _check_refused(loaded: InlineFileCases, refused: dict, where: str) -> None:
    """Une fonction refusée l'est par la règle 29, avec son code ; jamais par le schéma ni par une autre règle."""
    at = f"{where}: refused function {refused['name']}"
    description = alone(loaded, refused["function"])
    try:
        check_schema(description, where)
    except DescriptionError as error:
        raise DescriptionError(f"{at} must match the description schema: {error}") from None
    expected = inline_file_refusal(refused["function"])
    try:
        check_rules(description, where)
    except DescriptionError as error:
        if expected is None or f"call.inline_files {expected[1]!r}: {expected[0]}: " not in str(error):
            raise DescriptionError(f"{at} is refused by another rule than 29: {error}") from None
    else:
        raise DescriptionError(f"{at} is accepted by the fabrique")
    if expected[0] != refused["refusal"]:
        raise DescriptionError(f"{at}: the fabrique answers {expected[0]}, the file says {refused['refusal']}")


def load(path: pathlib.Path = CASES) -> InlineFileCases:
    """Le fichier lu, sa forme contrôlée, ses fonctions contrôlées comme une description, ses cas, ses entrées rejetées
    et ses fonctions refusées vérifiés."""
    where = _relative(path)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    error = next(iter(sorted(Draft202012Validator(SCHEMA).iter_errors(data), key=lambda e: list(e.absolute_path))), None)
    if error is not None:
        at = "/".join(str(p) for p in error.absolute_path) or "(root)"
        raise DescriptionError(f"{where}: does not match the inline file cases form at {at}: {error.message}")
    names = [entry["name"] for entry in data["cases"] + data["rejected"] + data["refused"]]
    twice = sorted({n for n in names if names.count(n) > 1})
    if twice:
        raise DescriptionError(f"{where}: case name(s) declared twice: {', '.join(twice)}")
    description = {"connector": data["connector"], "functions": case_functions(data["cases"], where)}
    check_schema(description, where)
    check_rules(description, where)
    for case in data["cases"]:
        _check_case(case, data["files"], where)
    functions = {function["name"]: function for function in description["functions"]}
    for rejected in data["rejected"]:
        _check_rejected(functions, rejected, where)
    loaded = InlineFileCases(description=Description(path=path, data=description), files=data["files"],
                             cases=data["cases"], rejected=data["rejected"], refused=data["refused"])
    for refused in data["refused"]:
        _check_refused(loaded, refused, where)
    missing = sorted(set(REFUSALS) - {refused["refusal"] for refused in data["refused"]})
    if missing:
        raise DescriptionError(f"{where}: no refused function for {', '.join(missing)}")
    missing = sorted(set(CALL_REFUSALS) - {case["refusal"] for case in data["cases"] if "refusal" in case})
    if missing:
        raise DescriptionError(f"{where}: no case for the call refusal(s) {', '.join(missing)}")
    return loaded


CASE_TYPE = '''
/** The refusals of a file encoded in a JSON body (rule 29 of the fabrique), the same on both sides, in the order they are judged. */
export const inlineFileRefusals = {refusals} as const

export type InlineFileRefusal = (typeof inlineFileRefusals)[number]

/**
 * The refusals of a call, before anything is sent and nothing consumed, the same on both sides: the total of the decoded
 * bytes of the files of one argument beyond its `maxBytes`, a file whose type is not one of its `types`, or an id that names no file the
 * caller can send. Judged from the last to the first of that sentence: the id, the type, the total.
 */
export const inlineFileCallRefusals = {call_refusals} as const

export type InlineFileCallRefusal = (typeof inlineFileCallRefusals)[number]

/**
 * A file of the fake store, by id: its name and MIME type at the host, its bytes as UTF-8 text, and `page: true` for a
 * file on a page the caller reads, never consumed; otherwise a transit file of the caller. An id absent is unknown.
 */
export type InlineFileStored = {{
  readonly name: string
  readonly type: string
  readonly text: string
  readonly page?: true
}}

/**
 * A common case of a file encoded in a JSON body (connectors/_cases/inline_file.yaml): the arguments of a call of a
 * function of `connector`, and either the request the host sends (its path, its query pairs, the headers the arguments
 * set, names in lower case, and its JSON body, each file in standard base64) with the transit files consumed once the
 * third party accepts it, in the order given, or the refusal of the call.
 */
export type InlineFileCase = {{
  readonly name: string
  readonly function: (typeof connector.functions)[number]
  readonly input: {{ readonly [argument: string]: unknown }}
  readonly request?: {{
    readonly path: string
    readonly query: readonly (readonly [string, string])[]
    readonly headers: {{ readonly [header: string]: string }}
    readonly body: unknown
  }}
  readonly consumed?: readonly string[]
  readonly refusal?: InlineFileCallRefusal
}}

/** Arguments the input schema of a function of `connector` refuses: nothing is sent. */
export type InlineFileRejectedInput = {{
  readonly name: string
  readonly function: (typeof connector.functions)[number]
  readonly input: {{ readonly [argument: string]: unknown }}
}}

/** A function of the case connector that rule 29 refuses, and the refusal. Never in `connector.functions`. */
export type InlineFileRefusedFunction = {{
  readonly name: string
  readonly function: ConnectorFunction
  readonly refusal: InlineFileRefusal
}}
'''


def _case_source(case: dict) -> str:
    entries = [("name", js(case["name"])), ("function", camel(case["function"]["name"])),
               ("input", js_block(case["input"], 2))]
    if "request" in case:
        request = case["request"]
        query = "[" + ", ".join(f"[{js(name)}, {js(value)}]" for name, value in request["query"]) + "]"
        rows = [("path", js(request["path"])), ("query", query), ("headers", js(request["headers"])),
                ("body", js_block(request["body"], 3))]
        entries.append(("request", "{\n" + "\n".join(f"      {key}: {value}," for key, value in rows) + "\n    }"))
        entries.append(("consumed", js(case["consumed"])))
    else:
        entries.append(("refusal", js(case["refusal"])))
    return _entries(entries)


def typescript_source(loaded: InlineFileCases) -> str:
    """`ts/src/inline-file-cases.ts` : le module du connecteur des cas, les refus, le magasin, les types, les fonctions
    refusées, puis les cas, les entrées rejetées et les fonctions refusées en listes."""
    source = _relative(loaded.description.path)
    module = connector_module(loaded.description, source=source)
    if module.skipped:
        raise DescriptionError(f"{source}: function(s) not generated: {', '.join(s.function for s in module.skipped)}")
    head = module.source.replace('import { defineConnector, defineFunction } from "./types"',
                                 'import { defineConnector, defineFunction, type ConnectorFunction } from "./types"', 1)
    if head == module.source:
        raise DescriptionError(f"{source}: the generated module no longer imports from ./types as expected")
    refused_definitions = []
    for refused in loaded.refused:
        try:
            definition = function_definition(loaded.connector, refused["function"])
        except NotGenerated as error:
            raise DescriptionError(f"{source}: refused function {refused['name']}: not generated: {error}") from None
        refused_definitions.append(f"export const {_refused_identifier(refused)} = {definition}\n")
    store = ",\n".join(f"  {js(file_id)}: {js(stored)}" for file_id, stored in loaded.files.items())
    cases = ",\n".join(_case_source(case) for case in loaded.cases)
    rejected = ",\n".join(_rejected_source(entry) for entry in loaded.rejected)
    refused = ",\n".join(_refused_source(entry) for entry in loaded.refused)
    return (head + CASE_TYPE.format(refusals=js(list(REFUSALS)), call_refusals=js(list(CALL_REFUSALS)))
            + "\n/** The fake file store of the cases, by id, in the order of the file. */\n"
            + "export const inlineFileStore: { readonly [id: string]: InlineFileStored } = {\n" + store + ",\n}\n"
            + "\n// The functions rule 29 refuses, each alone under the case connector, never in connector.functions.\n"
            + "\n".join(refused_definitions)
            + "\n/** The common cases of a file encoded in a JSON body, in the order of the file. */\n"
            + "export const inlineFileCases: readonly InlineFileCase[] = [\n" + cases + ",\n]\n"
            + "\n/** The inputs the schema refuses before anything is sent, in the order of the file. */\n"
            + "export const inlineFileRejectedInputs: readonly InlineFileRejectedInput[] = [\n" + rejected + ",\n]\n"
            + "\n/** The functions rule 29 refuses, in the order of the file. */\n"
            + "export const inlineFileRefusedFunctions: readonly InlineFileRefusedFunction[] = [\n" + refused + ",\n]\n")
