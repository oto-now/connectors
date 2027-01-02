"""La description `zohodesk_user` : les trois lectures de `zohodesk_articles`, chaque personne avec son compte.

Le moteur Python ne la joue pas (`organization_header`, que l'hôte pose) : ses fonctions sont comparées à celles de
`zohodesk_articles`, que ses essais jouent. Non essayé avec un vrai Zoho.
"""
from __future__ import annotations

import json

from oto.connectors import descriptions

PERSON, SHARED = descriptions.load("zohodesk_user"), descriptions.load("zohodesk_articles")
SCOPES = ["Desk.articles.READ", "Desk.search.READ", "Desk.basic.READ", "Desk.organization.READ"]


def test_it_sends_the_requests_of_zohodesk_articles():
    for key in ("name", "class", "input", "examples", "call"):
        assert [f[key] for f in PERSON["functions"]] == [f[key] for f in SHARED["functions"]], key
    assert {f["class"] for f in PERSON["functions"]} == {"read"}


def test_the_addresses_are_those_of_zohodesk_articles():
    for key, ours in (("base_urls", PERSON["connector"]["base_urls"]), ("token_urls", PERSON["connector"]["auth"]["token_urls"])):
        theirs = (SHARED["connector"] if key == "base_urls" else SHARED["connector"]["auth"])[key]
        assert ours["values"] == {region: theirs["values"][region] for region in ("com", "eu")}


def test_the_host_alone_gives_the_organization():
    connector = PERSON["connector"]
    assert connector["auth"]["organization_header"] == "orgId" and "headers" not in connector
    assert [s["name"] for s in connector["settings"]] == ["region"]
    assert "orgid" not in json.dumps(PERSON["functions"]).lower().replace("_", "")


def test_the_scopes_open_articles_and_the_identity_only():
    assert PERSON["connector"]["auth"]["scopes"] == SCOPES
    assert PERSON["connector"]["modes"] == ["byo_user"] and "credential" not in PERSON["connector"]


def test_both_products_name_a_person_by_the_same_identifier():
    """Une révocation retire d'un coup les jetons d'une personne pour une application : l'hôte compare `subject`."""
    crm = descriptions.load("zohocrm_user")["connector"]["auth"]["identity"]
    assert PERSON["connector"]["auth"]["identity"]["subject"] == "zuid" and crm["subject"].split(".")[-1] == "zuid"
