"""Higgsfield API client (https://docs.higgsfield.ai) — image and video
generation across many models (Higgsfield Soul, Kling, Seedance, Wan, Hailuo,
Recraft and others), the price of a job before it runs, the state and output of a job,
and presigned uploads of an input file.

Authenticated by **`Authorization: Key <key id>:<key secret>`**, both values
created together in the Higgsfield console and passed here as ONE string
`KEY_ID:KEY_SECRET`. Host `https://api.higgsfield.ai`. Answers are parsed JSON,
returned unchanged.

## Protocol facts that shape a caller

- **A model is a path.** A generation is `POST /<model>` (e.g.
  `higgsfield-ai/soul/v2/standard`, `kling-video/v3.0/pro/image-to-video`) with
  that model's own parameters as the JSON body. `GET /models` lists the models
  the key can call; it gives no parameter schema (`input_schema` is null): the
  model's page in the API reference does, and a wrong body is refused with 400
  naming the missing or faulty field.
- **Generation is asynchronous.** The submission answers at once with a
  `request_id` and `status` `queued`; `get_request` then gives `queued`,
  `in_progress`, then `completed` (with `images`, `video` or `audio`/`audios`,
  each `{url}`), `failed` (with `error`), `nsfw` or `canceled`. Only `queued`
  can be canceled.
- **Every completed generation spends the prepaid balance** (US dollars, valid
  one year). `failed`, `nsfw` and canceled requests are not charged. There is
  no endpoint that reads the balance.
- **The price is known before the job** by `POST /estimate/<model>` with the
  same body, free. It answers either `{"usd": "0.004", "credits": …}` or, for
  some models, only a sentence of per-second prices by resolution
  (`{"type": "description", "pricing_description": …}`). `price_of` reads a
  dollar amount out of either, or says it cannot. GPT Image 2.5
  (`marketing-studio/image/flare`, `/sunburst`) gives only per-1M-token rates:
  `price_of` answers the charge measured for the job's shape, quality and
  resolution, with no margin, and refuses (`higgsfield_price_unknown`) a
  combination that was not measured. No endpoint reports a job's own charge:
  `GET /models/usage` sums completed jobs by model and time bucket (an hour at
  the finest).
- **A submission carries an `Idempotency-Key`** (a fresh UUID unless the caller
  gives one): repeating it with the same key returns the original request
  instead of a second job; the same key with other parameters answers 422. The
  client never retries a POST itself.
- **Outputs are public CDN addresses kept seven days** after the job ends
  (`expires_at`), or less with `expires_after` (3600 seconds or more): copy the
  files elsewhere to keep them. `delete_request` removes a finished job's files
  at once; billing records stay.
- **An input file** (image, video, audio) is passed as a public https URL. A
  local file goes in by `create_upload_url`: PUT its bytes to `upload_url` with
  every header of `upload_headers`, then use `public_url` in the model's body.
- **Errors**: 401 refused key; 403 insufficient balance (or a disabled key);
  404 unknown model or request; 409 delete of a running job; 422 validation or
  idempotency-key reuse; 423 model temporarily blocked; 429 queue full
  (`detail.code` `account_queue_full`, `Retry-After`); 503 model not ready.
  `detail` is a text, a list (validation) or an object.
"""
from __future__ import annotations

import re
import uuid
from typing import Any, Dict, Optional

import requests

from ..common import raise_for_upstream
from ..common.credentials import require
from ..common.path_segment import PathSegmentRefused, path_segment

BASE_URL = "https://api.higgsfield.ai"

_HTTP_TIMEOUT = (10, 60)  # (connect, read) — a submission answers at once, the job runs after

# Content types the presigned upload accepts (API reference, "File uploads").
UPLOAD_CONTENT_TYPES = ("image/jpeg", "image/jpg", "image/png", "image/webp", "image/gif",
                        "audio/wav", "audio/x-wav", "video/mp4")

TERMINAL_STATUSES = ("completed", "failed", "nsfw", "canceled")
MIN_EXPIRES_AFTER = 3600

# Model slugs: lowercase path segments. The first segments the API uses for its
# own endpoints are never a model, so a generation cannot be aimed at them.
_MODEL = re.compile(r"^[a-z0-9][a-z0-9._-]*(/[a-z0-9][a-z0-9._-]*)*$")
_RESERVED = frozenset({"requests", "files", "estimate", "models"})
_REQUEST_ID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_IDEMPOTENCY_KEY = re.compile(r"^[\x21-\x7e]{1,255}$")

# "$0.2056 per second of generated video at 480p, $0.4622 at 720p, and $1.1372 at 1080p"
_RATE = re.compile(r"\$(\d+(?:\.\d+)?)(?: per second of generated video)? at (\d{3,4}p)")
# The resolution can also come FIRST (Kling 3.0 Turbo, Kling 4.0, read 2026-11-22):
# "Standard self-serve rates in USD per video second: 720p: $0.1257; 1080p: $0.1879;
# 4K: $0.549. Total price = selected rate × output duration in seconds."
# or with a dash between them (Genjutsu Light, read 2026-11-30):
# "Price per second (output): 480p — $0.0739; 720p — $0.1471; 1080p — $0.2936."
_RATE_RES_FIRST = re.compile(r"\b(\d{3,4}p|\dk)\s*[:\u2014\u2013-]\s*\$(\d+(?:\.\d+)?)", re.I)
# A per-second price says so in one of these words.
_PER_SECOND = re.compile(r"per (?:video )?second", re.I)

# GPT Image 2.5 (`marketing-studio/image/flare` and `/sunburst`) answers its
# estimate with per-1M-token rates and no amount, and no job status says what
# was charged. Its charge was MEASURED instead on 2026-11-09, 17 jobs, each run
# alone in its own bucket of Higgsfield's usage report (`GET /models/usage`,
# which sums completed jobs by model and time bucket, never by job): the same
# parameters cost the same to the hundredth of a cent; sunburst bills like
# flare; no `aspect_ratio` costs what 1:1 does. Every job had the same short
# prompt (about 90 characters), whose text tokens are inside each charge.
# Only a measured combination is priced: any other is refused, never priced
# at a neighbour. The sentence is recognised by these exact rates: if
# Higgsfield changes them, the measures no longer hold and the job is refused.
_TOKEN_RATES = {"text input": 5.0, "image input": 8.0, "image output": 30.0}
_TOKEN_RATE = re.compile(r"(?<!cached )(text input|text output|image input|image output) \$(\d+(?:\.\d+)?)")
PRICE_UNKNOWN = "higgsfield_price_unknown"
# (aspect_ratio, quality, resolution) -> USD charged for one image, short
# prompt, no reference image. Resolution None: no `resolution` in the body.
_GPT_IMAGE_CHARGE = {
    ("1:1", "low", None): 0.0226,
    ("1:1", "low", "4k"): 0.0304,
    ("1:1", "medium", "4k"): 0.0552,
    ("1:1", "high", "1k"): 0.0634,
    ("1:1", "high", "2k"): 0.1177,
    ("1:1", "high", "4k"): 0.1886,
    ("1:1", "xhigh", "4k"): 0.3269,
    ("1:1", "max", "1k"): 0.2214,
    ("1:1", "max", "4k"): 0.7222,
    ("auto", "low", "4k"): 0.0305,
    ("3:2", "low", "4k"): 0.0241,
    ("21:9", "high", "4k"): 0.0736,
}
# The same key -> USD added by each image of `image_urls` (1 and 4 references
# measured: +$0.0129 and +$0.0520). Measured at one combination only.
_GPT_IMAGE_PER_REFERENCE = {("1:1", "high", "4k"): 0.0130}
_GPT_IMAGE_DEFAULT_QUALITY = "high"  # "Quality defaults to high", in the sentence itself
_GPT_IMAGE_DEFAULT_SHAPE = "1:1"  # no `aspect_ratio` was measured to cost what 1:1 does
_GPT_IMAGE_MEASURED_ON = "2026-11-09"
# The only models these charges were measured on.
_GPT_IMAGE_MODELS = ("marketing-studio/image/flare", "marketing-studio/image/sunburst")


def model_path(model: Any) -> str:
    """The model slug, checked: lowercase segments, no `..`, not an API endpoint."""
    text = str(model or "").strip().strip("/")
    if not _MODEL.match(text) or ".." in text or text.split("/", 1)[0] in _RESERVED:
        raise PathSegmentRefused(f"`model` must be a Higgsfield model slug such as "
                                 f"higgsfield-ai/soul/v2/standard.")
    return path_segment(text, "model", slashes="kept")


def _request_id(value: Any) -> str:
    text = str(value or "").strip()
    if not _REQUEST_ID.match(text):
        raise PathSegmentRefused("`request_id` must be the UUID a submission answered.")
    return path_segment(text, "request_id")


def _params(params: Any) -> Dict[str, Any]:
    if not isinstance(params, dict):
        raise ValueError("`params` must be an object: the model's own parameters.")
    return params


def _video_input(params: Dict[str, Any]) -> bool:
    """Whether the body carries a video as input (a key naming video, holding an address)."""
    for key, value in params.items():
        if "video" not in key.lower():
            continue
        if isinstance(value, str) and value.strip():
            return True
        if isinstance(value, list) and value:
            return True
    return False


def _hdr(params: Dict[str, Any]) -> bool:
    """Whether the body asks for HDR: a key naming it set to a true value, or a value
    `hdr` (e.g. a dynamic-range enum). Unknown shapes count as asking — refusing a
    price is safer than understating it."""
    for key, value in params.items():
        if isinstance(value, str) and value.strip().lower() == "hdr":
            return True
        if "hdr" in key.lower() and value not in (None, False, 0, "", "off", "sdr", "false"):
            return True
    return False


def _gpt_image_combination(key: tuple) -> str:
    shape, quality, resolution = key
    return f"{shape} {quality} {resolution or '(no resolution)'}"


def _gpt_image_refused(why: str) -> Dict[str, Any]:
    return {"usd": None, "approximate": False, "basis": f"{PRICE_UNKNOWN}: {why}"}


def _price_of_gpt_image(sentence: str, params: Dict[str, Any],
                        model: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """The measured charge of a GPT Image 2.5 job, or None when `sentence` is
    not its per-1M-token price sentence. A combination of shape, quality,
    resolution and reference images not measured is refused (`usd` None, the
    basis naming `higgsfield_price_unknown` and the measured combinations), and
    so is a `model` other than the two measured ones."""
    if not sentence.lstrip().lower().startswith("per 1m tokens"):
        return None
    if model is not None and str(model).strip().strip("/") not in _GPT_IMAGE_MODELS:
        return _gpt_image_refused(f"no charge measured for the model {model!r}; measured: " + ", ".join(_GPT_IMAGE_MODELS))
    rates = {name: float(rate) for name, rate in _TOKEN_RATE.findall(sentence)}
    if any(rates.get(name) != rate for name, rate in _TOKEN_RATES.items()):
        return _gpt_image_refused("a per-token price sentence whose rates differ from the measured "
                                  "GPT Image 2.5 ones")
    key = (params.get("aspect_ratio", _GPT_IMAGE_DEFAULT_SHAPE),
           params.get("quality", _GPT_IMAGE_DEFAULT_QUALITY), params.get("resolution"))
    references = params.get("image_urls")
    references = len(references) if isinstance(references, list) else 0
    readable = all(value is None or isinstance(value, str) for value in key)
    if not readable or key not in _GPT_IMAGE_CHARGE:
        return _gpt_image_refused(
            f"no GPT Image 2.5 charge measured for {_gpt_image_combination(key)}; measured: "
            + ", ".join(map(_gpt_image_combination, _GPT_IMAGE_CHARGE)))
    if references and key not in _GPT_IMAGE_PER_REFERENCE:
        return _gpt_image_refused(
            f"no GPT Image 2.5 reference-image charge measured for {_gpt_image_combination(key)}; "
            "measured: " + ", ".join(map(_gpt_image_combination, _GPT_IMAGE_PER_REFERENCE)))
    usd = _GPT_IMAGE_CHARGE[key] + references * _GPT_IMAGE_PER_REFERENCE.get(key, 0.0)
    how = _gpt_image_combination(key)
    if references:
        how += f", {references} reference image{'s' if references > 1 else ''}"
    return {"usd": round(usd, 4), "approximate": True,
            "basis": (f"GPT Image 2.5 charge measured on {_GPT_IMAGE_MEASURED_ON} at {how}, "
                      "no margin: Higgsfield bills tokens and reports no cost per job")}


def price_of(estimate: Any, params: Dict[str, Any], model: Optional[str] = None) -> Dict[str, Any]:
    """A dollar amount read out of an `estimate` answer for `params`.

    Returns `{"usd": float | None, "approximate": bool, "basis": str}`.
    `usd` is None when no amount can be read; `basis` says why, or how it was
    computed. An amount computed from a per-second sentence is approximate:
    the sentence prices a 16:9 output before any discount. GPT Image 2.5's
    per-token sentence is priced at its measured charge, also approximate, and
    a combination not measured is refused (`higgsfield_price_unknown`). Give
    `model`, the slug of the estimated job: a per-token sentence of any model but
    the two measured ones is then refused. Without it, the model is not checked.
    """
    if not isinstance(estimate, dict):
        return {"usd": None, "approximate": False, "basis": "the estimate answer is not an object"}
    if estimate.get("usd") is not None:
        try:
            return {"usd": float(estimate["usd"]), "approximate": False, "basis": "the estimate's usd"}
        except (TypeError, ValueError):
            return {"usd": None, "approximate": False, "basis": f"unreadable usd {estimate['usd']!r}"}
    sentence = estimate.get("pricing_description")
    if not isinstance(sentence, str) or not sentence.strip():
        return {"usd": None, "approximate": False, "basis": "the estimate gives no amount"}
    gpt_image = _price_of_gpt_image(sentence, params, model)
    if gpt_image is not None:
        return gpt_image
    # The rates are in the first sentence; later ones price video tokens at the
    # same resolutions ("$0.0214 at 480p or 720p") and must not replace them.
    first = re.split(r"\.\s", sentence, maxsplit=1)[0]
    rates: Dict[str, float] = {}
    for rate, res in _RATE.findall(first):
        rates.setdefault(res.lower(), float(rate))
    for res, rate in _RATE_RES_FIRST.findall(first):
        rates.setdefault(res.lower(), float(rate))
    if not rates:
        return {"usd": None, "approximate": False, "basis": "the price sentence names no rate by resolution"}
    if "without video input" in sentence and _video_input(params):
        return {"usd": None, "approximate": False,
                "basis": "the sentence prices a job without video input, and this one has a video"}
    if re.search(r"\bHDR adds\b", sentence) and _hdr(params):
        # The first sentence is the SDR rate; HDR adds a surcharge priced elsewhere.
        # Reading the SDR rate alone would understate the job against its spend cap.
        return {"usd": None, "approximate": False,
                "basis": "the sentence prices SDR, and this job asks for HDR (surcharge not read)"}
    per_second = bool(_PER_SECOND.search(sentence))
    duration = params.get("duration")
    if per_second and (isinstance(duration, bool) or not isinstance(duration, (int, float)) or duration <= 0):
        return {"usd": None, "approximate": False,
                "basis": "the price is per second and `duration` is not given as a number of seconds"}
    resolution = params.get("resolution")
    if isinstance(resolution, str):
        resolution = resolution.strip().lower()
    if resolution is not None and resolution not in rates:
        return {"usd": None, "approximate": False,
                "basis": f"no rate for resolution {resolution!r} (the sentence names {', '.join(rates)})"}
    if resolution is None:
        resolution = max(rates, key=rates.get)
        how = f"the highest rate, {resolution}, as no `resolution` is given"
    else:
        how = f"the {resolution} rate"
    usd = rates[resolution] * (duration if per_second else 1)
    unit = f" x {duration} s" if per_second else ""
    return {"usd": round(usd, 4), "approximate": True, "basis": f"{how}{unit}, from the price sentence"}


class HiggsfieldClient:
    """One method per endpoint; answers are the parsed JSON, unchanged."""

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = require(api_key, "HIGGSFIELD_API_KEY")
        key_id, _, secret = self.api_key.partition(":")
        if not key_id.strip() or not secret.strip():
            raise ValueError("The Higgsfield key is KEY_ID:KEY_SECRET, the two values "
                             "the console shows, joined by a colon.")
        self.session = requests.Session()
        self.session.headers.update({"Authorization": f"Key {self.api_key.strip()}",
                                     "Accept": "application/json"})

    # --- transport ---------------------------------------------------------

    def _request(self, method: str, path: str, *, body: Optional[Dict[str, Any]] = None,
                 headers: Optional[Dict[str, str]] = None) -> Any:
        resp = self.session.request(method, f"{BASE_URL}/{path}", json=body, headers=headers,
                                    timeout=_HTTP_TIMEOUT)
        raise_for_upstream(resp, service="higgsfield")
        return resp.json() if resp.content else {}

    # --- models and prices -------------------------------------------------

    def probe(self) -> Any:
        """Cheapest authenticated call: the models the key can call."""
        return self.list_models()

    def list_models(self) -> Any:
        """`{"total", "items": [{slug, title, description, output_type, operation_type, …}]}`."""
        return self._request("GET", "models")

    def estimate(self, model: str, params: Dict[str, Any]) -> Any:
        """The price of a generation with these parameters, free and with no
        effect. Read a dollar amount out of it with `price_of`."""
        return self._request("POST", f"estimate/{model_path(model)}", body=_params(params))

    # --- generations -------------------------------------------------------

    def generate(self, model: str, params: Dict[str, Any], *, idempotency_key: Optional[str] = None,
                 expires_after: Optional[int] = None) -> Any:
        """Submit a generation; spends the balance once it completes. Answers
        `{"status": "queued", "request_id", "status_url", "cancel_url",
        "expires_after"}` at once. Never retried here: a repeat with the same
        `idempotency_key` returns the original request."""
        key = idempotency_key if idempotency_key is not None else str(uuid.uuid4())
        if not _IDEMPOTENCY_KEY.match(key):
            raise ValueError("`idempotency_key` must be 1 to 255 visible ASCII characters.")
        headers = {"Idempotency-Key": key}
        if expires_after is not None:
            if isinstance(expires_after, bool) or not isinstance(expires_after, int) \
                    or expires_after < MIN_EXPIRES_AFTER:
                raise ValueError(f"`expires_after` must be a number of seconds, {MIN_EXPIRES_AFTER} or more.")
            headers["Hf-Expires-After"] = str(expires_after)
        answer = self._request("POST", model_path(model), body=_params(params), headers=headers)
        if isinstance(answer, dict):
            answer.setdefault("idempotency_key", key)
        return answer

    def get_request(self, request_id: str) -> Any:
        """A job's state and, once `completed`, its outputs and `expires_at`."""
        return self._request("GET", f"requests/{_request_id(request_id)}/status")

    def cancel_request(self, request_id: str) -> Any:
        """Cancel a job still `queued` (refunded). 400 once it has started."""
        rid = _request_id(request_id)
        self._request("POST", f"requests/{rid}/cancel")
        return {"request_id": rid, "status": "canceled"}

    def delete_request(self, request_id: str) -> Any:
        """Delete a finished job's files, prompt and parameters now. 409 while it runs."""
        return self._request("DELETE", f"requests/{_request_id(request_id)}")

    # --- input files -------------------------------------------------------

    def create_upload_url(self, content_type: str) -> Any:
        """A presigned address for one input file: `{"upload_url", "upload_headers",
        "public_url", "content_type"}`. PUT the bytes to `upload_url` with every
        header of `upload_headers` (never the API key), within the hour."""
        if content_type not in UPLOAD_CONTENT_TYPES:
            raise ValueError(f"`content_type` must be one of {', '.join(UPLOAD_CONTENT_TYPES)}.")
        return self._request("POST", "files/generate-upload-url", body={"content_type": content_type})
