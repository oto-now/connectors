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
- A text is returned with its HTML entities decoded. An inline file in it (`data:`
  URI: a drawing, a photo, a signature) is dropped and replaced by a marker, and so
  is every absolute URL, wherever it stands: a signed URL never leaves.
- Every value kept is a scalar (text, number, boolean, null). A reference to
  another record is its id; any other object or list where a scalar is expected
  is refused (`ValueError`), never passed on.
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

import html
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
#: What replaces an absolute URL found in a text.
LINK_OMITTED = "[link omitted]"

# Every pattern below is searched on the text with its HTML entities DECODED, and
# runs in linear time (bounded repetitions, anchored starts): a text of any length
# never stalls a read.

#: The start of an inline file: `data:` then a media type, a parameter or its comma —
#: never the word of a sentence ("data: allergies").
_DATA_START = re.compile(r"(?<![a-z0-9])data\s*:\s*(?=[a-z0-9.+-]{0,64}\s*/|[;,])",
                         re.IGNORECASE)
#: Where an inline file ends: a quote, a bracket, a tag sign, or the end of the text.
_DATA_STOP = re.compile(r"[\"'<>)]")
#: A base64 payload is swallowed whole, past a quoted parameter or blanks.
_BASE64_HEAD = re.compile(r"base64\s*,", re.IGNORECASE)
_BASE64_BODY = re.compile(r"[a-z0-9+/=%\s]*", re.IGNORECASE)
_HEAD_SPAN = 256
#: An inline SVG, XML or HTML document: swallowed up to its last closing tag.
_MARKUP_TYPE = re.compile(r"[a-z0-9.+-]{0,32}\s*/\s*[a-z0-9.+-]{0,32}(?:svg|xml|html)",
                          re.IGNORECASE)
_MARKUP_END = re.compile(r"<\s*/\s*(?:svg|xml|html)\s*>", re.IGNORECASE)
#: The start of an answer that IS an inline file.
_DATA_ANSWER = re.compile(r"\s*data\s*:", re.IGNORECASE)
#: An absolute URL, wherever it stands (attribute, CSS, markdown, bare text): a scheme
#: then two slashes or backslashes; a web scheme followed, with no blank, by one slash
#: or none (a browser still follows it); a protocol-relative `//host.tld`.
_URL = re.compile(
    r"(?<![a-z0-9+.-])[a-z][a-z0-9+.-]{0,15}\s*:\s*[/\\]{2}[^\s\"'<>]*"
    r"|(?<![a-z0-9+.-])(?:https?|ftps?|wss?)\s*:[/\\]?[^\s\"'<>/\\][^\s\"'<>]*"
    r"|(?<![\w:/\\])[/\\]{2}[a-z0-9-]{1,63}(?:\.[a-z0-9-]{1,63})+[^\s\"'<>]*",
    re.IGNORECASE)
#: A bare `host.tld` followed by a path, a query or a fragment: a CANDIDATE only. A note
#: typed fast glues words with a dot and a slash; `_is_bare_url` says which is a link.
_BARE_HOST = re.compile(
    r"(?<![\w@.:/\\-])((?:[a-z0-9-]{1,63}\.)+[a-z0-9-]{1,63})"
    r"((?::[0-9]{1,5})?[/\\?#][^\s\"'<>]*)",
    re.IGNORECASE)
#: Top-level domains common enough that `word.tld/...` is a link.
_COMMON_TLDS = frozenset({
    "com", "net", "org", "io", "fr", "eu", "co", "app", "dev", "info", "biz", "me", "ai",
    "cloud", "de", "uk", "us", "be", "ch", "es", "it", "nl", "ly", "gl", "gle"})
#: A label that names a storage or delivery host, whatever its top-level domain.
_STORAGE_LABELS = frozenset({
    "amazonaws", "cloudfront", "googleapis", "googleusercontent", "azureedge",
    "windows", "digitaloceanspaces", "backblazeb2", "wasabisys", "scw", "ovh",
    "cloudflarestorage", "akamaihd", "fastly", "imgix", "cloudinary"})
_DECODE_PASSES = 5


def _decoded(value: str) -> str:
    """The text with its HTML entities decoded, nested ones included (`&amp;#58;`)."""
    for _ in range(_DECODE_PASSES):
        plain = html.unescape(value)
        if plain == value:
            break
        value = plain
    return value


def _data_end(value: str, at: int) -> int:
    """Where the inline file whose header ends at `at` ends."""
    if _MARKUP_TYPE.match(value, at):
        last = None
        for last in _MARKUP_END.finditer(value, at):
            pass
        return last.end() if last else len(value)
    stop = _DATA_STOP.search(value, at)
    end = stop.start() if stop else len(value)
    head = _BASE64_HEAD.search(value, at, min(len(value), at + _HEAD_SPAN))
    if head is not None:
        end = max(end, _BASE64_BODY.match(value, head.end()).end())
    return end


def _without_inline_files(value: str) -> str:
    out, pos = [], 0
    while True:
        found = _DATA_START.search(value, pos)
        if found is None:
            out.append(value[pos:])
            return "".join(out)
        out += [value[pos:found.start()], INLINE_FILE_OMITTED]
        pos = _data_end(value, found.end())


_SCALARS = (str, int, float, bool, type(None))


def _scalar(value: Any, what: str) -> Any:
    if not isinstance(value, _SCALARS):
        raise ValueError(f"unexpected Nextmotion {what}: a scalar was expected.")
    return value


def _ref(value: Any, what: str) -> Any:
    """A scalar, or a referenced object reduced to its id."""
    if isinstance(value, dict):
        value = value.get("id")
        if not isinstance(value, (str, int)) or isinstance(value, bool):
            raise ValueError(f"unexpected Nextmotion {what}: an object without an id.")
    return _scalar(value, what)


def _pick(row: Dict[str, Any], fields: Iterable[str]) -> Dict[str, Any]:
    """The named fields, each a scalar or an object reduced to its id, a string
    through the text rules."""
    return {k: text(_ref(row.get(k), k)) for k in fields}


def _obj(value: Any, what: str) -> Optional[Dict[str, Any]]:
    if value is not None and not isinstance(value, dict):
        raise ValueError(f"unexpected Nextmotion {what}: an object or null.")
    return value


def _sub(value: Any, fields: Iterable[str], what: str) -> Optional[Dict[str, Any]]:
    obj = _obj(value, what)
    return None if obj is None else _pick(obj, fields)


def text(value: Any) -> Any:
    """A free text, its HTML entities decoded, with every inline file (`data:` URI)
    and every absolute URL replaced by a marker. Any other scalar is kept; an object
    or a list is refused."""
    if not isinstance(value, str):
        return _scalar(value, "text")
    return _BARE_HOST.sub(_bare_url, _URL.sub(LINK_OMITTED,
                                              _without_inline_files(_decoded(value))))


def _is_bare_url(host: str, rest: str) -> bool:
    """A bare host is a link when the rest carries a query (`?`, `=`, `&`), or the host
    is an IPv4 address, a sub-domain (two dots or more, ending with letters), starts
    with `www.`, ends with a common top-level domain, or names a storage host."""
    labels = host.lower().split(".")
    ipv4 = len(labels) == 4 and all(p.isdigit() and int(p) < 256 for p in labels)
    sub_domain = len(labels) > 2 and labels[-1].isalpha()
    return (any(c in rest for c in "?=&") or ipv4 or sub_domain or labels[0] == "www"
            or labels[-1] in _COMMON_TLDS or not _STORAGE_LABELS.isdisjoint(labels))


def _bare_url(m: "re.Match[str]") -> str:
    return LINK_OMITTED if _is_bare_url(m.group(1), m.group(2)) else m.group(0)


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
        if not isinstance(row, dict):
            raise ValueError("unexpected Nextmotion answer: not an object.")
        q_id, val = text(_scalar(row.get("q_id"), "answer id")), row.get("val")
        if isinstance(val, str) and _DATA_ANSWER.match(_decoded(val)):
            out.append({"q_id": q_id, "val": None, "omitted": "inline_file"})
        elif isinstance(val, list):
            # A multiple choice: its scalars, each through the text rules.
            out.append({"q_id": q_id, "val": [text(v) for v in val]})
        else:
            out.append({"q_id": q_id, "val": text(val)})
    return out


def questions(value: Any) -> Optional[Dict[str, Any]]:
    """A questionnaire template `{h, q}` as `{header, questions}`: each question
    keeps `QUESTION_FIELDS` and its boxes as `{id, val}`."""
    obj = _obj(value, "questionnaire template")
    if obj is None:
        return None
    header = _obj(obj.get("h"), "questionnaire header")
    rows = obj.get("q") or []
    if not isinstance(rows, list):
        raise ValueError("unexpected Nextmotion questionnaire: `q` is not a list.")
    out = []
    for q in rows:
        if not isinstance(q, dict):
            raise ValueError("unexpected Nextmotion question: not an object.")
        row = {k: text(q[k]) for k in QUESTION_FIELDS if k in q}
        if "boxes" in q:
            boxes = q.get("boxes") or []
            if not isinstance(boxes, list) or not all(isinstance(b, dict) for b in boxes):
                raise ValueError("unexpected Nextmotion question: `boxes` is not a list "
                                 "of objects.")
            row["boxes"] = [{"id": _scalar(b.get("id"), "box id"), "val": text(b.get("val"))}
                            for b in boxes]
        out.append(row)
    return {"header": None if header is None else text(header.get("val")), "questions": out}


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
    if not all(isinstance(a, dict) for a in assets):
        raise ValueError("unexpected Nextmotion media record: an asset is not an object.")
    return {**_pick(row, MEDIA_RECORD_FIELDS),
            "consultation": _ref(row.get("consultation"), "consultation"),
            "patient": patient_id(row, patient),
            "asset_count": len(assets),
            "asset_types": [_scalar(a.get("media_type"), "media type") for a in assets]}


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
