"""Comptes jamais partagés (`accounts_never_shared`, règle 35, docs/conception/compte.md) : la marque vaut `true`, ne va
qu'avec des accès que chaque personne ouvre pour elle-même, sort en TypeScript et jamais dans la description Python."""
import copy
import dataclasses
import re

import pytest

from fabrique import served
from fabrique.descriptions import CONNECTORS, DescriptionError, check, load_all
from fabrique.typescript import connector_module
from oto.connectors.custom_api.profile import CONNECTOR_KEYS

DESCRIPTIONS = {d.name: d for d in load_all(CONNECTORS)}
#: Par clé, par consentement d'une personne, par compte rattaché, par plusieurs accès.
KEY, CONSENT, LINKED, SEVERAL = "sellsy", "gmail", "linkedin_unipile", "google_search_console"


def _marked(name, modes=None, mark=True):
    data = copy.deepcopy(DESCRIPTIONS[name].data)
    data["connector"]["accounts_never_shared"] = mark
    for function in data["functions"]:  # la règle 36, jugée dans tests/test_sends.py
        if function["class"] == "sensitive" and "send" not in function:
            function["sends"] = False
    if modes is not None:
        data["connector"]["modes"] = modes
    return data


@pytest.mark.parametrize("name, modes", [
    (KEY, ["byo_user"]), (KEY, ["platform", "byo_user"]), (CONSENT, ["platform"]), (CONSENT, ["platform", "byo_user"]),
    (LINKED, ["platform"]),
])
def test_the_mark_goes_with_an_access_each_person_opens(name, modes):
    data = _marked(name, modes)
    for function in data["functions"]:  # `sends: false` ne va pas avec `effect: send` (règle 36)
        if function.get("effect") == "send" and "sends" in function:
            del function["effect"]
    check(data, DESCRIPTIONS[name].path)


@pytest.mark.parametrize("name, modes, message", [
    (KEY, ["byo_org"], "does not go with the mode byo_org"),
    (KEY, ["byo_user", "byo_org"], "does not go with the mode byo_org"),
    (LINKED, ["platform", "byo_org"], "does not go with the mode byo_org"),
    (KEY, ["platform"], "needs an access each person opens for themselves"),
])
def test_the_mark_is_refused_with_a_common_account(name, modes, message):
    with pytest.raises(DescriptionError, match=re.escape(f"accounts_never_shared {message}")):
        check(_marked(name, modes), DESCRIPTIONS[name].path)


def test_each_access_is_judged():
    data = _marked(SEVERAL)
    with pytest.raises(DescriptionError, match="access .*: accounts_never_shared"):
        check(data, DESCRIPTIONS[SEVERAL].path)
    for access in data["connector"]["accesses"]:
        access["modes"] = ["byo_user"]
    check(data, DESCRIPTIONS[SEVERAL].path)


@pytest.mark.parametrize("mark", [False, None, 1, "true"])
def test_the_mark_is_true_or_absent(mark):
    with pytest.raises(DescriptionError):
        check(_marked(CONSENT, ["platform"], mark), DESCRIPTIONS[CONSENT].path)


def _without(source, *lines):
    for line in lines:
        source = source.replace(line, "")
    return source


def test_typescript_carries_the_mark_and_python_is_unchanged():
    plain = DESCRIPTIONS[LINKED]
    marked = dataclasses.replace(plain, data=_marked(LINKED))
    line, required = "  accountsNeverShared: true,\n", '  requires: ["accountsNeverShared"],\n'
    source = connector_module(marked).source
    assert line in source and required in source
    # Une fonction qui exige déjà autre chose porte la marque à la suite de sa liste.
    bare = _without(source, line, required, "  sends: false,\n").replace(', "accountsNeverShared"]', "]")
    assert bare == _without(connector_module(plain).source, "  sends: false,\n")
    assert served.served(marked) == served.served(plain)


def test_a_custom_api_does_not_admit_the_mark():
    assert "accounts_never_shared" not in CONNECTOR_KEYS
