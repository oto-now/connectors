"""Le dossier du patient Nextmotion — verrouille ce qui en sort.

Mocke `requests.Session.request`, sans réseau ni clé réelle. Cible ce qui pourrait
dériver en silence : chaque lecture est une liste blanche (un champ ajouté par
Nextmotion ne sort pas), aucun fichier ne sort autrement qu'en métadonnées (ni URL,
ni `data:` en ligne), chaque enregistrement nomme son patient par id, et aucune de
ces lectures n'est décrite dans le YAML (une fonction décrite est servie telle
quelle par tout hôte).
"""
import json
import pathlib

import pytest
import yaml

from oto.tools.nextmotion import NextmotionClient, patients_served
from oto.tools.nextmotion import records

BASE = "https://api.nextmotion.net/open_api"
A = "00000000-0000-4000-8000-00000000000a"
B = "00000000-0000-4000-8000-00000000000b"
P = "00000000-0000-4000-8000-0000000000ff"
URL = "https://media.example.test/secret.jpg?sig=x"
INLINE = "data:image/png;base64,iVBORw0KGgo="
FILE = {"id": A, "width": 10, "height": 10, "file_uti": "public.jpeg", "file_size": 42,
        "media_file": URL}
STAFF = {"id": B, "first_name": "Ana", "last_name": "Lune", "email": "ana@example.test",
         "photograph": FILE}

_RECORDS = ("list_visits", "get_visit", "list_consultations", "get_consultation",
            "list_patient_treatments", "list_prescriptions", "get_prescription",
            "get_medical_history", "list_consent_signatures", "list_media_records",
            "list_patient_documents")


class _Resp:
    def __init__(self, payload):
        self.status_code = 200
        self._payload = payload
        self.headers = {"Content-Type": "application/json"}
        self.content = json.dumps(payload).encode()
        self.text = self.content.decode()

    def json(self):
        return self._payload


class _Calls(list):
    pass


@pytest.fixture
def api(monkeypatch):
    seen = _Calls()
    seen.queue = []

    def _request(self, method, url, **kwargs):
        seen.append({"method": method, "url": url, **kwargs})
        return seen.queue.pop(0) if seen.queue else _Resp({"count": 0, "data": []})

    monkeypatch.setattr("requests.Session.request", _request)
    return seen


@pytest.fixture
def client():
    return NextmotionClient(api_key="nm-test")


def _leaks(out):
    text = json.dumps(out)
    return [m for m in ("media_file", URL, "data:", "email", "photograph", "NOUVEAU")
            if m in text]


@pytest.mark.parametrize("fn,args,kwargs,path,params", [
    ("list_visits", (A,), {"patient_id": P, "visit_date": "2026-11-02"},
     f"/v4/clinics/{A}/visits", {"limit": 50, "offset": 0, "patient": P,
                                 "visit_date": "2026-11-02"}),
    ("list_consultations", (A,), {"patient_id": P}, f"/v4/clinics/{A}/consultations",
     {"limit": 50, "offset": 0, "patient": P}),
    ("list_patient_treatments", (P,), {"consultation_id": B},
     f"/v4/patients/{P}/treatments", {"limit": 50, "offset": 0, "consultation": B}),
    ("list_prescriptions", (P,), {}, f"/v4/patients/{P}/prescriptions",
     {"limit": 50, "offset": 0}),
    ("list_consent_signatures", (A,), {"consent_form_id": B,
                                       "modified_since": "2026-11-01T00:00:00Z"},
     f"/v4/clinics/{A}/document_signature_requests",
     {"limit": 50, "offset": 0, "document_type": "consent_form", "document_id": B,
      "modified_time__gte": "2026-11-01T00:00:00Z"}),
    ("list_media_records", (P,), {}, f"/v4/patients/{P}/media_records",
     {"limit": 50, "offset": 0}),
    ("list_patient_documents", (P,), {}, f"/v4/patients/{P}/patient_documents",
     {"limit": 50, "offset": 0}),
])
def test_list_paths_and_filters(api, client, fn, args, kwargs, path, params):
    out = getattr(client, fn)(*args, **kwargs)
    assert api[0]["method"] == "GET"
    assert api[0]["url"] == f"{BASE}{path}"
    assert api[0]["params"] == params
    assert out == {"count": 0, "data": []}


@pytest.mark.parametrize("fn,path", [
    ("get_visit", "/v4/visits/{}"), ("get_consultation", "/v4/consultations/{}"),
    ("get_prescription", "/v4/prescriptions/{}"),
])
def test_detail_paths(api, client, fn, path):
    api.queue.append(_Resp({"data": {"id": A, "patient": P}}))
    getattr(client, fn)(A)
    assert api[0]["url"] == f"{BASE}{path.format(A)}"


@pytest.mark.parametrize("fn", _RECORDS)
def test_an_id_that_is_not_a_uuid_is_refused_before_any_call(api, client, fn):
    with pytest.raises(ValueError):
        getattr(client, fn)("../patients")
    assert api == []


_VISIT = {
    "id": A, "created_time": "t0", "modified_time": "t1", "color": "ff0000ff",
    "visit_type": {"id": B, "subject": "Bilan", "price": "90.00", "category": {"id": A}},
    "sub_visit_type": None, "subject": "Suivi", "visit_time": "t2", "visit_end_time": "t3",
    "patient": {"id": P, "first_name": "X", "email": "x@example.test", "photograph": FILE},
    "note": f"<p>Ok</p><img src=\"{INLINE}\">", "preview_text_note": "Ok",
    "text_note": "Ok", "document": FILE, "audio": FILE, "audio_transcript": "Bonjour.",
    "primary_classification": "treatment_session", "secondary_classification": None,
    "quickfill_fields_tmpl": {"h": {"val": "Note"}, "q": [
        {"id": "q1", "val": "Zone", "type": 1, "extra": "NOUVEAU"},
        {"id": "q2", "val": "Croquis", "type": 6},
        {"id": "q3", "val": "Choix", "type": 3, "boxes": [{"id": "b1", "val": "A",
                                                           "img": "NOUVEAU"}]}]},
    "quickfill_fields": {"a": [{"q_id": "q1", "val": "Front"},
                               {"q_id": "q2", "val": INLINE},
                               {"q_id": "q3", "val": "b1"}]},
    "new_field": "NOUVEAU",
}


def test_visit_keeps_its_allow_list_and_nothing_else(api, client):
    api.queue.append(_Resp({"data": _VISIT}))
    out = client.get_visit(A)["data"]
    assert out == {
        "id": A, "created_time": "t0", "modified_time": "t1", "visit_time": "t2",
        "visit_end_time": "t3", "primary_classification": "treatment_session",
        "secondary_classification": None, "subject": "Suivi",
        "note": f"<p>Ok</p><img src=\"{records.INLINE_FILE_OMITTED}\">",
        "text_note": "Ok", "audio_transcript": "Bonjour.", "patient": P,
        "visit_type": {"id": B, "subject": "Bilan"}, "sub_visit_type": None,
        "quickfill_answers": [{"q_id": "q1", "val": "Front"},
                              {"q_id": "q2", "val": None, "omitted": "inline_file"},
                              {"q_id": "q3", "val": "b1"}],
        "quickfill_questions": {"header": "Note", "questions": [
            {"id": "q1", "type": 1, "val": "Zone"}, {"id": "q2", "type": 6, "val": "Croquis"},
            {"id": "q3", "type": 3, "val": "Choix", "boxes": [{"id": "b1", "val": "A"}]}]},
        "audio": {"id": A, "file_uti": "public.jpeg", "file_size": 42},
        "document": {"id": A, "file_uti": "public.jpeg", "file_size": 42},
    }
    assert _leaks(out) == []


def test_treatment_names_the_patient_asked_for_and_reduces_staff(api, client):
    api.queue.append(_Resp({"count": 1, "next": None, "previous": None, "data": [{
        "id": A, "consultation": B, "notes": "Rien", "zone": "Front", "text": "",
        "is_copilot_ai": True, "provider": STAFF, "assistant": None, "secretary": None,
        "pricing": "90.00", "consent_form": B, "new_field": "NOUVEAU"}]}))
    row = client.list_patient_treatments(P)["data"][0]
    assert row["patient"] == P
    assert row["is_copilot_ai"] is True and row["notes"] == "Rien"
    assert row["provider"] == {"id": B, "first_name": "Ana", "last_name": "Lune"}
    assert "pricing" not in row and _leaks(row) == []


def test_prescription_keeps_its_text_and_its_pdf_as_metadata(api, client):
    api.queue.append(_Resp({"data": {"id": A, "patient": {"id": P}, "title": "Ordonnance",
                                     "content": "Crème", "document": FILE}}))
    out = client.get_prescription(A)["data"]
    assert out["content"] == "Crème" and out["patient"] == P
    assert out["document"] == {"id": A, "file_uti": "public.jpeg", "file_size": 42}
    assert _leaks(out) == []


def test_medical_history_drops_an_inline_drawing(api, client):
    api.queue.append(_Resp({"data": {
        "medical_history": {"a": [{"q_id": "q1", "val": True},
                                  {"q_id": "q6", "val": INLINE}]},
        "medical_history_tmpl": {"q": [{"id": "q1", "val": "Allergie", "type": 2,
                                        "y": "Oui", "n": "Non"}]}}}))
    out = client.get_medical_history(P)
    assert out == {"data": {"patient": P, "answers": [
        {"q_id": "q1", "val": True}, {"q_id": "q6", "val": None, "omitted": "inline_file"}],
        "questions": {"header": None, "questions": [
            {"id": "q1", "type": 2, "val": "Allergie", "y": "Oui", "n": "Non"}]}}}
    assert patients_served(out) == [P]


def test_consent_signature_keeps_its_state_and_dates(api, client):
    row = {"id": A, "patient": {"id": P, "email": "x@example.test"},
           "document_type": "consent_form", "document_id": B, "status": "signed",
           "sent_time": "t0", "signed_time": "t1", "expiry_time": None,
           "cancelled_time": None, "created_time": "t0", "modified_time": "t1"}
    api.queue.append(_Resp({"count": 1, "data": [row]}))
    out = client.list_consent_signatures(A)["data"][0]
    assert out == {**{k: v for k, v in row.items() if k != "patient"}, "patient": P}


def test_media_record_is_counted_never_shown(api, client):
    api.queue.append(_Resp({"count": 1, "data": [{
        "id": A, "created_time": "t0", "modified_time": "t1", "kind": 1,
        "name": "Avant", "consultation": {"id": B, "name": "X", "patient": P},
        "patient": {"id": P}, "preview_image": FILE,
        "media_assets": [{"id": A, "media_type": 0, "image": FILE, "preview": FILE},
                         {"id": B, "media_type": 1, "video": FILE}]}]}))
    out = client.list_media_records(P)["data"][0]
    assert out == {"id": A, "created_time": "t0", "modified_time": "t1", "kind": 1,
                   "consultation": B, "patient": P, "asset_count": 2, "asset_types": [0, 1]}


def test_patient_document_is_metadata_only(api, client):
    api.queue.append(_Resp({"count": 1, "data": [{"id": A, "name": "Consentement.pdf",
                                                  "document": FILE}]}))
    out = client.list_patient_documents(P)["data"][0]
    assert out["patient"] == P and out["document"]["file_size"] == 42
    assert _leaks(out) == []


def test_a_record_without_a_patient_is_refused(api, client):
    api.queue.append(_Resp({"data": {"id": A, "patient": None}}))
    with pytest.raises(ValueError, match="names no patient"):
        client.get_consultation(A)


@pytest.mark.parametrize("answer", [{}, {"data": None}, {"data": "x"}, {"data": ["x"]}])
def test_an_unexpected_list_answer_is_refused(api, client, answer):
    api.queue.append(_Resp(answer))
    with pytest.raises(ValueError):
        client.list_consultations(A)


def test_patients_served_are_distinct_in_order():
    answer = {"data": [{"patient": B}, {"patient": A}, {"patient": B}]}
    assert patients_served(answer) == [B, A]
    with pytest.raises(ValueError):
        patients_served({"data": [{"id": A}]})


def test_no_read_of_the_patient_file_is_described():
    """Une fonction décrite est servie telle quelle par tout hôte : le dossier n'y est pas."""
    path = pathlib.Path(__file__).resolve().parents[1] / "connectors/nextmotion/connector.yaml"
    described = {f["name"] for f in yaml.safe_load(path.read_text())["functions"]}
    assert not described & set(_RECORDS)


# --- durcissement : scalaires seuls, références par id, fichiers et liens neutralisés ----

LINK = "https://cdn.example.test/scan.jpg?X-Amz-Signature=abc"


@pytest.mark.parametrize("inline", [
    "DATA:image/png;base64,iVBORw0KGgo=",
    "data : image/png ; base64 , iVBORw0KGgo=",
    "data:image/png;base64,iVBORw0K\nGgoAAAA\r\nNSUhE",
])
def test_an_inline_file_is_found_whatever_its_case_blanks_or_line_breaks(inline):
    out = records.text(f"<p>Avant</p><img src=\"{inline}\"> après")
    assert out == f"<p>Avant</p><img src=\"{records.INLINE_FILE_OMITTED}\"> après"
    assert records.answers({"a": [{"q_id": "q", "val": inline}]}) == [
        {"q_id": "q", "val": None, "omitted": "inline_file"}]


def test_a_plain_text_mentioning_data_is_kept():
    note = "Patient data: allergies, pénicilline."
    assert records.text(note) == note


@pytest.mark.parametrize("html", [
    f'<img src="{LINK}">', f"<img SRC = '{LINK}'>", f"<a href={LINK}>scan</a>",
    f'<img srcset="{LINK} 2x">', f'<img data-src="{LINK}">',
    f'<div style="background: url({LINK})">', f'<img src="//cdn.example.test/x.jpg?sig=1">',
])
def test_a_web_link_in_a_note_never_leaves(html):
    out = records.text(html)
    assert "example.test" not in out and records.LINK_OMITTED in out


@pytest.mark.parametrize("value", [{"x": 1}, ["x"], {"id": A}])
def test_a_text_or_an_answer_that_is_not_a_scalar_is_refused(value):
    with pytest.raises(ValueError, match="scalar"):
        records.text(value)
    with pytest.raises(ValueError, match="scalar"):
        records.answers({"a": [{"q_id": "q", "val": value if isinstance(value, dict)
                                else [value]}]})


def test_a_reference_is_kept_as_its_id_and_nothing_else(api, client):
    api.queue.append(_Resp({"count": 1, "data": [{
        "id": A, "consultation": {"id": B, "name": "NOUVEAU"},
        "consent_form": {"id": B, "file": FILE}, "treatment_type": B,
        "treatment_pricing": {"id": A, "price": "NOUVEAU"}, "quote": None,
        "invoice": {"id": A, "url": URL}}]}))
    row = client.list_patient_treatments(P)["data"][0]
    assert (row["consultation"], row["consent_form"], row["treatment_type"],
            row["treatment_pricing"], row["quote"], row["invoice"]) == (B, B, B, A, None, A)
    assert _leaks(row) == []


@pytest.mark.parametrize("field,value", [
    ("consent_form", [B]), ("invoice", {"id": {"url": URL}}), ("notes", {"html": URL}),
    ("provider", ["x"]),
])
def test_an_object_or_a_list_where_a_scalar_is_expected_is_refused(api, client, field, value):
    api.queue.append(_Resp({"count": 1, "data": [{"id": A, field: value}]}))
    with pytest.raises(ValueError):
        client.list_patient_treatments(P)


@pytest.mark.parametrize("field,value", [
    ("primary_classification", {"x": URL}), ("document_id", [B])])
def test_a_visit_or_a_signature_refuses_an_unexpected_object(api, client, field, value):
    api.queue.append(_Resp({"data": {**_VISIT, field: value}}))
    if field == "document_id":
        api.queue[-1] = _Resp({"count": 1, "data": [{"id": A, "patient": P, field: value}]})
        with pytest.raises(ValueError):
            client.list_consent_signatures(A)
    else:
        with pytest.raises(ValueError):
            client.get_visit(A)


def test_a_questionnaire_passes_every_label_through_the_text_rules():
    out = records.questions({"h": {"val": f'<img src="{LINK}">'}, "q": [
        {"id": "q1", "type": 2, "val": f"<a href='{LINK}'>?</a>", "y": INLINE, "n": "Non",
         "boxes": [{"id": "b1", "val": f"<img src=\"{INLINE}\">"}]}]})
    texte = json.dumps(out)
    assert "example.test" not in texte and "data:" not in texte
    for bad in ({"h": None, "q": [{"id": "q1", "val": {"x": 1}}]},
                {"q": [{"id": "q1", "boxes": [{"id": "b", "val": ["x"]}]}]},
                {"q": [{"id": "q1", "boxes": "x"}]}, {"q": "x"}):
        with pytest.raises(ValueError):
            records.questions(bad)


def test_a_list_answer_names_no_upstream_page_url(api, client):
    api.queue.append(_Resp({"count": 3, "next": f"{BASE}/v4/x?offset=1",
                            "previous": None, "data": []}))
    assert client.list_prescriptions(P) == {"count": 3, "data": []}


# --- 1.3.2 : toute URL absolue, entités décodées, durée linéaire --------------------

@pytest.mark.parametrize("texte", [
    f'<div style="background:url(&quot;{LINK}&quot;)">',
    f'<img srcset="a.jpg 1x, {LINK} 2x">',
    f'<a href="#">{LINK}</a>', f"Voir {LINK} demain", f"![scan]({LINK})",
    "<img src=\"&#104;ttps://cdn.example.test/x.jpg?sig=1\">",
    "<img src=\"https:&#47;&#47;cdn.example.test/x.jpg\">",
    "lien https:\\\\cdn.example.test\\x.jpg", "&amp;#104;ttps://cdn.example.test/x",
    f'<meta http-equiv="refresh" content="0;url={LINK}">', f'<form action="{LINK}">',
    f'<object data="{LINK}">', "HTTPS://CDN.EXAMPLE.TEST/X",
])
def test_every_absolute_url_is_dropped_wherever_it_stands(texte):
    out = records.text(texte)
    assert "example.test" not in out.lower() and records.LINK_OMITTED in out


@pytest.mark.parametrize("texte", [
    "<img src=\"data:image/svg+xml;utf8,<svg xmlns='x'><text>SECRET</text></svg>\">",
    "data:image/svg+xml,<svg><text>SECRET</text></svg>",
    "<img src=\"data:image/png;base64,AAAA BBBB&#61;SECRET\">",
    "<img src='data:image/png;name=\"a b\";base64,SECRETAAAA'>",
    "<img src=\"d&#97;ta:image/png;base64,SECRET\">",
    "<img src=\"data&#58;image/png;base64,SECRET\">",
    "x DATA:IMAGE/PNG;BASE64,SECRET",
])
def test_an_inline_file_is_dropped_whole(texte):
    out = records.text(texte)
    assert "SECRET" not in out and records.INLINE_FILE_OMITTED in out


def test_entities_are_decoded_in_what_is_returned():
    assert records.text("Cr&egrave;me &amp; s&eacute;rum") == "Crème & sérum"


# --- 1.3.3 : un slash ou aucun après un schéma web, l'hôte nu qui est une URL -----

@pytest.mark.parametrize("texte", [
    "Voir https:/cdn.example.test/x.jpg", "Voir https:\\cdn.example.test\\x.jpg",
    "<img src=\"http:cdn.example.test/x.jpg\">", "HTTPS:/CDN.EXAMPLE.TEST/X",
    "Voir cdn.example.test/x.jpg?sig=1", "(media.example.test/secret.jpg)",
    "photo : media.example.test?sig=1", "www.example.test/x", "media.example.test:8443/x",
    "media.example.test#frag", "<a href=\"cdn.example.test/x\">ici</a>",
    "10.0.0.1/x", "scan.example.test/x", "bucket.s3.amazonaws.com/a.jpg",
    "dxyz.cloudfront.net/a.jpg", "example.com/photo.jpg", "example.fr/x",
    "example.test/x.jpg?X-Amz-Signature=1", "example.test/x&k=1", "example.test/x=1",
])
def test_a_link_without_two_slashes_is_dropped_too(texte):
    out = records.text(texte)
    assert "example.test" not in out.lower() and records.LINK_OMITTED in out


@pytest.mark.parametrize("texte", [
    "Bilan 1/2, 0.5 ml/kg, J+7/14, ratio 3:1, Dr. Martin/Dupont, T.A. 12/8",
    "Contact : clinique.example.test", "Écrire à jean@example.test", "Note : /zone 2",
    "Version 1.3.3/stable", "Dose 2.5mg/j", "e.g. voir plus bas",
    "5 mg.kg/j", "ac.hyaluronique/ml", "zone front.glabelle/pattes", "Botox 20U.glabelle/front",
    "cf.dossier/ordonnance", "phy.NaCl/0,9", "eau.thermale/spray", "http: voir",
    "https: voir le dossier", "example.test/x", "J1.J2.J3/suivi",
])
def test_ordinary_clinical_text_is_left_as_written(texte):
    assert records.text(texte) == texte


@pytest.mark.parametrize("texte", [
    "a-" * 40000, "data:" * 20000, "data:image/svg+xml," * 5000, "https://" * 10000,
    "//a." * 20000, "&#" * 40000, "base64," * 20000, "src=" * 20000,
    "data:,base64," * 10000, "a." * 40000, "ab." * 30000, "https:" * 15000,
    "a.bc/" * 20000, "a.b" * 30000, "x.y-" * 20000,
])
def test_a_long_hostile_text_is_reduced_in_linear_time(texte):
    import time
    t0 = time.perf_counter()
    records.text(texte)
    assert time.perf_counter() - t0 < 1.0


def test_picked_strings_go_through_the_text_rules(api, client):
    api.queue.append(_Resp({"count": 1, "data": [{
        "id": A, "patient": P, "status": f"signed {LINK}", "document_type": "consent_form"}]}))
    out = client.list_consent_signatures(A)["data"][0]
    assert "example.test" not in out["status"] and out["document_type"] == "consent_form"


def test_a_multiple_choice_answer_keeps_its_scalars():
    assert records.answers({"a": [{"q_id": "q", "val": ["b1", f"x {LINK}", 3]}]}) == [
        {"q_id": "q", "val": ["b1", f"x {records.LINK_OMITTED}", 3]}]
    with pytest.raises(ValueError):
        records.answers({"a": [{"q_id": "q", "val": [{"x": 1}]}]})


def test_a_count_that_is_not_a_scalar_is_refused(api, client):
    api.queue.append(_Resp({"count": {"x": URL}, "data": []}))
    with pytest.raises(ValueError):
        client.list_prescriptions(P)
