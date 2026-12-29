"""`google_drive_files` : déplacer un fichier, et lire les accès montrés avec la demande d'accord.

Les deux fonctions qui déplacent un fichier déclarent ce que l'hôte lit et montre avant de demander l'accord
(`confirm.reads`, règle 34) : les accès du dossier d'arrivée et ceux du fichier. Le moteur Python ne fait pas ces lectures ;
ces essais tiennent la déclaration.
"""
from __future__ import annotations

import re

import pytest
import yaml

from fabrique.descriptions import CONNECTORS

FUNCTIONS = {f["name"]: f for f in yaml.safe_load(
    (CONNECTORS / "google_drive_files" / "connector.yaml").read_text(encoding="utf-8"))["functions"]}
MOVES = ["move_file", "move_file_to_shared_drive"]
SHOWN = {"type", "role", "displayName", "emailAddress", "id", "expirationTime", "view"}


def _reads(name: str) -> list[dict]:
    return FUNCTIONS[name]["confirm"]["reads"]


def _asked(function: str) -> str:
    return FUNCTIONS[function]["call"]["constants"]["query"]["fields"]


def test_only_these_functions_change_the_folder_of_a_file():
    moving = [name for name, f in FUNCTIONS.items() if {"addParents", "removeParents"} & set(f["call"].get("query", {}))]
    assert moving == MOVES


@pytest.mark.parametrize("name", MOVES)
def test_a_move_shows_the_folder_then_the_file(name):
    function, reads = FUNCTIONS[name], _reads(name)
    assert function["class"] == "sensitive" and "{add_parent_id}" in function["confirm"]["summary"]
    folder, file = reads[:-1], reads[-1]
    assert {r["arguments"]["file_id"]["argument"] for r in folder} == {"add_parent_id"}
    assert file["arguments"] == {"file_id": {"argument": "file_id"}}
    assert folder[0]["require"][0]["equals"] == "application/vnd.google-apps.folder"
    shown = {key: field for read in reads for key, field in read["show"].items()}
    for access in ("folder_access", "file_access"):
        assert shown[access]["kind"] == "rows" and set(shown[access]["fields"]) == SHOWN


@pytest.mark.parametrize("name", MOVES)
def test_the_summary_says_who_gains_and_who_loses(name):
    summary = FUNCTIONS[name]["confirm"]["summary"]
    assert "gets the same access" in summary and "loses it" in summary
    assert ("belongs to the organization" in summary) == (name == "move_file_to_shared_drive")


def test_each_function_keeps_to_its_folders():
    """`owners` n'est jamais donné dans un Drive partagé, `driveId` jamais ailleurs : exigés, ils refusent l'autre dossier."""
    mine, shared = _reads("move_file")[0]["show"], _reads("move_file_to_shared_drive")[0]["show"]
    assert mine["folder_owners"]["path"] == "owners" and "optional" not in mine["folder_owners"]
    assert shared["shared_drive"]["path"] == "driveId" and "optional" not in shared["shared_drive"]


def test_an_access_list_that_is_not_given_is_said_and_a_partial_one_refused():
    mine, shared = _reads("move_file")[0]["show"]["folder_access"], _reads("move_file_to_shared_drive")[1]["show"]["folder_access"]
    assert mine["optional"] is True
    assert "optional" not in shared and shared["more"] == "nextPageToken"
    assert _asked("list_shared_drive_access").startswith("nextPageToken,")


@pytest.mark.parametrize("name", MOVES)
def test_google_is_asked_for_every_field_shown(name):
    """Drive ne rend que les champs que `fields` nomme : un champ montré sans être demandé manquerait toujours."""
    for read in _reads(name):
        asked = _asked(read["function"])
        top = set(re.sub(r"\([^)]*\)", "", asked).split(","))
        for condition in read.get("require", []):
            assert condition["path"] in top
        for field in read["show"].values():
            assert field["path"] in top
            if field["kind"] == "rows":
                inner = re.search(rf"{field['path']}\(([^)]*)\)", asked)[1].split(",")
                assert set(field["fields"]) <= set(inner)
