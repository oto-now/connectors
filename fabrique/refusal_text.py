"""Règle 40 : le message d'un refus se suffit à lui-même (docs/conception/signal-de-refus.md, « La table »).

L'assistant reçoit le message écrit dans la description, jamais le corps ni les en-têtes de la réponse du tiers. Un
message ne renvoie donc pas à eux (« error.message says why », « its details name the field », « wait the Retry-After
seconds ») : il dit ce qui a pu clocher et quoi vérifier. La règle reconnaît des tournures, pas un sens : elle rattrape les
plus courantes, la relecture fait le reste.
"""
from __future__ import annotations

import re

from oto.connectors.rules.checks import DescriptionError

#: Les tournures refusées, sans égard à la casse.
POINTS_AT_THE_ANSWER = re.compile(
    # « says why », « tells which », « say what »
    r"\b(?:says?|tells?) (?:which|why|what|when)\b"
    # « its message gives the id », « detail names the field », « (error carries its id) »
    r"|\b(?:errors?|details?|messages?|reasons?|codes?|answer|response)\b[^.:;,()]{0,30}\b(?:names?|gives?|carr(?:y|ies)|says?|tells?|explains?)\b"
    # « names it in its message », « the reason in the response »
    r"|\bin (?:its|the) (?:error|details?|message|answer|response)\b"
    # un chemin de la réponse : « errors[].detail », « error.message »
    r"|\w\[\]|\berrors?\.\w"
    # une attente que seul un en-tête dit
    r"|\bretry[-_]after\b|\bretry_after_\w+|\bdelay it gives\b",
    re.IGNORECASE)


def pointing(message: str) -> str | None:
    """Le passage du message qui renvoie à la réponse du tiers, ou `None`."""
    found = POINTS_AT_THE_ANSWER.search(message)
    return found[0] if found else None


def check_refusal_texts(data: dict, where: str) -> None:
    entries = [("connector.errors", entry) for entry in data["connector"]["errors"]]
    entries += [(f"function {function['name']}: refusals", refusal)
                for function in data["functions"] for refusal in function.get("refusals", [])]
    for place, entry in entries:
        passage = pointing(entry["message"])
        if passage is not None:
            raise DescriptionError(
                f"{where}: {place}: {entry['code']}: the message points at the vendor's answer ({passage!r}), which the "
                "assistant never receives (refusal_text_points_at_the_answer): say what may be wrong and what to check")
