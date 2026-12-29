"""Les connecteurs qui portent `accounts_never_shared`, `send` ou `same_number_as`, et ceux d'entre eux qu'oto.cx sert.

La description servie en Python ne porte aucune des trois (`fabrique/served.py`) : son hôte ne réserve pas un compte à une
personne, ne plafonne aucun envoi, n'en tient pas la liste et ne compare aucun numéro. `SERVED_BY_OTO_CX` se tient donc à la
main, dans le commit qui ajoute ou retire la clé : une personne y dit si oto.cx sert le connecteur, et un `True` se relit
avant la fusion.
"""
from __future__ import annotations

import copy

import pytest

from fabrique import confirm_reads_cases, sends_cases
from fabrique.descriptions import load_all

#: Par connecteur qui porte `accounts_never_shared`, `send` ou `same_number_as` : est-il servi par oto.cx ? `True` : oui, `False` : non.
SERVED_BY_OTO_CX: dict[str, bool] = {"linkedin_unipile": True, "whatsapp_unipile": False}

HOSTED = sends_cases.load().accepted["hosted"].data


def _carried(data: dict) -> list[str]:
    """Les clés d'une description que l'hôte Python ne reçoit pas, dans l'ordre du fichier : celle du connecteur, puis
    celles des fonctions, chacune avec la sienne."""
    found = ["accounts_never_shared"] if "accounts_never_shared" in data["connector"] else []
    for function in data["functions"]:
        if "send" in function:
            found.append(f"send in {function['name']}")
        conditions = [one for read in function.get("confirm", {}).get("reads", []) for one in read.get("require", [])]
        if any("same_number_as" in one for one in conditions):
            found.append(f"same_number_as in {function['name']}")
    return found


def _problems(descriptions: list[dict], listed: dict[str, bool]) -> list[str]:
    """Ce qui manque à la liste, y est de trop ou n'y dit ni oui ni non ; chaque ligne dit quoi écrire."""
    carried = {data["connector"]["name"]: keys for data in descriptions if (keys := _carried(data))}
    problems = [
        f"{name} carries {', '.join(keys)}, which the Python description does not: write {name!r}: False in SERVED_BY_OTO_CX "
        f"if oto.cx does not serve this connector, or {name!r}: True if it does; True asks for a security review before merging"
        for name, keys in carried.items() if name not in listed
    ]
    problems += [f"{name} carries none of accounts_never_shared, send and same_number_as: remove its line from SERVED_BY_OTO_CX"
                 for name in listed if name not in carried]
    problems += [f"{name}: write True or False in SERVED_BY_OTO_CX, not {value!r}; True asks for a security review before merging"
                 for name, value in listed.items() if name in carried and not isinstance(value, bool)]
    return problems


def test_every_connector_with_a_key_the_python_host_does_not_get_is_listed():
    problems = _problems([description.data for description in load_all()], SERVED_BY_OTO_CX)
    assert not problems, "\n".join(problems)


def _sending() -> dict:
    """Une description factice qui ne porte que `send`."""
    data = copy.deepcopy(HOSTED)
    data["connector"]["name"] = "sending"
    del data["connector"]["accounts_never_shared"]
    return data


def _reserved() -> dict:
    """Une description factice qui ne porte que `accounts_never_shared` : ses fonctions disent `sends`, qui ne compte pas."""
    data = copy.deepcopy(HOSTED)
    data["connector"]["name"] = "reserved"
    for function in data["functions"]:
        if function.pop("send", None) is not None:
            function["sends"] = True
    return data


def _comparing() -> dict:
    """Une description factice qui ne porte que `same_number_as`, dans une confirmation."""
    data = copy.deepcopy(confirm_reads_cases.load().description.data)
    data["connector"]["name"] = "comparing"
    return data


def _silent() -> dict:
    """Une description factice sans aucune des trois : `sends` n'y compte pas."""
    data = _reserved()
    data["connector"]["name"] = "silent"
    del data["connector"]["accounts_never_shared"]
    return data


@pytest.mark.parametrize("described, keys", [
    (_reserved, {"accounts_never_shared"}), (_sending, {"send"}), (_comparing, {"same_number_as"}),
])
def test_a_connector_that_is_not_listed_is_named_with_what_to_write(described, keys):
    data = described()
    name = data["connector"]["name"]
    assert {key.split(" in ")[0] for key in _carried(data)} == keys
    [problem] = _problems([data], {})
    assert problem.startswith(f"{name} carries {_carried(data)[0]}")
    assert f"write {name!r}: False in SERVED_BY_OTO_CX if oto.cx does not serve this connector" in problem
    assert f"{name!r}: True if it does; True asks for a security review before merging" in problem


@pytest.mark.parametrize("served", [True, False])
def test_a_listed_connector_passes_with_either_answer(served):
    descriptions = [_reserved(), _sending(), _comparing(), _silent()]
    assert _problems(descriptions, {"reserved": served, "sending": served, "comparing": served}) == []


@pytest.mark.parametrize("name", ["silent", "absent"])
def test_a_line_too_many_is_named(name):
    assert _problems([_silent()], {name: False}) == [
        f"{name} carries none of accounts_never_shared, send and same_number_as: remove its line from SERVED_BY_OTO_CX"
    ]


def test_an_answer_that_is_neither_true_nor_false_is_refused():
    [problem] = _problems([_sending()], {"sending": None})
    assert problem.startswith("sending: write True or False in SERVED_BY_OTO_CX, not None")
