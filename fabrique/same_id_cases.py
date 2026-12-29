"""Les cas communs du contrôle `same_id` : `connectors/_cases/same_id.yaml`, joués par le paquet de l'hôte.

Le fichier porte un connecteur et une fonction synthétiques, contrôlés comme une description, et des cas : l'identifiant
demandé, la réponse, et si elle est rendue (`same`) ou remplacée par le refus nommé. La fabrique en tire
`ts/src/same-id-cases.ts`, exposé sous `./same-id-cases` ; côté Python, `tests/test_same_id_cases.py` joue les cas contre
le moteur de la lib. `python -m fabrique --check` échoue quand le module TypeScript commité ne suit plus le fichier.
"""
from __future__ import annotations

import pathlib
from dataclasses import dataclass

import yaml
from jsonschema import Draft202012Validator

from .descriptions import CONNECTORS, REPO, Description, DescriptionError, check_rules, check_schema
from .typescript import connector_module, js

CASES = CONNECTORS / "_cases" / "same_id.yaml"
OUTPUT_NAME = "same-id-cases.ts"

# La forme du fichier ; `connector` et `function` se valident ensuite comme une description.
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["connector", "function", "cases"],
    "properties": {
        "connector": {"type": "object"},
        "function": {"type": "object"},
        "cases": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["name", "asked", "answer", "same"],
                "properties": {
                    "name": {"type": "string", "pattern": "^[a-z][a-z0-9_]*$"},
                    "asked": {"type": "string"},
                    "answer": {},
                    "same": {"type": "boolean"},
                },
            },
        },
    },
}

TYPE = '''
/** One call of the function: the argument, the answer of the API, and whether the agent reads it or the refusal. */
export type SameIdCase = { readonly name: string; readonly asked: string; readonly answer: unknown; readonly same: boolean }
'''


@dataclass(frozen=True)
class SameIdCases:
    description: Description
    cases: list[dict]


def _relative(path: pathlib.Path) -> str:
    try:
        return str(path.relative_to(REPO))
    except ValueError:
        return str(path)


def load(path: pathlib.Path = CASES) -> SameIdCases:
    where = _relative(path)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    error = next(Draft202012Validator(SCHEMA).iter_errors(data), None)
    if error is not None:
        at = "/".join(str(p) for p in error.absolute_path) or "(root)"
        raise DescriptionError(f"{where}: does not match the same_id cases form at {at}: {error.message}")
    names = [case["name"] for case in data["cases"]]
    if len(set(names)) != len(names):
        raise DescriptionError(f"{where}: a case name is declared twice")
    description = {"connector": data["connector"], "functions": [data["function"]]}
    check_schema(description, where)
    check_rules(description, where)
    return SameIdCases(description=Description(path=path, data=description), cases=data["cases"])


def typescript_source(loaded: SameIdCases) -> str:
    """`ts/src/same-id-cases.ts` : le module du connecteur des cas, puis les cas."""
    module = connector_module(loaded.description, source=_relative(loaded.description.path))
    cases = "\n".join(f"  {js(case)}," for case in loaded.cases)
    return f"{module.source}{TYPE}\nexport const sameIdCases: readonly SameIdCase[] = [\n{cases}\n]\n"
