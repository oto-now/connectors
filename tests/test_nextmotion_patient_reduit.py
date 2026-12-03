"""Nextmotion : le patient sort réduit.

Les commentaires du praticien sur un patient (`doctor_comments`, texte clinique libre) et
ses photographies ne sortent par aucune fonction de la description ; un devis, une
facture, un avoir ou un paiement ne garde de son patient que `id`, `first_name` et
`last_name`. Le retrait est une liste de chemins (`output.strip`) : ce test joue la
description servie sur une réponse simulée qui porte TOUS les champs du patient du
schéma relu le 2026-12-03, et refuse qu'un autre en sorte. Un champ ajouté au schéma
par l'éditeur s'ajoute ici et au retrait, ensemble.
"""
from __future__ import annotations

import copy

import pytest

from oto.connectors import descriptions, serve

#: Les champs du patient (`OApiPatient`) dans le schéma public relu le 2026-12-03.
CHAMPS_DU_PATIENT = frozenset({
    "id", "first_name", "last_name", "created_time", "modified_time", "doctor_comments",
    "is_archived", "patient_number", "birth_date", "age", "gender", "phone_number",
    "postal_address", "zip_code", "city", "country", "latitude", "longitude",
    "has_email_contact_consent", "has_phone_contact_consent", "has_sms_contact_consent",
    "has_post_contact_consent", "email", "preview_photograph", "photograph"})
#: Ce qu'un document de vente garde de son patient.
GARDE_EMBARQUE = frozenset({"id", "first_name", "last_name"})
#: Ce que la fiche d'un patient ne sert jamais.
JAMAIS = frozenset({"doctor_comments", "photograph", "preview_photograph"})

#: Les fonctions dont la réponse porte un patient, et où.
FICHE = ("convert_lead_to_patient", "list_patients", "get_patient", "create_patient",
         "update_patient")
EMBARQUE = {n: ("data", "patient") for n in (
    "list_quotes", "get_quote", "list_invoices", "get_invoice", "update_quote", "validate_quote",
    "update_invoice", "validate_invoice", "pay_invoice", "create_credit_note")}
EMBARQUE.update({n: ("data", "invoice", "patient") for n in (
    "list_payments", "get_payment", "update_payment")})


def _patient():
    return {c: f"v-{c}" for c in CHAMPS_DU_PATIENT}


def _fonction(nom):
    (fn,) = [f for f in descriptions.load("nextmotion")["functions"] if f["name"] == nom]
    return fn


def _emboite(chemin, valeur):
    for cle in reversed(chemin):
        valeur = {cle: valeur}
    return valeur


def _au(reponse, chemin):
    for cle in chemin:
        reponse = reponse[cle]
    return reponse


@pytest.mark.parametrize("nom", FICHE)
@pytest.mark.parametrize("liste", [False, True])
def test_la_fiche_d_un_patient_ne_sert_ni_commentaires_ni_photos(nom, liste):
    reponse = {"data": [_patient()] if liste else _patient()}
    sortie = serve.result(_fonction(nom), [copy.deepcopy(reponse)])
    servi = sortie["data"][0] if liste else sortie["data"]
    assert set(servi) == CHAMPS_DU_PATIENT - JAMAIS


@pytest.mark.parametrize("nom", sorted(EMBARQUE))
@pytest.mark.parametrize("liste", [False, True])
def test_un_document_de_vente_ne_garde_que_l_id_et_le_nom_du_patient(nom, liste):
    chemin = EMBARQUE[nom]
    reponse = _emboite(chemin[1:], _patient())
    reponse = {"data": [reponse] if liste else reponse}
    sortie = serve.result(_fonction(nom), [copy.deepcopy(reponse)])
    racine = sortie["data"][0] if liste else sortie["data"]
    assert set(_au(racine, chemin[1:])) == GARDE_EMBARQUE


def test_toute_fonction_qui_porte_un_patient_est_couverte():
    """Une fonction qui retire un champ du patient est dans l'une des deux listes."""
    couvertes = set(FICHE) | set(EMBARQUE)
    retirent = {f["name"] for f in descriptions.load("nextmotion")["functions"]
                if any(p.endswith(".doctor_comments")
                       for p in (f.get("output") or {}).get("strip", []))}
    assert retirent == couvertes


def test_un_appel_s_enregistre_sans_texte_libre():
    fn = _fonction("create_call")
    libres = {"notes", "summary", "transcript", "transcript_insights", "recording_url"}
    assert not libres & set(fn["input"]["properties"])
    assert not libres & set((fn["call"].get("body") or {}))
