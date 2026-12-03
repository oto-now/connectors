"""Les cas communs du corps multipart/related : `connectors/_cases/multipart_related.yaml`, joués par le paquet de l'hôte.

Le fichier porte un bloc `connector` synthétique, un faux magasin de fichiers (`files` : par identifiant, le nom, le type
MIME, les octets en texte UTF-8, et `page: true` pour un fichier joint à une page), des cas, des entrées rejetées et des
fonctions refusées. Un cas porte sa fonction en forme source (`call.files` et `call.multipart: related`), les arguments
d'un appel (`input`), et soit la frontière qu'il injecte (`boundary`) et la requête que l'hôte envoie (chemin, query,
en-têtes posés par les arguments, type du corps, corps exact en lignes) avec les fichiers en transit qu'il consomme après
l'envoi (`consumed`), soit le refus de l'appel avant tout envoi, `not_found`. Une fonction refusée est valide contre le
schéma des descriptions et refusée par la règle 30, avec son code, jamais par une autre règle.

La fabrique assemble les fonctions des cas en une description, contrôlée par le schéma et les règles de toute
description, vérifie chaque cas (ses arguments valident l'entrée ; une requête envoyée nomme un fichier du magasin, a le
type `multipart/related` sous la frontière du cas, avec `type="application/json"`, et un corps de neuf lignes : la partie JSON, écrite sans espace, puis
le fichier à son type et ses octets, la frontière absente du contenu), chaque entrée rejetée et chaque fonction refusée,
puis convertit la description :

- en TypeScript, `ts/src/multipart-related-cases.ts` : le module de ce connecteur, les trois refus de la règle 30, le
  refus d'un appel, le faux magasin, les fonctions refusées, la liste des cas (le corps en un texte exact, lignes jointes
  par CRLF), celle des entrées rejetées et celle des fonctions refusées, que les tests du paquet de l'hôte jouent contre
  son moteur et `registerConnectors`. Des données de test : l'index ne le réexporte pas, le paquet `ts/` l'expose sous
  `./multipart-related-cases` ;
- en Python, rien : le moteur de la lib n'exécute pas `multipart` (`Unsupported`) ; `tests/test_multipart_related_cases.py`
  vérifie chaque requête attendue contre une référence bâtie à côté du moteur.

`python -m fabrique --check` échoue quand le module TypeScript commité ne suit plus le fichier.
"""
from __future__ import annotations

import copy
import json
import pathlib
from dataclasses import dataclass

import yaml
from jsonschema import Draft202012Validator

from .body_cases import SCHEMA as BODY_SCHEMA
from .body_cases import _entries, _refused_identifier, _refused_source, _rejected_source, _relative
from .cases import case_functions
from .descriptions import (CONNECTORS, MULTIPART_REFUSALS, Description, DescriptionError, check_rules, check_schema,
                           multipart_refusal)
from .typescript import NotGenerated, camel, connector_module, function_definition, js, js_block

CASES = CONNECTORS / "_cases" / "multipart_related.yaml"
OUTPUT_NAME = "multipart-related-cases.ts"
REFUSALS = MULTIPART_REFUSALS
# Le refus d'un appel, avant tout envoi, le même des deux côtés : un identifiant qui ne nomme aucun fichier que
# l'appelant peut envoyer (le refus d'un fichier inconnu d'oto-core, celui de `call.files`).
CALL_REFUSALS = ("not_found",)
# Le type de la première partie, les métadonnées en JSON.
JSON_PART_TYPE = "application/json; charset=UTF-8"
# Les lignes d'un corps : chacune finit par CRLF, la dernière aussi.
CRLF = "\r\n"


def content_type(boundary: str) -> str:
    """Le type du corps : la frontière, puis le type de la première partie, que la RFC 2387 (§ 3.1) exige."""
    return f'multipart/related; boundary={boundary}; type="application/json"'

_NAME = {"type": "string", "pattern": "^[a-z][a-z0-9_]*$"}
# Une frontière sans caractère à citer dans l'en-tête (RFC 2045) : lettres, chiffres, `-` et `_`, 70 au plus.
_BOUNDARY = {"type": "string", "pattern": "^[A-Za-z0-9_-]{1,70}$"}
_REQUEST = copy.deepcopy(BODY_SCHEMA["properties"]["cases"]["items"]["properties"]["request"])
_REQUEST["required"] = [*_REQUEST["required"], "content_type"]
_REQUEST["properties"]["content_type"] = {"type": "string"}
_REQUEST["properties"]["body"] = {"type": "array", "items": {"type": "string"}}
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
                    "boundary": _BOUNDARY,
                    "request": _REQUEST,
                    "consumed": {"type": "array", "items": {"type": "string"}, "uniqueItems": True},
                    "refusal": {"enum": list(CALL_REFUSALS)},
                },
                "oneOf": [{"required": ["boundary", "request", "consumed"], "not": {"required": ["refusal"]}},
                          {"required": ["refusal"],
                           "not": {"anyOf": [{"required": ["boundary"]}, {"required": ["request"]}, {"required": ["consumed"]}]}}],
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
class MultipartRelatedCases:
    description: Description
    files: dict[str, dict]
    cases: list[dict]
    rejected: list[dict]
    refused: list[dict]

    @property
    def connector(self) -> str:
        return self.description.name


def alone(loaded: MultipartRelatedCases, function: dict) -> dict:
    """Une description qui ne porte que `function`, sous le connecteur des cas."""
    return {"connector": copy.deepcopy(loaded.description.data["connector"]), "functions": [copy.deepcopy(function)]}


def file_argument(function: dict) -> str:
    """L'argument qui porte le fichier, l'unique entrée de `call.files` (règle 30)."""
    (argument,) = function["call"]["files"].values()
    return argument


def compact_json(value: object) -> str:
    """Un JSON écrit comme l'écrit `JSON.stringify` : sans espace, les caractères UTF-8 tels quels."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def related_lines(boundary: str, metadata: object, stored: dict) -> list[str]:
    """Les neuf lignes d'un corps multipart/related : les métadonnées en JSON, puis le fichier à son type."""
    return [f"--{boundary}", f"Content-Type: {JSON_PART_TYPE}", "", compact_json(metadata),
            f"--{boundary}", f"Content-Type: {stored['type']}", "", stored["text"], f"--{boundary}--"]


def body_text(lines: list[str]) -> str:
    """Le corps exact : chaque ligne finie par CRLF, la dernière aussi."""
    return "".join(line + CRLF for line in lines)


def _check_case(case: dict, files: dict[str, dict], where: str) -> None:
    """Un cas : sa fonction envoie un corps multipart/related, ses arguments valident l'entrée ; une requête envoyée nomme
    un fichier du magasin, a son type sous la frontière du cas, neuf lignes bien formées sans la frontière dans le
    contenu, et ne consomme que le fichier en transit qu'elle envoie."""
    at = f"{where}: case {case['name']}"
    function = case["function"]
    if function["call"].get("multipart") != "related":
        raise DescriptionError(f"{at}: a case function sends a multipart/related body (call.multipart: related)")
    error = next(iter(Draft202012Validator(function["input"]).iter_errors(case["input"])), None)
    if error is not None:
        raise DescriptionError(f"{at}: input does not match the function input: {error.message}")
    if "request" not in case:
        return
    file_id = case["input"][file_argument(function)]
    if file_id not in files:
        raise DescriptionError(f"{at}: sends {file_id}, which the file store does not hold (refusal: not_found)")
    stored = files[file_id]
    boundary, request = case["boundary"], case["request"]
    if request["content_type"] != content_type(boundary):
        raise DescriptionError(f"{at}: content_type must be {content_type(boundary)}")
    lines = request["body"]
    try:
        metadata = json.loads(lines[3]) if len(lines) == 9 else None
    except json.JSONDecodeError:
        metadata = None
    if not isinstance(metadata, dict) or lines != related_lines(boundary, metadata, stored):
        raise DescriptionError(f"{at}: body must be the nine lines of a multipart/related body: the JSON metadata "
                               f"without space, then the file {file_id} with its type and bytes, under {boundary}")
    if boundary in lines[3] or boundary in stored["text"]:
        raise DescriptionError(f"{at}: the boundary {boundary} occurs in the content")
    expected = [] if stored.get("page") else [file_id]
    if case["consumed"] != expected:
        raise DescriptionError(f"{at}: consumed must be the transit file sent: {expected}")


def _check_rejected(functions: dict[str, dict], rejected: dict, where: str) -> None:
    at = f"{where}: rejected input {rejected['name']}"
    function = functions.get(rejected["function"])
    if function is None:
        raise DescriptionError(f"{at}: names {rejected['function']!r}, which is not a case function")
    if Draft202012Validator(function["input"]).is_valid(rejected["input"]):
        raise DescriptionError(f"{at} is accepted by the input of {rejected['function']!r}")


def _check_refused(loaded: MultipartRelatedCases, refused: dict, where: str) -> None:
    """Une fonction refusée l'est par la règle 30, avec son code ; jamais par le schéma ni par une autre règle."""
    at = f"{where}: refused function {refused['name']}"
    description = alone(loaded, refused["function"])
    try:
        check_schema(description, where)
    except DescriptionError as error:
        raise DescriptionError(f"{at} must match the description schema: {error}") from None
    expected = multipart_refusal(refused["function"])
    try:
        check_rules(description, where)
    except DescriptionError as error:
        if expected is None or f"call.multipart: {expected[0]}: " not in str(error):
            raise DescriptionError(f"{at} is refused by another rule than 30: {error}") from None
    else:
        raise DescriptionError(f"{at} is accepted by the fabrique")
    if expected[0] != refused["refusal"]:
        raise DescriptionError(f"{at}: the fabrique answers {expected[0]}, the file says {refused['refusal']}")


def load(path: pathlib.Path = CASES) -> MultipartRelatedCases:
    """Le fichier lu, sa forme contrôlée, ses fonctions contrôlées comme une description, ses cas, ses entrées rejetées
    et ses fonctions refusées vérifiés."""
    where = _relative(path)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    error = next(iter(sorted(Draft202012Validator(SCHEMA).iter_errors(data), key=lambda e: list(e.absolute_path))), None)
    if error is not None:
        at = "/".join(str(p) for p in error.absolute_path) or "(root)"
        raise DescriptionError(f"{where}: does not match the multipart related cases form at {at}: {error.message}")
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
    loaded = MultipartRelatedCases(description=Description(path=path, data=description), files=data["files"],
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
/** The refusals of a multipart/related body (rule 30 of the fabrique), the same on both sides, in the order they are judged. */
export const multipartRelatedRefusals = {refusals} as const

export type MultipartRelatedRefusal = (typeof multipartRelatedRefusals)[number]

/** The refusal of a call, before anything is sent and nothing consumed: an id that names no file the caller can send. */
export const multipartRelatedCallRefusals = {call_refusals} as const

export type MultipartRelatedCallRefusal = (typeof multipartRelatedCallRefusals)[number]

/**
 * A file of the fake store, by id: its name and MIME type at the host, its bytes as UTF-8 text, and `page: true` for a
 * file on a page the caller reads, never consumed; otherwise a transit file of the caller. An id absent is unknown.
 */
export type MultipartRelatedStored = {{
  readonly name: string
  readonly type: string
  readonly text: string
  readonly page?: true
}}

/**
 * A common case of a multipart/related body (connectors/_cases/multipart_related.yaml): the arguments of a call of a
 * function of `connector`, and either the boundary the host's engine takes in place of its own random one, the request
 * it sends (its path, its query pairs, the headers the arguments set, names in lower case, its content type,
 * `multipart/related; boundary=<boundary>; type="application/json"`, and its exact body: the JSON metadata, then the file with its type, each line ended by CRLF) and the transit files consumed
 * once the third party accepts it, or the refusal of the call.
 */
export type MultipartRelatedCase = {{
  readonly name: string
  readonly function: (typeof connector.functions)[number]
  readonly input: {{ readonly [argument: string]: unknown }}
  readonly boundary?: string
  readonly request?: {{
    readonly path: string
    readonly query: readonly (readonly [string, string])[]
    readonly headers: {{ readonly [header: string]: string }}
    readonly contentType: string
    readonly body: string
  }}
  readonly consumed?: readonly string[]
  readonly refusal?: MultipartRelatedCallRefusal
}}

/** Arguments the input schema of a function of `connector` refuses: nothing is sent. */
export type MultipartRelatedRejectedInput = {{
  readonly name: string
  readonly function: (typeof connector.functions)[number]
  readonly input: {{ readonly [argument: string]: unknown }}
}}

/** A function of the case connector that rule 30 refuses, and the refusal. Never in `connector.functions`. */
export type MultipartRelatedRefusedFunction = {{
  readonly name: string
  readonly function: ConnectorFunction
  readonly refusal: MultipartRelatedRefusal
}}
'''


def _case_source(case: dict) -> str:
    entries = [("name", js(case["name"])), ("function", camel(case["function"]["name"])),
               ("input", js_block(case["input"], 2))]
    if "request" in case:
        request = case["request"]
        query = "[" + ", ".join(f"[{js(name)}, {js(value)}]" for name, value in request["query"]) + "]"
        rows = [("path", js(request["path"])), ("query", query), ("headers", js(request["headers"])),
                ("contentType", js(request["content_type"])), ("body", js(body_text(request["body"])))]
        entries.append(("boundary", js(case["boundary"])))
        entries.append(("request", "{\n" + "\n".join(f"      {key}: {value}," for key, value in rows) + "\n    }"))
        entries.append(("consumed", js(case["consumed"])))
    else:
        entries.append(("refusal", js(case["refusal"])))
    return _entries(entries)


def typescript_source(loaded: MultipartRelatedCases) -> str:
    """`ts/src/multipart-related-cases.ts` : le module du connecteur des cas, les refus, le magasin, les types, les
    fonctions refusées, puis les cas, les entrées rejetées et les fonctions refusées en listes."""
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
            + "export const multipartRelatedStore: { readonly [id: string]: MultipartRelatedStored } = {\n" + store + ",\n}\n"
            + "\n// The functions rule 30 refuses, each alone under the case connector, never in connector.functions.\n"
            + "\n".join(refused_definitions)
            + "\n/** The common cases of a multipart/related body, in the order of the file. */\n"
            + "export const multipartRelatedCases: readonly MultipartRelatedCase[] = [\n" + cases + ",\n]\n"
            + "\n/** The inputs the schema refuses before anything is sent, in the order of the file. */\n"
            + "export const multipartRelatedRejectedInputs: readonly MultipartRelatedRejectedInput[] = [\n" + rejected + ",\n]\n"
            + "\n/** The functions rule 30 refuses, in the order of the file. */\n"
            + "export const multipartRelatedRefusedFunctions: readonly MultipartRelatedRefusedFunction[] = [\n" + refused
            + ",\n]\n")
