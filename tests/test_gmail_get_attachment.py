"""`get_attachment` retrouve une pièce jointe par son nom, même écrit autrement.

Un « é » peut être composé chez l'agent et décomposé dans le nom du fichier : les deux
s'affichent pareil, mais ne sont pas égaux octet pour octet. Le nom se compare en Unicode
NFC des deux côtés ; à défaut, sans la casse ni les espaces autour, si une seule pièce
correspond alors.

Aucun réseau : le service Google est mocké.
"""
from __future__ import annotations

import base64
import unicodedata
from unittest.mock import MagicMock

import pytest

from oto.tools.google.gmail.lib.gmail_client import GmailClient, GmailClientError


def _client(names: list[str]) -> GmailClient:
    client = GmailClient.__new__(GmailClient)  # pas d'auth : on teste la résolution du nom
    client.service = MagicMock()
    parts = [
        {"filename": name, "mimeType": "application/pdf", "body": {"attachmentId": f"att-{i}"}}
        for i, name in enumerate(names)
    ]
    client.service.users().messages().get().execute.return_value = {"payload": {"parts": parts}}
    attachments = client.service.users().messages().attachments()
    attachments.get.side_effect = lambda **kw: MagicMock(
        execute=MagicMock(return_value={"data": base64.urlsafe_b64encode(kw["id"].encode()).decode()})
    )
    return client


def test_should_find_a_decomposed_name_from_a_composed_one():
    decomposed = unicodedata.normalize("NFD", "Relevé.pdf")
    composed = unicodedata.normalize("NFC", "Relevé.pdf")
    assert decomposed != composed
    found = _client(["autre.pdf", decomposed]).get_attachment("m1", composed)
    assert found["data"] == b"att-1"
    assert found["filename"] == decomposed


def test_should_ignore_case_and_surrounding_spaces_when_one_attachment_matches():
    found = _client(["Facture.PDF"]).get_attachment("m1", " facture.pdf ")
    assert found["data"] == b"att-0"
    assert found["filename"] == "Facture.PDF"


def test_should_not_guess_between_several_attachments_that_differ_only_by_case():
    with pytest.raises(GmailClientError, match="not found"):
        _client(["Facture.pdf", "FACTURE.pdf"]).get_attachment("m1", "facture.pdf")


def test_should_prefer_the_exact_name_over_a_case_variant():
    found = _client(["FACTURE.pdf", "facture.pdf"]).get_attachment("m1", "facture.pdf")
    assert found["data"] == b"att-1"


def test_should_name_the_attachments_of_the_message_when_none_matches():
    with pytest.raises(GmailClientError, match="'devis.pdf'"):
        _client(["devis.pdf"]).get_attachment("m1", "facture.pdf")


def test_should_keep_index_among_attachments_of_the_same_name():
    found = _client(["image.png", "image.png"]).get_attachment("m1", "image.png", index=1)
    assert found["data"] == b"att-1"
