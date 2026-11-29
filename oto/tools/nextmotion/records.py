"""Nextmotion — the content of a patient's file, cut down to an allow-list.

The calls live in `_api/records.py`; this module holds what they KEEP of each
answer, and nothing else. Every reducer copies the fields it names and drops the
rest: a field Nextmotion adds tomorrow never reaches the caller.

## What a caller receives

- Visits (clinical notes, BoltNote answers, the transcription of a recording),
  consultations, treatments (notes, zone, free text, whether the AI assistant
  wrote them), prescriptions (title and text), the medical-history answers, and
  the signature state of consent forms.
- Files — the recording of a visit, a prescription's PDF, a patient document,
  photos and videos — as METADATA only: id, type, size, date, counts. Never a
  URL (`media_file`), never a preview, never the bytes.
- An answer embedded inline in a questionnaire or a note (`data:` URI: a
  drawing, a photo, a signature) is dropped and replaced by a marker.
- The patient as an id only (`patient`), on every record, so that a host can
  name each patient it served. `patients_served` reads them back.

## What a host must add

This module decides what leaves Nextmotion; it does not decide who may read it.
Medical content calls for host rules this library cannot enforce: who may call,
a log of each patient read, nothing of the answer kept. That is why none of these
reads is a function of `connectors/nextmotion/connector.yaml`: a described
function is served as is by every host.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional

#: A file, as metadata: never `media_file` (the URL of the bytes).
FILE_FIELDS = ("id", "file_uti", "file_size")
#: A staff member (practitioner, assistant, secretary): id and name only.
STAFF_FIELDS = ("id", "first_name", "last_name")
#: A visit type or sub-type: id and label only.
TYPE_FIELDS = ("id", "subject")

VISIT_TEXT = ("subject", "note", "text_note", "audio_transcript")
VISIT_PLAIN = ("id", "created_time", "modified_time", "visit_time", "visit_end_time",
               "primary_classification", "secondary_classification")
CONSULTATION_FIELDS = ("id", "created_time", "modified_time", "name")
TREATMENT_PLAIN = ("id", "created_time", "modified_time", "consultation", "treatment_type",
                   "treatment_pricing", "quantity", "treatment_time", "quote", "invoice",
                   "consent_form", "is_copilot_ai")
TREATMENT_TEXT = ("notes", "zone", "text")
TREATMENT_STAFF = ("provider", "assistant", "secretary")
PRESCRIPTION_PLAIN = ("id", "created_time", "modified_time")
PRESCRIPTION_TEXT = ("title", "content")
SIGNATURE_FIELDS = ("id", "created_time", "modified_time", "document_type", "document_id",
                    "status", "expiry_time", "sent_time", "signed_time", "cancelled_time")
MEDIA_RECORD_FIELDS = ("id", "created_time", "modified_time", "kind")
PATIENT_DOCUMENT_FIELDS = ("id", "created_time", "modified_time", "name")
#: A question of a questionnaire template (BoltNote, medical history), by type:
#: its label, its yes/no labels, its boxes, its scale.
QUESTION_FIELDS = ("id", "type", "val", "y", "n", "min", "max")

#: What replaces an inline file found in a text or an answer.
INLINE_FILE_OMITTED = "[inline file omitted]"
_DATA_URI = re.compile(r"data:[A-Za-z0-9.+/-]*(;[A-Za-z0-9=.+-]+)*,[A-Za-z0-9+/=%._~-]*")


def _pick(row: Dict[str, Any], fields: Iterable[str]) -> Dict[str, Any]:
    return {k: row.get(k) for k in fields}


def _obj(value: Any, what: str) -> Optional[Dict[str, Any]]:
    if value is not None and not isinstance(value, dict):
        raise ValueError(f"unexpected Nextmotion {what}: an object or null.")
    return value


def _sub(value: Any, fields: Iterable[str], what: str) -> Optional[Dict[str, Any]]:
    obj = _obj(value, what)
    return None if obj is None else _pick(obj, fields)


def text(value: Any) -> Any:
    """A free text with every inline file (`data:` URI) replaced by a marker."""
    return _DATA_URI.sub(INLINE_FILE_OMITTED, value) if isinstance(value, str) else value


def file_meta(value: Any) -> Optional[Dict[str, Any]]:
    """A file reduced to `FILE_FIELDS`, or None when there is none."""
    return _sub(value, FILE_FIELDS, "file")


def answers(value: Any) -> List[Dict[str, Any]]:
    """Questionnaire answers `{a: [{q_id, val}]}` as `[{q_id, val}]`. An inline
    file answer (a drawing, a photo) keeps its question and loses its value:
    `{q_id, val: None, omitted: "inline_file"}`."""
    obj = _obj(value, "answers")
    rows = (obj or {}).get("a") or []
    if not isinstance(rows, list):
        raise ValueError("unexpected Nextmotion answers: `a` is not a list.")
    out = []
    for row in rows:
        val = row.get("val") if isinstance(row, dict) else None
        if isinstance(val, str) and val.startswith("data:"):
            out.append({"q_id": row.get("q_id"), "val": None, "omitted": "inline_file"})
        else:
            out.append({"q_id": row.get("q_id") if isinstance(row, dict) else None,
                        "val": text(val)})
    return out


def questions(value: Any) -> Optional[Dict[str, Any]]:
    """A questionnaire template `{h, q}` as `{header, questions}`: each question
    keeps `QUESTION_FIELDS` and its boxes as `{id, val}`."""
    obj = _obj(value, "questionnaire template")
    if obj is None:
        return None
    header = _obj(obj.get("h"), "questionnaire header")
    out = []
    for q in obj.get("q") or []:
        if not isinstance(q, dict):
            raise ValueError("unexpected Nextmotion question: not an object.")
        row = {k: q[k] for k in QUESTION_FIELDS if k in q}
        if "boxes" in q:
            row["boxes"] = [_pick(b, ("id", "val")) for b in q.get("boxes") or []]
        out.append(row)
    return {"header": None if header is None else header.get("val"), "questions": out}


def patient_id(row: Dict[str, Any], given: Optional[str] = None) -> str:
    """The patient of a record, as an id: the record's own (an object or an id),
    else the one the call was made for. A record without a patient is refused —
    a host must be able to name every patient it served."""
    value = row.get("patient")
    if isinstance(value, dict):
        value = value.get("id")
    value = value or given
    if not isinstance(value, str) or not value:
        raise ValueError(f"Nextmotion record {row.get('id')} names no patient.")
    return value


def visit(row: Dict[str, Any]) -> Dict[str, Any]:
    out = _pick(row, VISIT_PLAIN)
    out.update({k: text(row.get(k)) for k in VISIT_TEXT})
    out["patient"] = patient_id(row)
    out["visit_type"] = _sub(row.get("visit_type"), TYPE_FIELDS, "visit type")
    out["sub_visit_type"] = _sub(row.get("sub_visit_type"), TYPE_FIELDS, "sub visit type")
    out["quickfill_answers"] = answers(row.get("quickfill_fields"))
    out["quickfill_questions"] = questions(row.get("quickfill_fields_tmpl"))
    out["audio"] = file_meta(row.get("audio"))
    out["document"] = file_meta(row.get("document"))
    return out


def consultation(row: Dict[str, Any]) -> Dict[str, Any]:
    return {**_pick(row, CONSULTATION_FIELDS), "name": text(row.get("name")),
            "patient": patient_id(row)}


def treatment(row: Dict[str, Any], patient: str) -> Dict[str, Any]:
    """A treatment does not name its patient: the caller gives the one it asked for."""
    out = _pick(row, TREATMENT_PLAIN)
    out.update({k: text(row.get(k)) for k in TREATMENT_TEXT})
    out.update({k: _sub(row.get(k), STAFF_FIELDS, k) for k in TREATMENT_STAFF})
    out["patient"] = patient_id(row, patient)
    return out


def prescription(row: Dict[str, Any]) -> Dict[str, Any]:
    out = _pick(row, PRESCRIPTION_PLAIN)
    out.update({k: text(row.get(k)) for k in PRESCRIPTION_TEXT})
    out["patient"] = patient_id(row)
    out["document"] = file_meta(row.get("document"))
    return out


def signature_request(row: Dict[str, Any]) -> Dict[str, Any]:
    return {**_pick(row, SIGNATURE_FIELDS), "patient": patient_id(row)}


def media_record(row: Dict[str, Any], patient: str) -> Dict[str, Any]:
    """A photo or video record: its kind, date and how many assets of which type —
    never a name, a preview nor a URL."""
    assets = row.get("media_assets") or []
    if not isinstance(assets, list):
        raise ValueError("unexpected Nextmotion media record: `media_assets` is not a list.")
    consult = row.get("consultation")
    return {**_pick(row, MEDIA_RECORD_FIELDS),
            "consultation": consult.get("id") if isinstance(consult, dict) else consult,
            "patient": patient_id(row, patient),
            "asset_count": len(assets),
            "asset_types": [a.get("media_type") for a in assets if isinstance(a, dict)]}


def patient_document(row: Dict[str, Any], patient: str) -> Dict[str, Any]:
    return {**_pick(row, PATIENT_DOCUMENT_FIELDS), "name": text(row.get("name")),
            "patient": patient_id(row, patient),
            "document": file_meta(row.get("document"))}


def medical_history(row: Dict[str, Any], patient: str) -> Dict[str, Any]:
    return {"patient": patient,
            "answers": answers(row.get("medical_history")),
            "questions": questions(row.get("medical_history_tmpl"))}


def patients_served(answer: Any) -> List[str]:
    """The distinct patient ids of a reduced answer (`{data: {...}}` or
    `{data: [...]}`), in order of first appearance: what a host logs."""
    data = answer.get("data") if isinstance(answer, dict) else None
    rows = data if isinstance(data, list) else [data]
    seen: List[str] = []
    for row in rows:
        pid = row.get("patient") if isinstance(row, dict) else None
        if not isinstance(pid, str):
            raise ValueError("a reduced Nextmotion record has no patient id.")
        if pid not in seen:
            seen.append(pid)
    return seen
