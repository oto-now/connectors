"""La donnée personnelle (`personal: true`) des connecteurs Google, figée ici : un retrait se voit.

Ce qui est marqué, l'hôte ne le journalise jamais : ce qui désigne une personne (une adresse, un invité, l'agenda d'une
personne, nommé par son adresse) et ce qu'on lui écrit (destinataires, objet et corps d'un brouillon, titre, description
et lieu d'un événement envoyés aux invités, réponse à un commentaire, texte d'un document ou d'une présentation,
valeurs d'un tableur), ainsi que les recherches libres qui peuvent nommer un correspondant. Les identifiants, les index,
les plages et les noms de fichier ne le sont pas : un nom de fichier nomme un document, et garde un appel lisible au
journal.
"""
from __future__ import annotations

import pytest
import yaml

from fabrique.descriptions import CONNECTORS, check

PERSONAL = {
    "gmail": {
        "list_messages": {"query"},
        "list_drafts": {"query"},
        "create_draft": {"to", "cc", "bcc", "subject", "text", "html", "in_reply_to", "references"},
        "update_draft": {"to", "cc", "bcc", "subject", "text", "html", "in_reply_to", "references"},
    },
    "google_calendar": {
        "list_events": {"calendar_id", "query"},
        "get_event": {"calendar_id"},
        "create_event": {"calendar_id", "summary", "description", "location", "attendees"},
        "update_event": {"calendar_id", "summary", "description", "location", "attendees"},
        "delete_event": {"calendar_id"},
    },
    "google_drive": {
        "list_files": {"query"},
        "upload_file": {"description"},
        "share_file": {"email"},
        "reply_comment": {"content"},
    },
    "google_docs": {
        "insert_text": {"requests[].insertText.text"},
        "replace_all_text": {"requests[].replaceAllText.containsText.text", "requests[].replaceAllText.replaceText"},
    },
    "google_sheets": {
        "write_ranges": {"data[].values"},
        "append_rows": {"values"},
    },
    "google_slides": {
        "replace_all_text": {"requests[].replaceAllText.containsText.text", "requests[].replaceAllText.replaceText"},
        "insert_text": {"requests[].insertText.text"},
    },
}


def _personal_paths(schema: dict, prefix: str = "") -> set[str]:
    """Le chemin de chaque propriété marquée : `a.b` dans un objet, `a[].b` dans les éléments d'une liste."""
    found = set()
    for name, prop in (schema.get("properties") or {}).items():
        path = f"{prefix}{name}"
        if prop.get("personal") is True:
            found.add(path)
            continue
        found |= _personal_paths(prop, path + ".")
        if isinstance(prop.get("items"), dict):
            found |= _personal_paths(prop["items"], path + "[].")
    return found


def _description(name: str) -> dict:
    return yaml.safe_load((CONNECTORS / name / "connector.yaml").read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", sorted(PERSONAL))
def test_what_designates_a_person_or_is_written_to_one_is_personal(name):
    description = _description(name)
    check(description, CONNECTORS / name / "connector.yaml")
    found = {f["name"]: _personal_paths(f["input"]) for f in description["functions"]}
    assert {function: paths for function, paths in found.items() if paths} == PERSONAL[name]

