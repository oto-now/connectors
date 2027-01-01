"""La donnée personnelle (`personal: true`) des connecteurs Google, figée ici : un retrait se voit.

Ce qui est marqué, l'hôte ne le journalise jamais : ce qui désigne une personne (une adresse, un invité, l'agenda d'une
personne, nommé par son adresse) et ce qu'on lui écrit (destinataires, objet et corps d'un brouillon, titre, description
et lieu d'un événement envoyés aux invités, réponse à un commentaire, texte d'un document ou d'une présentation,
valeurs d'un tableur), les recherches libres qui peuvent nommer un correspondant, ainsi que les noms de fichiers et de
dossiers et les plages d'un tableur, dont l'onglet peut porter le nom d'une personne, et
les jetons de page, l'identifiant d'un droit d'accès, qui désigne une personne, et l'adresse d'une image à insérer. Les
autres identifiants et les index ne le sont pas : ils gardent un appel lisible au journal.
"""
from __future__ import annotations

import pytest
import yaml

from fabrique.descriptions import CONNECTORS, check

PERSONAL = {
    "gmail": {
        "list_messages": {"query", "page_token"},
        "list_drafts": {"query", "page_token"},
        "get_attachment": {"file_name"},
        "create_draft": {"to", "cc", "bcc", "subject", "text", "html", "in_reply_to", "references"},
        "create_forward_draft": {"to", "cc", "bcc", "subject", "text", "html"},
        "update_draft": {"to", "cc", "bcc", "subject", "text", "html", "in_reply_to", "references"},
    },
    "google_calendar": {
        "list_calendars": {"page_token"},
        "list_events": {"calendar_id", "query", "page_token"},
        "get_event": {"calendar_id"},
        "create_event": {"calendar_id", "summary", "description", "location", "attendees"},
        "update_event": {"calendar_id", "summary", "description", "location", "attendees"},
        "delete_event": {"calendar_id"},
    },
    "google_chat": {
        "list_spaces": {"page_token"},
        "find_direct_message": {"user"},
        "list_messages": {"filter", "page_token"},
        "post_message": {"text"},
        "reply_in_thread": {"text"},
    },
    "google_drive": {
        "list_files": {"query", "page_token"},
        "list_shared_drives": {"query", "page_token"},
        "download_file": {"file_name"},
        "export_file": {"file_name"},
        "create_folder": {"name"},
        "upload_file": {"description", "name"},
        "rename_file": {"name"},
        "share_file": {"email"},
        "delete_permission": {"permission_id"},
        "list_permissions": {"page_token"},
        "list_comments": {"page_token"},
        "reply_comment": {"content"},
    },
    "google_docs": {
        "insert_text": {"requests[].insertText.text"},
        "replace_all_text": {"requests[].replaceAllText.containsText.text", "requests[].replaceAllText.replaceText"},
        "insert_inline_image": {"requests[].insertInlineImage.uri"},
    },
    "google_sheets": {
        "read_ranges": {"ranges"},
        "write_ranges": {"data[].range", "data[].values"},
        "append_rows": {"range", "values"},
        "clear_ranges": {"ranges"},
    },
    "google_slides": {
        "replace_all_text": {"requests[].replaceAllText.containsText.text", "requests[].replaceAllText.replaceText"},
        "insert_text": {"requests[].insertText.text"},
    },
}
# Les mêmes fonctions sur les seuls fichiers choisis, sans la liste des Drive partagés.
PERSONAL["google_drive_files"] = {name: paths for name, paths in PERSONAL["google_drive"].items() if name != "list_shared_drives"}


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

