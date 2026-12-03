"""Les cas communs du message construit : `connectors/_cases/message.yaml`, joués par le paquet de l'hôte.

Le fichier porte un bloc `connector` synthétique, un faux magasin de fichiers (`files` : par identifiant, le nom, le type
MIME, les octets en texte UTF-8, et `page: true` pour un fichier joint à une page), des cas, des entrées rejetées et des
fonctions refusées. Un cas porte sa fonction en forme source (`call.message`), les arguments d'un appel (`input`), les
frontières que l'hôte tirerait (`boundaries`, la plus extérieure d'abord), et soit le message composé (`message`, ses
lignes, chacune finie par CRLF à l'envoi), la requête que l'hôte envoie (chemin, query, en-têtes posés par les
arguments, corps JSON où le message est posé en base64url à `at`) et les fichiers en transit qu'il consomme après
l'envoi (`consumed`), soit le refus de l'appel avant tout envoi : `message_header_control`, `message_address`,
`not_found` ou `file_too_large`. Une fonction refusée est valide contre le schéma des descriptions et refusée par la règle 31, avec
son code, jamais par une autre règle.

La fabrique assemble les fonctions des cas en une description, contrôlée par le schéma et les règles de toute
description, vérifie chaque cas (ses arguments valident l'entrée ; une requête envoyée ne nomme que des fichiers du
magasin, porte à `at` le base64url exact de `message`, sous autant de frontières que le message a de multiparts, qui ne
paraissent pas dans son contenu), chaque entrée rejetée et chaque fonction refusée, puis convertit la description :

- en TypeScript, `ts/src/message-cases.ts` : le module de ce connecteur, les six refus de la règle 31, les quatre refus
  d'un appel, le faux magasin, les fonctions refusées, la liste des cas, celle des entrées rejetées et celle des
  fonctions refusées, que les tests du paquet de l'hôte jouent contre son moteur, ses frontières injectées. Des données
  de test : l'index ne le réexporte pas, le paquet `ts/` l'expose sous `./message-cases` ;
- en Python, rien : le moteur de la lib n'exécute pas `message` (`Unsupported`) ; `tests/test_message_cases.py` vérifie
  chaque message attendu contre une référence bâtie à côté du moteur, et le relit avec le paquet `email` de Python.

`python -m fabrique --check` échoue quand le module TypeScript commité ne suit plus le fichier.
"""
from __future__ import annotations

import base64
import copy
import pathlib
import re
from dataclasses import dataclass

import yaml
from jsonschema import Draft202012Validator

from .body_cases import SCHEMA as BODY_SCHEMA
from .body_cases import _entries, _refused_identifier, _refused_source, _rejected_source, _relative
from .cases import case_functions
from .descriptions import CONNECTORS, Description, DescriptionError, check_rules, check_schema
from .message import MESSAGE_REFUSALS, message_refusal
from .typescript import NotGenerated, camel, connector_module, function_definition, js, js_block

CASES = CONNECTORS / "_cases" / "message.yaml"
OUTPUT_NAME = "message-cases.ts"
REFUSALS = MESSAGE_REFUSALS
# Les refus d'un appel, avant tout envoi, les mêmes des deux côtés, dans l'ordre où ils se jugent : une valeur d'en-tête
# qui porte un caractère de contrôle, une addr-spec qui porte un blanc, `,`, `;`, `<`, `>` ou `"` (une entrée, un seul
# destinataire), un identifiant de pièce jointe qui ne nomme aucun fichier que l'appelant peut envoyer, un total
# d'octets des pièces jointes au-delà de `max_bytes`.
CALL_REFUSALS = ("message_header_control", "message_address", "not_found", "file_too_large")
# Une frontière injectée : les caractères que l'hôte tire, 70 au plus (RFC 2046, § 5.1.1).
BOUNDARY = re.compile(r"^[A-Za-z0-9_-]{1,70}$")

_NAME = {"type": "string", "pattern": "^[a-z][a-z0-9_]*$"}
_REQUEST = copy.deepcopy(BODY_SCHEMA["properties"]["cases"]["items"]["properties"]["request"])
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
                    "boundaries": {"type": "array", "minItems": 1, "items": {"type": "string", "pattern": BOUNDARY.pattern}},
                    "message": {"type": "array", "minItems": 1, "items": {"type": "string", "pattern": "^[^\r\n]*$"}},
                    "request": _REQUEST,
                    "consumed": {"type": "array", "items": {"type": "string"}, "uniqueItems": True},
                    "refusal": {"enum": list(CALL_REFUSALS)},
                },
                "oneOf": [{"required": ["message", "request", "consumed"], "not": {"required": ["refusal"]}},
                          {"required": ["refusal"],
                           "not": {"anyOf": [{"required": ["message"]}, {"required": ["request"]}, {"required": ["consumed"]},
                                             {"required": ["boundaries"]}]}}],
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
class MessageCases:
    description: Description
    files: dict[str, dict]
    cases: list[dict]
    rejected: list[dict]
    refused: list[dict]

    @property
    def connector(self) -> str:
        return self.description.name


def alone(loaded: MessageCases, function: dict) -> dict:
    """Une description qui ne porte que `function`, sous le connecteur des cas."""
    return {"connector": copy.deepcopy(loaded.description.data["connector"]), "functions": [copy.deepcopy(function)]}


def given(function: dict, arguments: dict, field: str) -> object:
    """La valeur d'un champ du message pour un appel, `None` quand son argument est absent ou que c'est une liste vide."""
    argument = function["call"]["message"].get(field)
    value = arguments.get(argument) if argument is not None else None
    return None if value == [] else value


def boundary_count(function: dict, arguments: dict) -> int:
    """Les frontières qu'un appel demande : une pour le `multipart/mixed` des pièces jointes, une pour le
    `multipart/alternative` du texte et du HTML donnés ensemble."""
    mixed = given(function, arguments, "attachments") is not None
    alternative = given(function, arguments, "text") is not None and given(function, arguments, "html") is not None
    return int(mixed) + int(alternative)


def raw(lines: list[str]) -> str:
    """Le message en base64url sans remplissage (RFC 4648, § 5), chaque ligne finie par CRLF, la dernière aussi."""
    text = "".join(line + "\r\n" for line in lines)
    return base64.urlsafe_b64encode(text.encode("utf-8")).decode("ascii").rstrip("=")


def at_path(body: object, at: str) -> object:
    """La valeur au chemin pointé `at` du corps, `None` quand il n'y est pas."""
    for key in at.split("."):
        if not isinstance(body, dict) or key not in body:
            return None
        body = body[key]
    return body


def boundary_problem(lines: list[str], boundaries: list[str]) -> str | None:
    """Ce qui empêche ces frontières de séparer ce message : deux égales, l'une dans l'autre, ou l'une qui paraît dans
    une ligne qui n'est ni un délimiteur ni la déclaration d'un multipart ; `None` sinon."""
    for i, one in enumerate(boundaries):
        for other in boundaries[i + 1:]:
            if one in other or other in one:
                return f"boundaries {one!r} and {other!r}: one holds the other"
    delimiters = {f"--{b}" for b in boundaries} | {f"--{b}--" for b in boundaries}
    for line in lines:
        if line in delimiters or line.startswith("Content-Type: multipart/"):
            continue
        for b in boundaries:
            if b in line:
                return f"boundary {b!r} occurs in the content: {line[:60]!r}"
    return None


def _check_case(case: dict, files: dict[str, dict], where: str) -> None:
    """Un cas : sa fonction construit un message, ses arguments valident l'entrée ; un message envoyé ne joint que des
    fichiers du magasin, ne consomme que les fichiers en transit qu'il joint, et se trouve à `at`, en base64url, sous
    ses frontières."""
    at = f"{where}: case {case['name']}"
    function = case["function"]
    if "message" not in function["call"]:
        raise DescriptionError(f"{at}: a case function builds a message (call.message)")
    error = next(iter(Draft202012Validator(function["input"]).iter_errors(case["input"])), None)
    if error is not None:
        raise DescriptionError(f"{at}: input does not match the function input: {error.message}")
    if "refusal" in case:
        return
    ids = given(function, case["input"], "attachments") or []
    unknown = [file_id for file_id in ids if file_id not in files]
    if unknown:
        raise DescriptionError(f"{at}: attaches {', '.join(unknown)}, which the file store does not hold (refusal: not_found)")
    transit = [file_id for file_id in dict.fromkeys(ids) if not files[file_id].get("page")]
    if case["consumed"] != transit:
        raise DescriptionError(f"{at}: consumed must be the transit files attached, in the order given: {transit}")
    boundaries = case.get("boundaries", [])
    if len(boundaries) != boundary_count(function, case["input"]):
        raise DescriptionError(f"{at}: the message has {boundary_count(function, case['input'])} multipart(s), "
                               f"so as many boundaries, not {len(boundaries)}")
    problem = boundary_problem(case["message"], boundaries)
    if problem is not None:
        raise DescriptionError(f"{at}: {problem}")
    if at_path(case["request"]["body"], function["call"]["message"]["at"]) != raw(case["message"]):
        raise DescriptionError(f"{at}: the body must hold, at {function['call']['message']['at']!r}, the message in "
                               "base64url without padding, each line ended by CRLF")


def _check_rejected(functions: dict[str, dict], rejected: dict, where: str) -> None:
    at = f"{where}: rejected input {rejected['name']}"
    function = functions.get(rejected["function"])
    if function is None:
        raise DescriptionError(f"{at}: names {rejected['function']!r}, which is not a case function")
    if Draft202012Validator(function["input"]).is_valid(rejected["input"]):
        raise DescriptionError(f"{at} is accepted by the input of {rejected['function']!r}")


def _check_refused(loaded: MessageCases, refused: dict, where: str) -> None:
    """Une fonction refusée l'est par la règle 31, avec son code ; jamais par le schéma ni par une autre règle."""
    at = f"{where}: refused function {refused['name']}"
    description = alone(loaded, refused["function"])
    try:
        check_schema(description, where)
    except DescriptionError as error:
        raise DescriptionError(f"{at} must match the description schema: {error}") from None
    expected = message_refusal(refused["function"])
    try:
        check_rules(description, where)
    except DescriptionError as error:
        if expected is None or f"call.message: {expected[0]}: " not in str(error):
            raise DescriptionError(f"{at} is refused by another rule than 31: {error}") from None
    else:
        raise DescriptionError(f"{at} is accepted by the fabrique")
    if expected[0] != refused["refusal"]:
        raise DescriptionError(f"{at}: the fabrique answers {expected[0]}, the file says {refused['refusal']}")


def load(path: pathlib.Path = CASES) -> MessageCases:
    """Le fichier lu, sa forme contrôlée, ses fonctions contrôlées comme une description, ses cas, ses entrées rejetées
    et ses fonctions refusées vérifiés."""
    where = _relative(path)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    error = next(iter(sorted(Draft202012Validator(SCHEMA).iter_errors(data), key=lambda e: list(e.absolute_path))), None)
    if error is not None:
        at = "/".join(str(p) for p in error.absolute_path) or "(root)"
        raise DescriptionError(f"{where}: does not match the message cases form at {at}: {error.message}")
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
    loaded = MessageCases(description=Description(path=path, data=description), files=data["files"],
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
/** The refusals of a built message (rule 31 of the fabrique), the same on both sides, in the order they are judged. */
export const messageRefusals = {refusals} as const

export type MessageRefusal = (typeof messageRefusals)[number]

/**
 * The refusals of a call, before anything is sent and nothing consumed, the same on both sides, in the order they are
 * judged: a header value holding a control character (CR, LF or another), an addr-spec holding a blank, `,`, `;`, `<`,
 * `>` or `"` (one entry, one recipient), an attachment id that names no file the caller can send, the total of the
 * decoded bytes of the attachments beyond `maxBytes`.
 */
export const messageCallRefusals = {call_refusals} as const

export type MessageCallRefusal = (typeof messageCallRefusals)[number]

/**
 * A file of the fake store, by id: its name and MIME type at the host, its bytes as UTF-8 text, and `page: true` for a
 * file on a page the caller reads, never consumed; otherwise a transit file of the caller. An id absent is unknown.
 */
export type MessageStored = {{
  readonly name: string
  readonly type: string
  readonly text: string
  readonly page?: true
}}

/**
 * A common case of a built message (connectors/_cases/message.yaml): the arguments of a call of a function of
 * `connector`, and either the message the host composes (`message`, its lines, each one ended by CRLF, the last one
 * too, under `boundaries`, injected into the host's engine in place of its own random ones, the outermost first), the
 * request it sends (its path, its query pairs, the headers the arguments set, names in lower case, and its JSON body,
 * the message in base64url without padding at `message.at`) and the transit files consumed once the third party
 * accepts it, in the order given; or the refusal of the call.
 */
export type MessageCase = {{
  readonly name: string
  readonly function: (typeof connector.functions)[number]
  readonly input: {{ readonly [argument: string]: unknown }}
  readonly boundaries?: readonly string[]
  readonly message?: readonly string[]
  readonly request?: {{
    readonly path: string
    readonly query: readonly (readonly [string, string])[]
    readonly headers: {{ readonly [header: string]: string }}
    readonly body: unknown
  }}
  readonly consumed?: readonly string[]
  readonly refusal?: MessageCallRefusal
}}

/** Arguments the input schema of a function of `connector` refuses: nothing is sent. */
export type MessageRejectedInput = {{
  readonly name: string
  readonly function: (typeof connector.functions)[number]
  readonly input: {{ readonly [argument: string]: unknown }}
}}

/** A function of the case connector that rule 31 refuses, and the refusal. Never in `connector.functions`. */
export type MessageRefusedFunction = {{
  readonly name: string
  readonly function: ConnectorFunction
  readonly refusal: MessageRefusal
}}
'''


def _case_source(case: dict) -> str:
    entries = [("name", js(case["name"])), ("function", camel(case["function"]["name"])),
               ("input", js_block(case["input"], 2))]
    if "refusal" in case:
        entries.append(("refusal", js(case["refusal"])))
        return _entries(entries)
    if "boundaries" in case:
        entries.append(("boundaries", js(case["boundaries"])))
    entries.append(("message", js_block(case["message"], 2)))
    request = case["request"]
    query = "[" + ", ".join(f"[{js(name)}, {js(value)}]" for name, value in request["query"]) + "]"
    rows = [("path", js(request["path"])), ("query", query), ("headers", js(request["headers"])),
            ("body", js_block(request["body"], 3))]
    entries.append(("request", "{\n" + "\n".join(f"      {key}: {value}," for key, value in rows) + "\n    }"))
    entries.append(("consumed", js(case["consumed"])))
    return _entries(entries)


def typescript_source(loaded: MessageCases) -> str:
    """`ts/src/message-cases.ts` : le module du connecteur des cas, les refus, le magasin, les types, les fonctions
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
            + "export const messageStore: { readonly [id: string]: MessageStored } = {\n" + store + ",\n}\n"
            + "\n// The functions rule 31 refuses, each alone under the case connector, never in connector.functions.\n"
            + "\n".join(refused_definitions)
            + "\n/** The common cases of a built message, in the order of the file. */\n"
            + "export const messageCases: readonly MessageCase[] = [\n" + cases + ",\n]\n"
            + "\n/** The inputs the schema refuses before anything is sent, in the order of the file. */\n"
            + "export const messageRejectedInputs: readonly MessageRejectedInput[] = [\n" + rejected + ",\n]\n"
            + "\n/** The functions rule 31 refuses, in the order of the file. */\n"
            + "export const messageRefusedFunctions: readonly MessageRefusedFunction[] = [\n" + refused + ",\n]\n")
