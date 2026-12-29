"""Règle 40 : le message d'un refus ne renvoie pas à la réponse du tiers, que l'assistant ne reçoit pas."""
from __future__ import annotations

import pathlib

import pytest
import yaml

from fabrique.descriptions import check
from fabrique.refusal_text import pointing
from oto.connectors.rules.checks import DescriptionError

MAILPOOL = pathlib.Path(__file__).resolve().parent.parent / "connectors" / "mailpool" / "connector.yaml"


@pytest.mark.parametrize("message", [
    "Acme rejected the request: error.message says why.",
    "Acme rejected the request: its message says why (an unknown id).",
    "Acme refused a value: fieldName and errorType say which.",
    "Acme could not validate the request: detail names the field.",
    "Acme rejected the request: errors[].detail and errors[].source name the faulty part.",
    "Acme refused a duplicate: a contact exists (error carries its id).",
    "A record with this value exists: Acme's message gives its id.",
    "The token lacks a scope; Acme names it in its message.",
    "Acme refused the call; the reason in the response tells which.",
    "Acme rate limit reached: wait the Retry-After seconds.",
    "Acme rate limit reached: retry after error.retry_after_seconds.",
    "Acme is throttling these requests: retry after the delay it gives.",
])
def test_a_message_that_points_at_the_answer_is_refused(message):
    assert pointing(message) is not None


@pytest.mark.parametrize("message", [
    "Acme rejected the request: an unknown id or an invalid value. Check the arguments.",
    "No such message: read the list again.",
    "This code is in no classification. Check it.",
    "The balance does not cover this batch: get_credits gives the balance.",
    "No property with this internal name: list_properties lists them.",
    "Acme is throttling these requests: retry after a delay.",
])
def test_a_message_that_stands_alone_is_accepted(message):
    assert pointing(message) is None


@pytest.mark.parametrize("place", ["errors", "refusals"])
def test_the_rule_is_judged_on_both_tables(place):
    data = yaml.safe_load(MAILPOOL.read_text(encoding="utf-8"))
    text = "Mailpool rejected the request: its message says why."
    if place == "errors":
        data["connector"]["errors"][0]["message"] = text
    else:
        data["functions"][0].setdefault("refusals", []).append({"code": "refused_here", "when": 409, "message": text})
    with pytest.raises(DescriptionError, match="refusal_text_points_at_the_answer"):
        check(data, MAILPOOL)
