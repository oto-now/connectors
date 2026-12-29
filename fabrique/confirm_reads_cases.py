"""Les cas communs des lectures faites avant l'accord : `connectors/_cases/confirm_reads.yaml`, joués par le paquet de l'hôte.

Le fichier porte un connecteur et des fonctions synthétiques, contrôlés comme une description, et des confirmations
refusées : par la règle 34, avec son code, ou par le schéma (`form`). La fabrique en tire `ts/src/confirm-reads-cases.ts`,
exposé sous `./confirm-reads-cases` : le module de ce connecteur, que la déclaration de l'hôte accepte, et les confirmations
refusées, qu'elle refuse. `tests/test_confirm_reads.py` les joue contre la fabrique. `python -m fabrique --check` échoue
quand le module TypeScript commité ne suit plus le fichier.
"""
from __future__ import annotations

import copy
import pathlib
from dataclasses import dataclass

import yaml
from jsonschema import Draft202012Validator

from .confirm_reads import CONFIRM_READS_REFUSALS, confirm_fields, confirm_reads_refusal
from .descriptions import CONNECTORS, REPO, Description, DescriptionError, check_rules, check_schema
from .refused_cases import host_cases, refusals_of
from .typescript import connector_module, js

CASES = CONNECTORS / "_cases" / "confirm_reads.yaml"
OUTPUT_NAME = "confirm-reads-cases.ts"
FORM = "form"
REFUSALS = (FORM, *CONFIRM_READS_REFUSALS)

_NAME = {"type": "string", "pattern": "^[a-z][a-z0-9_]*$"}

# La forme du fichier ; `connector` et `functions` se valident ensuite comme une description.
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["connector", "functions", "refused"],
    "properties": {
        "connector": {"type": "object"},
        "functions": {"type": "array", "minItems": 1, "items": {"type": "object"}},
        "refused": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["name", "of", "confirm", "refusal"],
                "properties": {"name": _NAME, "of": _NAME, "class": {"enum": ["read", "write"]},
                               "confirm": {"type": "object"}, "refusal": {"enum": list(REFUSALS)},
                               "fabrique_only": {"const": True}},
            },
        },
    },
}

TYPE = '''
/** The refusals of the reads made before approval: `form`, the shape; the others, rule 34 of the fabrique. */
export const confirmReadsRefusals = {refusals} as const

/** A `confirm` that a host refuses at declaration, on the function `of` (under `class`, when given). */
export type ConfirmReadsRefused = {{
  readonly name: string
  readonly of: string
  readonly class?: "read" | "write"
  readonly confirm: unknown
  readonly refusal: (typeof confirmReadsRefusals)[number]
}}
'''


@dataclass(frozen=True)
class ConfirmReadsCases:
    description: Description
    refused: list[dict]


def _relative(path: pathlib.Path) -> str:
    try:
        return str(path.relative_to(REPO))
    except ValueError:
        return str(path)


def with_refused(description: dict, refused: dict) -> dict:
    """La description des cas, la fonction `of` portant la confirmation refusée."""
    changed = copy.deepcopy(description)
    function = next(f for f in changed["functions"] if f["name"] == refused["of"])
    function["confirm"] = copy.deepcopy(refused["confirm"])
    function["class"] = refused.get("class", function["class"])
    return changed


def refusal_of(description: dict, refused: dict, where: str) -> str | None:
    """Le refus que la fabrique donne à un cas : `form`, un code de la règle 34, ou `None` s'il est accepté."""
    changed = with_refused(description, refused)
    try:
        check_schema(changed, where)
    except DescriptionError:
        return FORM
    function = next(f for f in changed["functions"] if f["name"] == refused["of"])
    refusal = confirm_reads_refusal(function, changed["functions"])
    return None if refusal is None else refusal[0]


def load(path: pathlib.Path = CASES) -> ConfirmReadsCases:
    where = _relative(path)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    error = next(Draft202012Validator(SCHEMA).iter_errors(data), None)
    if error is not None:
        at = "/".join(str(p) for p in error.absolute_path) or "(root)"
        raise DescriptionError(f"{where}: does not match the confirm_reads cases form at {at}: {error.message}")
    names = [refused["name"] for refused in data["refused"]]
    if len(set(names)) != len(names):
        raise DescriptionError(f"{where}: a case name is declared twice")
    description = {"connector": data["connector"], "functions": data["functions"]}
    check_schema(description, where)
    check_rules(description, where)
    for refused in data["refused"]:
        got = refusal_of(description, refused, where)
        if got != refused["refusal"]:
            raise DescriptionError(f"{where}: refused case {refused['name']}: the fabrique answers {got}, the file says "
                                   f"{refused['refusal']}")
    missing = sorted(set(REFUSALS) - {refused["refusal"] for refused in data["refused"]})
    if missing:
        raise DescriptionError(f"{where}: no refused case for {', '.join(missing)}")
    return ConfirmReadsCases(description=Description(path=path, data=description), refused=data["refused"])


def typescript_source(loaded: ConfirmReadsCases) -> str:
    """`ts/src/confirm-reads-cases.ts` : le module du connecteur des cas, puis les confirmations refusées, dans les noms de
    la sortie."""
    connector = loaded.description.name
    played = host_cases(loaded.refused)
    module = connector_module(loaded.description, source=_relative(loaded.description.path))
    refused = "\n".join(
        f"  {js({**case, 'of': connector + '.' + case['of'], 'confirm': confirm_fields(connector, case['confirm'])})},"
        for case in played)
    return (module.source + TYPE.format(refusals=js(refusals_of(played, REFUSALS)))
            + f"\nexport const confirmReadsRefused: readonly ConfirmReadsRefused[] = [\n{refused}\n]\n")
