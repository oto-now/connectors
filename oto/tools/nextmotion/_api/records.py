"""Nextmotion — reads of a patient's file: visits, consultations, treatments,
prescriptions, medical history, consent signatures, and photos and documents as
metadata.

Never instantiated alone: composed into `NextmotionClient`, which provides the
transport. Every answer is cut down by `..records` before it is returned — the
caller cannot ask for a field the allow-list does not name — and carries each
record's patient as an id. Reads only: nothing here writes to a patient's file.

None of these reads is described in `connectors/nextmotion/connector.yaml`: a
described function is served as is by every host, and medical content needs the
host rules `..records` lists.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Optional

from .. import records
from .._http import _id, _opt_id


def _one(answer: Any, reduce: Callable[[Dict[str, Any]], Dict[str, Any]]) -> Dict[str, Any]:
    row = answer.get("data") if isinstance(answer, dict) else None
    if not isinstance(row, dict):
        raise ValueError("unexpected Nextmotion answer: no `data` object.")
    return {"data": reduce(row)}


def _many(answer: Any, reduce: Callable[[Dict[str, Any]], Dict[str, Any]]) -> Dict[str, Any]:
    rows = answer.get("data") if isinstance(answer, dict) else None
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise ValueError("unexpected Nextmotion answer: no `data` list of objects.")
    # `next` and `previous` are Nextmotion URLs: the caller pages by `limit`/`offset`.
    return {"count": records._scalar(answer.get("count"), "count"),
            "data": [reduce(r) for r in rows]}


class _RecordsMixin:

    # ---- visits ---------------------------------------------------------------

    def list_visits(self, clinic_id: str, *, patient_id: Optional[str] = None,
                    visit_date: Optional[str] = None, limit: int = 50,
                    offset: int = 0) -> Any:
        """GET /v4/clinics/{clinic_id}/visits — a clinic's visits, by patient or
        by day (`visit_date`, YYYY-MM-DD), reduced by `records.visit`."""
        return _many(self._list(f"/v4/clinics/{_id(clinic_id, 'clinic_id')}/visits",
                                limit, offset, patient=_opt_id(patient_id, "patient_id"),
                                visit_date=visit_date), records.visit)

    def get_visit(self, visit_id: str) -> Any:
        """GET /v4/visits/{visit_id}, reduced by `records.visit`."""
        return _one(self._get(f"/v4/visits/{_id(visit_id, 'visit_id')}"), records.visit)

    # ---- consultations and treatments ---------------------------------------

    def list_consultations(self, clinic_id: str, *, patient_id: Optional[str] = None,
                           limit: int = 50, offset: int = 0) -> Any:
        """GET /v4/clinics/{clinic_id}/consultations, by patient. The API's
        name search is not offered: a patient is named by id."""
        return _many(self._list(
            f"/v4/clinics/{_id(clinic_id, 'clinic_id')}/consultations", limit, offset,
            patient=_opt_id(patient_id, "patient_id")), records.consultation)

    def get_consultation(self, consultation_id: str) -> Any:
        """GET /v4/consultations/{consultation_id}."""
        return _one(self._get(
            f"/v4/consultations/{_id(consultation_id, 'consultation_id')}"),
            records.consultation)

    def list_patient_treatments(self, patient_id: str, *,
                                consultation_id: Optional[str] = None,
                                limit: int = 50, offset: int = 0) -> Any:
        """GET /v4/patients/{patient_id}/treatments — a patient's treatments,
        optionally of one consultation, reduced by `records.treatment`."""
        pid = _id(patient_id, "patient_id")
        return _many(self._list(
            f"/v4/patients/{pid}/treatments", limit, offset,
            consultation=_opt_id(consultation_id, "consultation_id")),
            lambda row: records.treatment(row, pid))

    # ---- prescriptions and medical history ----------------------------------

    def list_prescriptions(self, patient_id: str, *, limit: int = 50,
                           offset: int = 0) -> Any:
        """GET /v4/patients/{patient_id}/prescriptions; the PDF as metadata."""
        return _many(self._list(
            f"/v4/patients/{_id(patient_id, 'patient_id')}/prescriptions", limit, offset),
            records.prescription)

    def get_prescription(self, prescription_id: str) -> Any:
        """GET /v4/prescriptions/{prescription_id}; the PDF as metadata."""
        return _one(self._get(
            f"/v4/prescriptions/{_id(prescription_id, 'prescription_id')}"),
            records.prescription)

    def get_medical_history(self, patient_id: str) -> Any:
        """GET /v4/patients/{patient_id}/medical_history — the answers and the
        questions they answer; an inline drawing or photo answer is dropped."""
        pid = _id(patient_id, "patient_id")
        return _one(self._get(f"/v4/patients/{pid}/medical_history"),
                    lambda row: records.medical_history(row, pid))

    # ---- consent signatures ---------------------------------------------------

    def list_consent_signatures(self, clinic_id: str, *,
                                consent_form_id: Optional[str] = None,
                                modified_since: Optional[str] = None,
                                limit: int = 50, offset: int = 0) -> Any:
        """GET /v4/clinics/{clinic_id}/document_signature_requests, consent forms
        only — state and dates (sent, signed, cancelled, expiry). A treatment
        names its consent form (`consent_form`). `modified_since`: an ISO 8601
        date-time."""
        return _many(self._list(
            f"/v4/clinics/{_id(clinic_id, 'clinic_id')}/document_signature_requests",
            limit, offset, document_type="consent_form",
            document_id=_opt_id(consent_form_id, "consent_form_id"),
            modified_time__gte=modified_since), records.signature_request)

    # ---- photos and documents, as metadata -----------------------------------

    def list_media_records(self, patient_id: str, *, limit: int = 50,
                           offset: int = 0) -> Any:
        """GET /v4/patients/{patient_id}/media_records — kind, date and asset
        counts; never a name, a preview nor a URL."""
        pid = _id(patient_id, "patient_id")
        return _many(self._list(f"/v4/patients/{pid}/media_records", limit, offset),
                     lambda row: records.media_record(row, pid))

    def list_patient_documents(self, patient_id: str, *, limit: int = 50,
                               offset: int = 0) -> Any:
        """GET /v4/patients/{patient_id}/patient_documents — name, date and file
        metadata; never the file."""
        pid = _id(patient_id, "patient_id")
        return _many(self._list(f"/v4/patients/{pid}/patient_documents", limit, offset),
                     lambda row: records.patient_document(row, pid))
