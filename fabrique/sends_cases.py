"""Les cas communs de ce qu'une fonction dit envoyer : `connectors/_cases/sends.yaml`, joués par le paquet de l'hôte.

Le fichier porte des descriptions synthétiques acceptées, et d'autres, refusées : par la règle 36, avec son code, ou par le
schéma (`form`). La fabrique en tire `ts/src/sends-cases.ts`, exposé sous `./sends-cases` : le module de la première, puis
toutes, entières et dans la forme du fichier, que l'hôte convertit par `toDefinition` et déclare, sauf les cas `fabrique_only`. `tests/test_sends.py` les
joue contre la fabrique. `python -m fabrique --check` échoue quand le module TypeScript commité ne suit plus le fichier.
"""
from __future__ import annotations

import copy
import pathlib
from dataclasses import dataclass

import yaml
from jsonschema import Draft202012Validator

from .descriptions import CONNECTORS, REPO, Description, DescriptionError, check_rules, check_schema
from .refused_cases import host_cases, refusals_of
from .sends import SEND_REFUSALS, connector_send_refusal, function_send_refusal
from .typescript import connector_module, js

CASES = CONNECTORS / "_cases" / "sends.yaml"
OUTPUT_NAME = "sends-cases.ts"
FORM = "form"
REFUSALS = (FORM, *SEND_REFUSALS)

_NAME = {"type": "string", "pattern": "^[a-z][a-z0-9_]*$"}
_CHANGE = {
    "type": "object",
    "additionalProperties": False,
    "required": ["path"],
    "properties": {"path": {"type": "string"}, "value": {}, "remove": {"const": True}},
    "oneOf": [{"required": ["value"]}, {"required": ["remove"]}],
}


def _cases(optional: tuple[str, ...] = (), **properties: dict) -> dict:
    required = [name for name in properties if name not in optional]
    return {"type": "array", "minItems": 1, "items": {"type": "object", "additionalProperties": False,
                                                      "required": required, "properties": properties}}


# La forme du fichier ; chaque `document` se valide ensuite comme une description.
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["accepted", "refused"],
    "properties": {
        "accepted": _cases(name=_NAME, document={"type": "object"}),
        "refused": _cases(("fabrique_only",), name=_NAME, base=_NAME, refusal={"enum": list(REFUSALS)},
                          changes={"type": "array", "minItems": 1, "items": _CHANGE}, fabrique_only={"const": True}),
    },
}

TYPE = '''
/** The refusals of what a function says it sends: `form`, the shape; the others, rule 36 of the fabrique. */
export const sendsRefusals = {refusals} as const

/** A description in the form of a connector.yaml, to convert with `toDefinition`; `refusal`, why a host refuses to declare it. */
export type SendsCase = {{
  readonly name: string
  readonly refusal?: (typeof sendsRefusals)[number]
  readonly description: unknown
}}
'''


@dataclass(frozen=True)
class SendsCases:
    accepted: dict[str, Description]
    refused: list[dict]


def _relative(path: pathlib.Path) -> str:
    try:
        return str(path.relative_to(REPO))
    except ValueError:
        return str(path)


def _key(node: object, part: str) -> int | str:
    return int(part) if isinstance(node, list) else part


def changed(document: dict, changes: list[dict]) -> dict:
    """La description après ses changements : chaque chemin à points, posé (`value`) ou retiré (`remove`)."""
    out = copy.deepcopy(document)
    for change in changes:
        *parents, last = change["path"].split(".")
        node = out
        for part in parents:
            node = node[_key(node, part)]
        if "remove" in change:
            del node[_key(node, last)]
        else:
            node[_key(node, last)] = copy.deepcopy(change["value"])
    return out


def refusal_of(description: dict, where: str) -> str | None:
    """Le refus que la fabrique donne à une description : `form`, un code de la règle 36, ou `None`."""
    try:
        check_schema(description, where)
    except DescriptionError:
        return FORM
    connector, functions = description["connector"], description["functions"]
    found = [*(function_send_refusal(connector, function) for function in functions),
             connector_send_refusal(connector, functions)]
    return next((refusal[0] for refusal in found if refusal is not None), None)


def load(path: pathlib.Path = CASES) -> SendsCases:
    where = _relative(path)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    error = next(Draft202012Validator(SCHEMA).iter_errors(data), None)
    if error is not None:
        at = "/".join(str(p) for p in error.absolute_path) or "(root)"
        raise DescriptionError(f"{where}: does not match the sends cases form at {at}: {error.message}")
    names = [case["name"] for case in (*data["accepted"], *data["refused"])]
    if len(set(names)) != len(names):
        raise DescriptionError(f"{where}: a case name is declared twice")
    accepted = {case["name"]: Description(path=path, data=copy.deepcopy(case["document"])) for case in data["accepted"]}
    for name, description in accepted.items():
        check_schema(description.data, f"{where}: {name}")
        check_rules(description.data, f"{where}: {name}")
    refused = []
    for case in data["refused"]:
        if case["base"] not in accepted:
            raise DescriptionError(f"{where}: refused case {case['name']}: no accepted case named {case['base']}")
        description = changed(accepted[case["base"]].data, case["changes"])
        got = refusal_of(description, where)
        if got != case["refusal"]:
            raise DescriptionError(f"{where}: refused case {case['name']}: the fabrique answers {got}, the file says "
                                   f"{case['refusal']}")
        mark = {"fabrique_only": True} if "fabrique_only" in case else {}
        refused.append({"name": case["name"], "refusal": case["refusal"], **mark, "description": description})
    missing = sorted(set(REFUSALS) - {case["refusal"] for case in refused})
    if missing:
        raise DescriptionError(f"{where}: no refused case for {', '.join(missing)}")
    return SendsCases(accepted=accepted, refused=refused)


def typescript_source(loaded: SendsCases) -> str:
    """`ts/src/sends-cases.ts` : le module de la première description acceptée, puis toutes les descriptions des cas."""
    first = next(iter(loaded.accepted.values()))
    module = connector_module(first, source=_relative(first.path))
    played = host_cases(loaded.refused)
    accepted = [{"name": name, "description": description.data} for name, description in loaded.accepted.items()]
    lines = "\n".join(f"  {js(case)}," for case in (*accepted, *played))
    return (module.source + TYPE.format(refusals=js(refusals_of(played, REFUSALS)))
            + f"\nexport const sendsCases: readonly SendsCase[] = [\n{lines}\n]\n")
