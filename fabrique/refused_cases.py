"""Les cas refusés que l'hôte joue aussi, et ceux que seule la fabrique refuse (`fabrique_only: true`).

Un cas `fabrique_only` porte une exigence d'écriture que la déclaration de l'hôte n'a pas : il reste dans le fichier et dans
les essais de la fabrique, et ne sort pas en TypeScript, où l'hôte accepterait ce qu'on lui dirait refusé.
"""
from __future__ import annotations


def host_cases(refused: list[dict]) -> list[dict]:
    """Les cas refusés que la déclaration de l'hôte refuse aussi."""
    return [case for case in refused if "fabrique_only" not in case]


def refusals_of(cases: list[dict], order: tuple[str, ...]) -> list[str]:
    """Les refus de ces cas, dans l'ordre `order`."""
    found = {case["refusal"] for case in cases}
    return [refusal for refusal in order if refusal in found]
