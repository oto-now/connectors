"""Nextmotion : le patient sort réduit, aucun texte libre sur un patient ne sort ni n'entre.

Les commentaires du praticien sur un patient (`doctor_comments`) et ses photographies ne
sortent par aucune fonction de la description ; un devis, une facture, un avoir, un paiement,
un rendez-vous ou un parcours ne garde de son patient que `id`, `first_name` et `last_name` ;
une demande de rendez-vous garde le nom du demandeur, sans ses coordonnées. Un document de
vente, un rendez-vous, un parcours, une demande de rendez-vous et tous leurs objets (lignes,
événement, praticiens, étapes…) ne sortent que par liste blanche. Les textes libres
liés à un patient (titre, sous-titre et notes de l'événement d'un rendez-vous ou d'un
parcours, et textes de ses SMS et WhatsApp ; objet d'un rendez-vous ; titre, notes, texte
libre, détail de remise, texte de modèle, détail des lignes et de leurs sous-tarifs, libellé
d'une ligne d'avoir et lien vers le document d'un devis, d'une facture, d'un avoir ; libellés
des étapes et nom de la consultation d'un parcours ; notes, résumé, transcription et
enregistrement d'un appel ; notes d'un prospect) ne sortent pas et ne
s'envoient pas, ni les réponses au questionnaire d'un document (`autocomplete`). Aucune
fonction n'envoie de message au patient (e-mail, SMS, WhatsApp) ni n'en écrit le contenu :
modèles de messages et e-mails après soin se lisent seulement.

Tout ce qui porte un patient garde une liste blanche de champs (`output.keep`), les autres
textes libres partent par une liste de chemins (`output.strip`) : ces tests les jouent sur une réponse
construite depuis l'extrait du schéma public (`fixtures/nextmotion_openapi_subset.json`,
servi à /open_api/docs/schema, relu le 2026-12-31 : pour chaque fonction décrite, son
opération avec corps de requête et réponses 200/201/204, et les schémas qu'elles atteignent ;
`nextmotion_extrait.py` l'écrit, et une CI hebdomadaire le confronte au schéma vivant). Un
objet anonyme se nomme par son porteur et son champ ; chaque option d'un `oneOf` ou d'un
`anyOf` est explorée.
Les fonctions qui portent un patient ou un texte libre se DÉDUISENT de l'extrait : une
fonction ajoutée qui renvoie un devis sans le retrait échoue ici. Un champ ajouté au
patient par l'éditeur ne sort pas ; il fait aussi échouer la comparaison avec
`CHAMPS_DU_PATIENT`, pour que l'on décide, après relecture de l'extrait, s'il est servi.

Le texte libre des réglages de la clinique (détail des tarifs, modèles de documents,
message de prépaiement, titres des statistiques, description des fonctionnalités) et celui
des événements du personnel (absences, horaires d'ouverture) reste : il ne dit rien d'un
patient.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest

import nextmotion_extrait
from oto.connectors import descriptions, serve

SPEC = json.loads(
    (Path(__file__).parent / "fixtures" / "nextmotion_openapi_subset.json").read_text())
SCHEMAS = SPEC["components"]["schemas"]
FONCTIONS = descriptions.load("nextmotion")["functions"]

#: Les champs du patient (`OApiPatient`) dans le schéma public relu le 2026-12-03.
CHAMPS_DU_PATIENT = frozenset({
    "id", "first_name", "last_name", "created_time", "modified_time", "doctor_comments",
    "is_archived", "patient_number", "birth_date", "age", "gender", "phone_number",
    "postal_address", "zip_code", "city", "country", "latitude", "longitude",
    "has_email_contact_consent", "has_phone_contact_consent", "has_sms_contact_consent",
    "has_post_contact_consent", "email", "preview_photograph", "photograph"})
#: Ce qu'un document de vente, un rendez-vous ou un parcours garde de son patient.
GARDE_EMBARQUE = frozenset({"id", "first_name", "last_name"})
#: Ce que la fiche d'un patient ne sert jamais.
JAMAIS = frozenset({"doctor_comments", "photograph", "preview_photograph", "latitude",
                    "longitude"})
PATIENT = "OApiPatient"
#: Le patient d'un rendez-vous ou d'un parcours, et une demande de rendez-vous, qui porte
#: elle-même l'identité du demandeur.
PATIENT_AGENDA = "CalendarPatient"
DEMANDE = "OApiAppointmentRequest"
#: Ce qu'une demande de rendez-vous ne sert jamais.
JAMAIS_DEMANDE = frozenset({"email", "phone_number", "birth_date", "age", "gender",
                            "pre_payment_message", "pre_payment_url"})

#: Les textes libres liés à un patient, par schéma qui les porte.
#: Le lien vers le fichier d'un document (`document`) sort aussi : aucune adresse ouverte.
MESSAGES = {f"appointment_{quand}_{canal}" for quand in ("scheduled", "reminder", "canceled")
            for canal in ("sms", "whatsapp_msg")}
TEXTES_LIBRES = {
    "CalendarEvent": {"title", "subtitle", "notes"} | MESSAGES,
    "CalendarAppointment": {"subject"},
    "OApiQuote": {"title", "notes", "free_text", "rebate_details", "template_text", "document",
                  "custom_reject_reason"},
    "OApiQuotedTreatment": {"details"},
    "OApiInvoice": {"title", "free_text", "rebate_details", "document"},
    "OApiInvoicedTreatment": {"details"},
    "OApiCreditNote": {"details", "document"},
    "OApiCreditNoteItem": {"name", "details"},
    "OApiCreditNoteSubamount": {"details"},
    # Le détail d'un sous-tarif sur la ligne d'un devis ou d'une facture (objet anonyme,
    # nommé par son porteur et son champ) ; celui d'un tarif de la clinique reste.
    "OApiQuotedTreatment.subpricing": {"details"},
    "OApiInvoicedTreatment.subpricing": {"details"},
    "CalendarJourneyStepLink": {"label"},
    "CalendarConsultation": {"name"},
    "Call": {"notes", "summary", "transcript", "transcript_insights", "recording_url",
             "play_recording_url"},
    "Lead": {"notes"},
    PATIENT: {"doctor_comments"},
}
#: Un événement d'agenda n'est lié à un patient que sous un objet qui porte un patient
#: (rendez-vous, parcours) ; une absence ou un horaire d'ouverture garde ses textes.
EVENEMENT = "CalendarEvent"


def _forme(chemin):
    return re.sub(r"\{[^}]+\}", "{}", chemin)


OPERATIONS = {(m, _forme(p)): op for p, ops in SPEC["paths"].items() for m, op in ops.items()}


def _operation(fn):
    cle = (fn["call"]["method"].lower(), _forme("/open_api" + fn["call"]["path"]))
    return OPERATIONS.get(cle)


def _reponse(op):
    for code in ("200", "201"):
        contenu = (op["responses"].get(code) or {}).get("content")
        if contenu:
            return contenu["application/json"]["schema"]
    return None


def _construit(schema, chemin=(), nom=None, parents=(), trouves=None, pile=()):
    """Une valeur qui porte TOUS les champs du schéma (une liste : un élément), et dans
    `trouves` chaque champ rencontré : (chemin, schéma qui le porte, schémas englobants)."""
    if "$ref" in schema:
        ref = schema["$ref"].rsplit("/", 1)[1]
        if ref in pile:
            return None
        return _construit(SCHEMAS[ref], chemin, ref, parents, trouves, pile + (ref,))
    if "allOf" in schema:
        parts = [_construit(s, chemin, nom, parents, trouves, pile) for s in schema["allOf"]]
        if len(parts) == 1:
            return parts[0]
        fusion = {}
        for p in parts:
            fusion.update(p or {})
        return fusion
    for cle in ("oneOf", "anyOf"):
        if cle in schema:
            # Chaque option est explorée : un champ de la seconde compte autant.
            options = [s for s in schema[cle] if s.get("$ref", "").rsplit("/", 1)[-1] != "NullEnum"]
            parts = [_construit(s, chemin, nom, parents, trouves, pile) for s in options]
            objets = [p for p in parts if isinstance(p, dict)]
            if not objets:
                return parts[0]
            fusion = {}
            for p in objets:
                fusion.update(p)
            return fusion
    if "enum" in schema:
        return schema["enum"][0]
    if schema.get("type") == "array" or "items" in schema:
        return [_construit(schema.get("items", {}), chemin, nom, parents, trouves, pile)]
    if "properties" in schema:
        if nom is None:
            # Un objet anonyme se nomme par son porteur et son champ
            # (`OApiQuotedTreatment.subpricing`) : ses textes libres se déclarent aussi.
            englobant = next((p for p in reversed(parents) if p), None)
            nom = f"{englobant}.{chemin[-1]}" if englobant and chemin else None
        valeur = {}
        for champ, sous in schema["properties"].items():
            trouves.append((chemin + (champ,), nom, parents))
            valeur[champ] = _construit(sous, chemin + (champ,), None, parents + (nom,), trouves, pile)
        return valeur
    genre = schema.get("type")
    if isinstance(genre, list):  # `["string", "null"]` : la valeur, pas son absence
        genre = next(g for g in genre if g != "null")
    return {"integer": 0, "number": 0.0, "boolean": False}.get(
        genre, f"v-{chemin[-1] if chemin else 'x'}")


def _lie_a_un_patient(schema, parents):
    if schema != EVENEMENT:
        return True
    englobant = next((p for p in reversed(parents) if p), None)
    return englobant is not None and "patient" in SCHEMAS.get(englobant, {}).get("properties", {})


def _analyse(fn):
    """La réponse construite depuis l'extrait, les chemins de ses textes libres liés à un
    patient, et les chemins de ses patients, avec le schéma de chacun."""
    op = _operation(fn)
    schema = _reponse(op) if op else None
    if schema is None:
        return None, set(), {}
    trouves = []
    reponse = _construit(schema, trouves=trouves)
    libres = {chemin for chemin, porteur, parents in trouves
              if chemin[-1] in TEXTES_LIBRES.get(porteur, ())
              and _lie_a_un_patient(porteur, parents)}
    patients = {chemin[:-1]: porteur for chemin, porteur, _ in trouves
                if porteur in (PATIENT, PATIENT_AGENDA, DEMANDE)}
    return reponse, libres, patients


ANALYSES = {fn["name"]: _analyse(fn) for fn in FONCTIONS}
FICHE = sorted(n for n, (_, _, pat) in ANALYSES.items() if pat.get(("data",)) == PATIENT)
DEMANDES = sorted(n for n, (_, _, pat) in ANALYSES.items() if pat.get(("data",)) == DEMANDE)
EMBARQUE = sorted(n for n, (_, _, pat) in ANALYSES.items() if set(pat) - {("data",)})
AVEC_PATIENT = sorted(set(FICHE) | set(DEMANDES) | set(EMBARQUE))
AVEC_TEXTE_LIBRE = sorted(n for n, (_, libres, _) in ANALYSES.items() if libres)


def _fonction(nom):
    (fn,) = [f for f in FONCTIONS if f["name"] == nom]
    return fn


def _servi(nom):
    fn = _fonction(nom)
    sortie = serve.result(fn, [copy.deepcopy(ANALYSES[nom][0])])
    items = (fn.get("output") or {}).get("items")
    return sortie, (tuple(items.split(".")) if items else ())


def _objets(valeur, chemin):
    """Les objets au bout de `chemin`, à travers les listes, comme `output.strip`."""
    if isinstance(valeur, list):
        for v in valeur:
            yield from _objets(v, chemin)
        return
    if not chemin:
        yield valeur
        return
    if isinstance(valeur, dict) and chemin[0] in valeur:
        yield from _objets(valeur[chemin[0]], chemin[1:])


def _sous(sortie, items, chemin):
    """Les objets du chemin d'une réponse brute, dans ce que l'agent reçoit."""
    if items:
        assert chemin[:len(items)] == items, chemin
        return _objets(sortie["items"], chemin[len(items):])
    return _objets(sortie, chemin)


def test_chaque_fonction_decrite_est_dans_l_extrait():
    absentes = [fn["name"] for fn in FONCTIONS if _operation(fn) is None]
    assert not absentes, f"à extraire du schéma public : {absentes}"


def test_l_extrait_est_celui_des_fonctions_decrites():
    """Ni plus ni moins que les opérations décrites et les schémas qu'elles atteignent :
    la CI hebdomadaire le reconstruit pareil depuis le schéma public vivant."""
    assert nextmotion_extrait.extrait(SPEC, FONCTIONS) == SPEC


def test_le_patient_de_l_extrait_a_les_champs_du_test():
    assert set(SCHEMAS[PATIENT]["properties"]) == CHAMPS_DU_PATIENT


def test_les_fonctions_qui_portent_un_patient_sont_deduites():
    """Garde de la déduction elle-même : une analyse vide ne prouverait rien."""
    assert {"get_patient", "list_patients", "convert_lead_to_patient"} <= set(FICHE)
    assert {"get_quote", "pay_invoice", "create_credit_note", "list_payments",
            "list_appointments", "update_appointment", "list_calendar_journeys"} <= set(EMBARQUE)
    assert DEMANDES == ["get_appointment_request", "list_appointment_requests"]
    assert {"get_appointment", "list_calendar_journeys", "get_quote", "get_invoice",
            "get_payment", "create_credit_note", "get_lead"} <= set(AVEC_TEXTE_LIBRE)
    assert not {"list_calendar_absences", "get_calendar_opening_hour",
                "list_treatment_pricings"} & set(AVEC_TEXTE_LIBRE)


@pytest.mark.parametrize("nom", FICHE)
def test_la_fiche_d_un_patient_ne_sert_ni_commentaires_ni_photos_ni_position(nom):
    sortie, items = _servi(nom)
    servis = list(_sous(sortie, items, ("data",)))
    assert servis
    for patient in servis:
        assert set(patient) == CHAMPS_DU_PATIENT - JAMAIS


@pytest.mark.parametrize("nom", EMBARQUE)
def test_un_patient_embarque_ne_garde_que_son_id_et_son_nom(nom):
    sortie, items = _servi(nom)
    for chemin in set(ANALYSES[nom][2]) - {("data",)}:
        servis = list(_sous(sortie, items, chemin))
        assert servis, chemin
        for patient in servis:
            assert set(patient) == GARDE_EMBARQUE, chemin


@pytest.mark.parametrize("nom", DEMANDES)
def test_une_demande_de_rendez_vous_ne_sert_ni_coordonnees_ni_prepaiement(nom):
    sortie, items = _servi(nom)
    servies = list(_sous(sortie, items, ("data",)))
    assert servies
    for demande in servies:
        assert set(demande) == set(SCHEMAS[DEMANDE]["properties"]) - JAMAIS_DEMANDE
        assert not {"photograph", "preview_photograph"} & set(demande["doctor"])


def _patients_bruts(nom):
    """Une réponse construite et ses patients, à modifier sur place."""
    reponse = copy.deepcopy(ANALYSES[nom][0])
    return reponse, [p for chemin in ANALYSES[nom][2] for p in _objets(reponse, chemin)]


@pytest.mark.parametrize("nom", AVEC_PATIENT)
def test_un_champ_ajoute_au_patient_par_l_editeur_ne_sort_pas(nom):
    reponse, patients = _patients_bruts(nom)
    assert patients
    for patient in patients:
        patient["champ_neuf"] = "valeur-neuve"
    assert "valeur-neuve" not in json.dumps(serve.result(_fonction(nom), [reponse]))


@pytest.mark.parametrize("nom", AVEC_PATIENT)
def test_un_patient_renomme_par_l_editeur_fait_echouer_l_appel(nom):
    """Sous un autre nom, il sortirait entier : l'appel échoue, sans dire la valeur."""
    reponse = copy.deepcopy(ANALYSES[nom][0])
    (chemin,) = ANALYSES[nom][2]
    for porteur in list(_objets(reponse, chemin[:-1])):
        porteur["renomme"] = porteur.pop(chemin[-1])
    with pytest.raises(serve.ServeError, match=serve.KEEP_PATH_MISSING) as refus:
        serve.result(_fonction(nom), [reponse])
    assert "v-" not in str(refus.value)


def _sans_forme(nom):
    """Les champs de la réponse dont le schéma ne dit pas la forme (`{"readOnly": true}`)."""
    trouves = []
    _construit(_reponse(_operation(_fonction(nom))), trouves=trouves)
    return {chemin for chemin, porteur, _ in trouves
            if porteur in SCHEMAS
            and not set(SCHEMAS[porteur]["properties"][chemin[-1]]) - {"readOnly", "description"}}


def _marque(valeur):
    """Ajoute un champ inconnu à chaque objet, à toute profondeur."""
    if isinstance(valeur, list):
        for element in valeur:
            _marque(element)
    if isinstance(valeur, dict):
        for sous in list(valeur.values()):
            _marque(sous)
        valeur["champ_neuf"] = "valeur-neuve"


@pytest.mark.parametrize("nom", AVEC_PATIENT)
def test_un_champ_ajoute_ne_sort_a_aucune_profondeur(nom):
    """Chaque objet d'une réponse qui porte un patient est borné : un document de vente et ses
    lignes, un rendez-vous, son événement et ses praticiens, un parcours et ses étapes…"""
    reponse = copy.deepcopy(ANALYSES[nom][0])
    _marque(reponse["data"])
    assert "valeur-neuve" not in json.dumps(serve.result(_fonction(nom), [reponse]))


@pytest.mark.parametrize("nom", AVEC_PATIENT)
def test_une_valeur_sans_forme_dite_ne_sort_pas(nom):
    """Une liste blanche ne peut pas borner une valeur dont le schéma ne dit rien."""
    sortie, items = _servi(nom)
    for chemin in _sans_forme(nom):
        assert not any(chemin[-1] in o for o in _sous(sortie, items, chemin[:-1])
                       if isinstance(o, dict)), chemin


def test_les_valeurs_sans_forme_dite_sont_deduites():
    assert ("data", "completed_steps") in _sans_forme("list_calendar_journeys")
    assert ("data", "subpayment") in _sans_forme("get_payment")


@pytest.mark.parametrize("nom", ["list_appointments", "get_appointment", "update_appointment",
                                 "list_calendar_journeys", "create_credit_note",
                                 "list_appointment_requests", "get_appointment_request"])
def test_aucune_photographie_d_un_praticien_ne_sort(nom):
    assert "photograph" in json.dumps(ANALYSES[nom][0])
    assert "photograph" not in json.dumps(_servi(nom)[0])


def test_un_patient_nul_reste_nul():
    """L'avoir d'une facture sans patient : le schéma l'admet (`nullable`)."""
    reponse = copy.deepcopy(ANALYSES["create_credit_note"][0])
    reponse["data"]["patient"] = None
    assert serve.result(_fonction("create_credit_note"), [reponse])["data"]["patient"] is None


@pytest.mark.parametrize("nom", AVEC_TEXTE_LIBRE)
def test_aucun_texte_libre_sur_un_patient_ne_sort(nom):
    sortie, items = _servi(nom)
    restes = sorted(".".join(chemin) for chemin in ANALYSES[nom][1]
                    if any(chemin[-1] in o for o in _sous(sortie, items, chemin[:-1])
                           if isinstance(o, dict)))
    assert not restes, restes


def _cles_d_entree(schema):
    for cle, sous in (schema.get("properties") or {}).items():
        yield cle
        yield from _cles_d_entree(sous)
    if isinstance(schema.get("items"), dict):
        yield from _cles_d_entree(schema["items"])


def _cles_du_corps(corps):
    if isinstance(corps, dict):
        for cle, valeur in corps.items():
            yield cle
            yield from _cles_du_corps(valeur)


@pytest.mark.parametrize("nom", sorted(set(AVEC_TEXTE_LIBRE) | set(FICHE) | set(EMBARQUE)))
def test_aucun_texte_libre_sur_un_patient_n_entre(nom):
    """Une fonction dont la réponse porte un texte libre lié à un patient n'accepte, en
    argument comme dans le corps envoyé, aucun champ de ce nom, à aucune profondeur."""
    fn = _fonction(nom)
    interdits = {chemin[-1] for chemin in ANALYSES[nom][1]} | {"doctor_comments"}
    entree = set(_cles_d_entree(fn["input"]))
    corps = set(_cles_du_corps(fn["call"].get("body") or {}))
    assert not interdits & entree
    assert not interdits & corps


def test_aucune_fonction_n_envoie_de_message_au_patient():
    """L'envoi d'un e-mail, SMS ou WhatsApp (`communication_records`) n'est pas décrit."""
    envois = [fn["name"] for fn in FONCTIONS
              if fn["call"]["method"] == "POST" and "communication_records" in fn["call"]["path"]]
    assert not envois


def test_aucune_fonction_n_ecrit_le_contenu_d_un_message_au_patient():
    """Les modèles de messages se lisent sans s'écrire ; la configuration après soin d'un
    type de soin n'écrit que le délai de perte de l'affaire, pas les e-mails au patient."""
    noms = {fn["name"] for fn in FONCTIONS}
    assert not {fn["name"] for fn in FONCTIONS
                if "/communication_templates/" in fn["call"]["path"]
                and fn["call"]["method"] != "GET"}
    assert {"list_communication_templates", "get_communication_template",
            "list_communication_template_placeholders"} <= noms
    fn = _fonction("update_post_treatment_config")
    assert set(fn["input"]["properties"]) == {"treatment_type_id", "deal_lost_after_seconds"}
    assert set(fn["call"]["body"]) == {"deal_lost_after_seconds"}


def test_les_messages_d_un_evenement_sont_tous_dans_la_liste():
    """Un texte de message ajouté à l'événement par l'éditeur s'ajoute ici et au retrait."""
    champs = set(SCHEMAS[EVENEMENT]["properties"])
    assert {c for c in champs if c.endswith(("_sms", "_msg", "_email"))} == MESSAGES


def test_un_avoir_ne_detaille_pas_ses_lignes_par_sous_tarif():
    """`subamount` exige un `details` libre que l'on ne laisse pas entrer : il n'est pas offert."""
    fn = _fonction("create_credit_note")
    assert "subamount" not in set(_cles_d_entree(fn["input"]))


def test_aucune_reponse_au_questionnaire_d_un_document_n_entre():
    """`autocomplete` porte les réponses au questionnaire du document d'un devis, d'une
    facture, d'un paiement ou d'un avoir ; une réponse peut être du texte libre."""
    for fn in FONCTIONS:
        assert "autocomplete" not in set(_cles_d_entree(fn["input"])), fn["name"]
        assert "autocomplete" not in set(_cles_du_corps(fn["call"].get("body") or {})), fn["name"]


def test_un_appel_s_enregistre_sans_texte_libre():
    fn = _fonction("create_call")
    libres = {"notes", "summary", "transcript", "transcript_insights", "recording_url"}
    assert not libres & set(fn["input"]["properties"])
    assert not libres & set((fn["call"].get("body") or {}))


def test_aucune_notification_de_rendez_vous_ne_part():
    """Jamais de notification au patient depuis la description : les deux drapeaux de
    l'API (vrais par défaut) partent toujours faux, et aucun appelant ne peut les poser."""
    fn = _fonction("update_appointment")
    drapeaux = {"send_appointment_modified_email", "send_appointment_modified_sms"}
    assert not drapeaux & set(fn["input"]["properties"])
    assert not drapeaux & set(fn["call"].get("body") or {})
    assert fn["call"]["constants"]["body"] == dict.fromkeys(sorted(drapeaux), False)
    # Aucun autre drapeau d'envoi (`send_*` booléen) n'est offert à l'appelant.
    for f in descriptions.load("nextmotion")["functions"]:
        props = f["input"]["properties"]
        assert not {d for d, sch in props.items()
                    if d.startswith("send_") and sch.get("type") == "boolean"}, f["name"]


def test_aucun_modele_de_document_ne_s_ecrit():
    """Les modèles de documents sont en lecture seule, quel que soit leur type : aucune
    fonction n'écrit, ne duplique ni ne supprime sous `/document_templates`, et leurs
    lectures restent."""
    fonctions = descriptions.load("nextmotion")["functions"]
    ecritures = [f["name"] for f in fonctions
                 if "/document_templates" in f["call"]["path"]
                 and f["call"]["method"] != "GET"]
    assert ecritures == []
    lectures = {f["name"] for f in fonctions if "/document_templates" in f["call"]["path"]}
    assert lectures == {"list_document_templates", "get_document_template",
                        "list_document_template_placeholders"}


def test_aucun_modele_de_questionnaire_ne_s_ecrit():
    """Les modèles de questionnaires (notes, consentements au traitement) sont en lecture
    seule, comme les modèles de documents ; leurs lectures restent."""
    fonctions = descriptions.load("nextmotion")["functions"]
    touchent = [f for f in fonctions if "/survey_forms" in f["call"]["path"]]
    assert [f["name"] for f in touchent if f["call"]["method"] != "GET"] == []
    assert {f["name"] for f in touchent} == {"list_survey_forms", "get_survey_form",
                                             "list_survey_form_placeholders"}


def test_aucun_webhook_ne_se_cree_ni_ne_se_modifie():
    """Un webhook enverrait les événements de la clinique vers une adresse libre : sous
    /webhooks, seules la lecture et la suppression restent."""
    fonctions = descriptions.load("nextmotion")["functions"]
    touchent = [f for f in fonctions if "/webhooks" in f["call"]["path"]]
    assert {f["call"]["method"] for f in touchent} <= {"GET", "DELETE"}
    assert {f["name"] for f in touchent} == {"list_webhooks", "get_webhook",
                                             "delete_webhook"}


def test_aucun_modele_ne_s_ecrit():
    """Modèles de messages, de documents et de questionnaires : lecture seule."""
    for f in descriptions.load("nextmotion")["functions"]:
        if any(m in f["call"]["path"] for m in ("/communication_templates",
                                                 "/document_templates", "/survey_forms")):
            assert f["call"]["method"] == "GET", f["name"]


def test_aucun_consentement_de_contact_n_entre():
    """Un consentement vient du patient : aucune fonction ne pose ceux de contact."""
    for f in descriptions.load("nextmotion")["functions"]:
        envoye = json.dumps([f["input"], f["call"].get("body") or {}])
        assert "contact_consent" not in envoye, f["name"]


def test_un_rendez_vous_ne_se_deplace_ni_ne_se_supprime():
    """On ne sait pas si Nextmotion prévient le patient d'un déplacement, d'une suppression
    ou d'une demande de rendez-vous créée : ces gestes se font dans Nextmotion."""
    fonctions = descriptions.load("nextmotion")["functions"]
    noms = {f["name"] for f in fonctions}
    assert not noms & {"reschedule_appointment", "delete_appointment",
                       "create_appointment_request"}
    for f in fonctions:
        chemin, verbe = f["call"]["path"], f["call"]["method"]
        if "/calendar_appointments" in chemin:
            assert verbe in ("GET", "PUT"), f["name"]
            assert "reschedule" not in chemin, f["name"]
        if "appointment_request" in chemin:
            assert verbe == "GET", f["name"]


def test_un_rendez_vous_ne_s_annule_pas_par_son_statut():
    """Annuler ou marquer absent se fait dans Nextmotion : ces statuts ne sont pas
    offerts, ni le statut propre à la clinique."""
    fn = _fonction("update_appointment")
    props = fn["input"]["properties"]
    refuses = {"canceled_last_minute", "absent", "suspended", "deleted", "confirmed",
               "waiting_for_confirmation"}
    assert not refuses & set(props["status"]["enum"])
    assert not refuses & set(props["statuses"]["items"]["enum"])
    assert "late" in props["statuses"]["items"]["enum"]
    assert "custom_status" not in props and "custom_status" not in fn["call"]["body"]
