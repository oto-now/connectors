"""La description `fod` 3.1.0 : la recherche de marques de l'INPI entre en lecture seule, dans une famille propre,
`ip_`, lue sur le service à b2f88d1 (app/marques.py).

Une marque se cherche par son nom, pas par une entreprise. Le quota de l'INPI est bas et partagé par tous les
consommateurs : un 429 est un refus nommé qui demande d'attendre, et les deux fonctions le disent, comme elles disent
qu'elles ne sont pas un avis juridique de disponibilité et qu'il faut citer la source et sa date de mise à jour.
"""
from __future__ import annotations

import copy

import jsonschema
import yaml

from fabrique.descriptions import CONNECTORS, check

FOD = CONNECTORS / "fod" / "connector.yaml"
ROUTES = {
    "ip_search_trademarks": ("GET", "/api/marques"),
    "ip_get_trademark": ("GET", "/api/marques/{office}/{numero}"),
}


def _description() -> dict:
    return copy.deepcopy(yaml.safe_load(FOD.read_text(encoding="utf-8")))


def _functions() -> dict[str, dict]:
    return {f["name"]: f for f in _description()["functions"]}


def _accepts(name: str, arguments: dict) -> bool:
    return jsonschema.Draft202012Validator(_functions()[name]["input"]).is_valid(arguments)


def test_the_description_is_version_3_1_or_later_and_passes_the_fabrique():
    description = _description()
    major, minor, _ = (int(n) for n in description["connector"]["version"].split("."))
    assert (major, minor) >= (3, 1)
    check(description, FOD)


def test_each_function_is_a_read_on_its_route():
    functions = _functions()
    for name, (method, path) in ROUTES.items():
        function = functions[name]
        assert function["class"] == "read", name
        assert function.get("act", False) is False, name
        assert (function["call"]["method"], function["call"]["path"]) == (method, path), name


def test_the_text_served_says_quota_legal_limit_and_source():
    for name in ROUTES:
        description = _functions()[name]["description"]
        assert "quota" in description and "shared" in description, name
        assert "Not a legal opinion on availability" in description, name
        assert "source.mise_a_jour" in description, name


def test_a_spent_quota_is_a_named_refusal_on_both_functions():
    for name in ROUTES:
        refusals = {r["code"]: r for r in _functions()[name]["refusals"]}
        assert refusals["trademark_quota_exhausted"]["when"] == 429, name
        assert "tens of minutes" in refusals["trademark_quota_exhausted"]["message"], name


def test_an_unknown_number_is_a_named_refusal():
    function = _functions()["ip_get_trademark"]
    assert {r["code"] for r in function["refusals"]} >= {"trademark_not_found"}
    assert function["expect"] == [{"kind": "non_empty", "refusal": "trademark_not_found", "path": "numero"}]


def test_offices_and_classes_are_closed_comma_lists():
    search = "ip_search_trademarks"
    assert _accepts(search, {"q": "lumen", "offices": "FR,EU,WO", "classes": "1,9,35,45"})
    assert not _accepts(search, {"q": "lumen", "offices": "US"})
    assert not _accepts(search, {"q": "lumen", "offices": "FR,"})
    assert not _accepts(search, {"q": "lumen", "classes": "0"})
    assert not _accepts(search, {"q": "lumen", "classes": "46"})
    assert not _accepts(search, {"q": "lumen", "classes": "9;35"})
    assert not _accepts(search, {"q": "lumen", "page": 101})
    assert not _accepts(search, {"q": "lumen", "size": 101})
    assert not _accepts(search, {"q": "lumen", "match": "fuzzy"})


def test_a_record_takes_an_office_and_digits():
    assert _accepts("ip_get_trademark", {"office": "EU", "numero": "018123456"})
    assert not _accepts("ip_get_trademark", {"office": "US", "numero": "5316524"})
    assert not _accepts("ip_get_trademark", {"office": "FR", "numero": "FR5316524"})
    assert not _accepts("ip_get_trademark", {"office": "FR"})
