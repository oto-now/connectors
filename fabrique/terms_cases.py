"""Les cas communs des conditions d'un service : `connectors/_cases/terms.yaml` (règle 38, `fabrique/terms.py`).

Chaque valeur de `connector.terms` y est admise, ou refusée sous son code. La fabrique les rejoue, puis écrit
`ts/src/terms-cases.ts`, dans les clés de la sortie TypeScript, pour l'hôte qui contrôle la définition reçue.
"""
from __future__ import annotations

import pathlib

import yaml

from .descriptions import CONNECTORS, REPO, DescriptionError
from .refused_cases import host_cases, refusals_of
from .terms import REFUSALS, terms_refusal
from .typescript import HEADER, js, js_block, terms_fields

CASES = CONNECTORS / "_cases" / "terms.yaml"
OUTPUT_NAME = "terms-cases.ts"


def load(path: pathlib.Path = CASES) -> dict:
    """Le fichier, chaque cas rejoué ; `DescriptionError` nommant le premier qui diffère, ou un code sans cas."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    for case in data["accepted"]:
        refusal = terms_refusal(case["terms"])
        if refusal is not None:
            raise DescriptionError(f"{path.name}: {case['name']!r}: refused, {refusal[0]}: {refusal[1]}")
    for case in data["refused"]:
        refusal = terms_refusal(case["terms"])
        if refusal is None or refusal[0] != case["refusal"]:
            raise DescriptionError(f"{path.name}: {case['name']!r}: expected {case['refusal']}, got {refusal}")
    missing = set(REFUSALS) - {case["refusal"] for case in data["refused"]}
    if missing:
        raise DescriptionError(f"{path.name}: no refused case for {', '.join(sorted(missing))}")
    return data


def typescript_source(data: dict) -> str:
    """`ts/src/terms-cases.ts` : le type des cas, puis les cas admis et ceux que l'hôte refuse aussi."""
    refused = host_cases(data["refused"])
    codes = " | ".join(js(code) for code in refusals_of(refused, REFUSALS))
    cases = {
        "accepted": [{"name": case["name"], "terms": terms_fields(case["terms"])} for case in data["accepted"]],
        "refused": [{"name": case["name"], "refusal": case["refusal"], "terms": terms_fields(case["terms"])} for case in refused],
    }
    return (HEADER.format(source=CASES.relative_to(REPO)) + "\n"
            + 'import type { ConnectorTerms } from "./types"\n\n'
            + "/** Why a declared `terms` is refused, judged in this order. */\n"
            + f"export type TermsRefusal = {codes}\n\n"
            + "/** The common cases of `terms`: values a host accepts, and values it refuses. */\n"
            + "export type TermsCases = {\n"
            + "  readonly accepted: readonly { readonly name: string; readonly terms: ConnectorTerms }[]\n"
            + "  readonly refused: readonly { readonly name: string; readonly refusal: TermsRefusal; readonly terms: unknown }[]\n"
            + "}\n\n"
            + "export const termsCases: TermsCases = " + js_block(cases, 0) + "\n")
