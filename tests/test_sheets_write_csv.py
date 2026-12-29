"""`write_csv` : remplacer un onglet ne le laisse jamais vide.

L'écriture passe avant l'effacement : si elle échoue, l'ancien contenu est toujours là."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from oto.tools.common.partial_write import PartialWriteError
from oto.tools.google.sheets.lib.sheets_client import SheetsClient


@pytest.fixture()
def onglet(tmp_path):
    """Un tableur en mémoire : l'onglet « Suivi », 5 lignes sur 4 colonnes, déjà rempli."""
    with patch("oto.tools.google.sheets.lib.sheets_client.build"):
        client = SheetsClient(credentials=object())
    journal, values = [], client.sheets.values.return_value

    def appel(nom, reponse):
        def fait(**kwargs):
            requete = MagicMock()

            def execute():
                journal.append((nom, kwargs))
                if isinstance(reponse.get("erreur"), Exception):
                    raise reponse["erreur"]
                return reponse
            requete.execute = execute
            return requete
        return fait

    reponses = {nom: {} for nom in ("update", "clear", "batchClear")}
    for nom, reponse in reponses.items():
        setattr(values, nom, appel(nom, reponse))
    client.sheets.get = appel("get", {
        "spreadsheetId": "sid", "properties": {"title": "T"},
        "sheets": [{"properties": {"sheetId": 1, "title": "Suivi",
                                   "gridProperties": {"rowCount": 5, "columnCount": 4}}}]})

    def ecrire(texte, nom="Suivi"):
        chemin = tmp_path / "f.csv"
        chemin.write_text(texte, encoding="utf-8")
        return client.write_csv("sid", str(chemin), nom)
    return ecrire, journal, reponses


def test_it_writes_first_then_clears_only_what_remains_around(onglet):
    ecrire, journal, _ = onglet
    ecrire("a,b\nc\n")
    assert [nom for nom, _ in journal] == ["update", "get", "batchClear"]
    assert journal[0][1]["body"] == {"values": [["a", "b"], ["c", ""]]}, "ligne courte complétée"
    assert journal[2][1]["body"] == {"ranges": ["'Suivi'!3:5", "'Suivi'!C1:D2"]}


def test_a_write_that_fails_clears_nothing(onglet):
    ecrire, journal, reponses = onglet
    reponses["update"]["erreur"] = TimeoutError()
    with pytest.raises(TimeoutError):
        ecrire("a,b\n")
    assert [nom for nom, _ in journal] == ["update"]


def test_a_cleaning_that_fails_says_the_csv_is_written(onglet):
    ecrire, _, reponses = onglet
    reponses["batchClear"]["erreur"] = TimeoutError()
    with pytest.raises(PartialWriteError, match="is written.*old cells may remain") as e:
        ecrire("a,b\nc,d\n")
    assert e.value.done == {"rows": 2, "columns": 2} and e.value.unconfirmed


def test_a_file_as_large_as_the_sheet_clears_nothing(onglet):
    ecrire, journal, _ = onglet
    ecrire("a,b,c,d\n" * 5, nom="suivi")
    assert [nom for nom, _ in journal] == ["update", "get"]


def test_an_empty_file_still_empties_the_sheet(onglet):
    ecrire, journal, _ = onglet
    ecrire("")
    assert [nom for nom, _ in journal] == ["clear", "update"]
