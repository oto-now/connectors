"""LinkedIn Recruiter job postings: list, read, draft, edit, publish, close, budget, job slots, and the
verification of the poster's company email.

Distinct from the classic job postings of `premium.py` (`/linkedin/jobs`): these are the Recruiter routes
(`/linkedin/recruiter/…`), under the selected Recruiter contract. This mixin is never instantiated on its own — it is
composed into `UnipileClient`, which provides the transport (`_request`, `_acct`, `_norm`).

Publishing can spend money (PROMOTED mode, a budget) or a prepaid job slot; closing ends a live posting. A job
posting is drafted first, then published.
"""

from __future__ import annotations

import re
from typing import Any, Optional
from urllib.parse import quote

from ..errors import UnipileError
from ..open_addresses import without_open_addresses
from .recruiter import _only

# Fields of a Recruiter job posting body, as the Unipile v2 reference names them.
JOB_FIELDS = (
    "job_title", "company", "workplace_type", "location", "employment_status", "seniority_level", "description",
    "industry", "job_function", "skills", "include_poster_info", "tracking_pixel_url", "company_job_id",
    "apply_method", "screening_questions", "salary", "additional_compensation", "rejection_settings",
)
JOB_REQUIRED = (
    "job_title", "company", "workplace_type", "location", "employment_status", "seniority_level", "description",
    "industry", "job_function", "apply_method",
)
PUBLISH_MODES = ("FREE", "PROMOTED")


def _job_body(what: str, fields: dict, allowed: tuple) -> dict:
    body = _only(what, fields, allowed)
    missing = [k for k in JOB_REQUIRED if k not in body]
    if missing:
        raise UnipileError(f"{what}: {', '.join(missing)} required.")
    return body


def _q(value: str) -> str:
    return quote(str(value), safe="")


class _RecruiterJobsMixin:
    """LinkedIn Recruiter job postings."""

    def list_recruiter_job_postings(self, state: Optional[list[str]] = None, sort_by: Optional[str] = None,
                                    location: Optional[list[str]] = None,
                                    job_poster: Optional[list[str]] = None,
                                    contract: Optional[list[str]] = None,
                                    workplace_type: Optional[list[str]] = None,
                                    cursor: Optional[str] = None, limit: Optional[int] = None) -> dict:
        """Job postings of the user and related posters (`GET /linkedin/recruiter/jobs`). Unipile defaults
        `state` to OPEN. `location`, `job_poster`, `contract`: ids from the Recruiter search parameters
        (source JOBS)."""
        params: dict[str, Any] = {}
        for key, value in (("state", state), ("sort_by", sort_by), ("location", location),
                           ("job_poster", job_poster), ("contract", contract),
                           ("workplace_type", workplace_type), ("cursor", cursor), ("limit", limit)):
            if value:
                params[key] = value
        return self._norm(self._request("GET", self._acct("/linkedin/recruiter/jobs"), params=params))

    def get_recruiter_job_posting(self, job_id: str) -> dict:
        return without_open_addresses("get_recruiter_job_posting", self._request(
            "GET", self._acct(f"/linkedin/recruiter/jobs/{_q(job_id)}")))

    def get_project_job_posting(self, project_id: str) -> dict:
        """The job posting of a hiring project."""
        return without_open_addresses("get_project_job_posting", self._request(
            "GET", self._acct(f"/linkedin/recruiter/projects/{_q(project_id)}/jobs")))

    def create_recruiter_job_posting(self, project_id: str, fields: dict) -> dict:
        """Draft a job posting in an existing hiring project. Answers `{object, job_id, project_id}`; publish
        it next."""
        body = _job_body("create recruiter job posting", fields, JOB_FIELDS)
        return self._request(
            "POST", self._acct(f"/linkedin/recruiter/projects/{_q(project_id)}/jobs"), json=body)

    def create_recruiter_job_posting_in_new_project(self, fields: dict) -> dict:
        """Draft a job posting in a NEW hiring project, named by `fields.project_name`. Answers
        `{object, job_id, project_id}`; publish it next."""
        body = _job_body("create recruiter job posting in a new project", fields,
                         JOB_FIELDS + ("project_name",))
        if not body.get("project_name"):
            raise UnipileError("create recruiter job posting in a new project: project_name required.")
        return self._request("POST", self._acct("/linkedin/recruiter/jobs"), json=body)

    def edit_recruiter_job_posting(self, project_id: str, job_id: str, fields: dict) -> dict:
        body = _only("edit recruiter job posting", fields, JOB_FIELDS)
        if not body:
            raise UnipileError("edit recruiter job posting: no field to change.")
        return self._request(
            "PATCH", self._acct(f"/linkedin/recruiter/projects/{_q(project_id)}/jobs/{_q(job_id)}"), json=body)

    def publish_recruiter_job_posting(self, project_id: str, job_id: str, mode: str,
                                      budget: Optional[dict] = None,
                                      bypass_email_verification: Optional[bool] = None) -> dict:
        """Publish a drafted job posting. `mode` FREE (requires eligibility) or PROMOTED; `budget`
        `{currency, amount, scope: DAILY|TOTAL}` with PROMOTED only — left out when LinkedIn offers no choice
        of budget or a prepaid job slot is available. Spends money in PROMOTED mode."""
        if mode not in PUBLISH_MODES:
            raise UnipileError(f"publish recruiter job posting: mode must be {' or '.join(PUBLISH_MODES)}.")
        if budget is not None and mode != "PROMOTED":
            raise UnipileError("publish recruiter job posting: a budget goes with mode PROMOTED only.")
        if budget is not None:
            amount, currency = budget.get("amount"), budget.get("currency")
            if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not amount > 0:
                raise UnipileError("publish recruiter job posting: budget.amount must be a positive number.")
            if not re.fullmatch(r"[A-Z]{3}", str(currency or "")):
                raise UnipileError("publish recruiter job posting: budget.currency must be three capital letters (EUR).")
        body: dict[str, Any] = {"mode": mode}
        if budget is not None:
            body["budget"] = budget
        if bypass_email_verification is not None:
            body["bypass_email_verification"] = bool(bypass_email_verification)
        return self._request(
            "POST", self._acct(f"/linkedin/recruiter/projects/{_q(project_id)}/jobs/{_q(job_id)}/publish"),
            json=body)

    def close_recruiter_job_posting(self, project_id: str, job_id: str) -> dict:
        return self._request(
            "POST", self._acct(f"/linkedin/recruiter/projects/{_q(project_id)}/jobs/{_q(job_id)}/close"))

    def get_recruiter_job_posting_budget(self, project_id: str, job_id: str) -> dict:
        return self._request(
            "GET", self._acct(f"/linkedin/recruiter/projects/{_q(project_id)}/jobs/{_q(job_id)}/budget"))

    def recruiter_job_slots_credits(self) -> dict:
        """Job slots of the current contract: `{total, used, available}`."""
        return self._request("GET", self._acct("/linkedin/recruiter/job-slots-credits"))

    # ---- company member verification (to post on behalf of a company) ----

    def verify_recruiter_company_email(self, company_id: str, email: str) -> dict:
        """Start the verification that the user belongs to `company_id`: LinkedIn emails a code to `email`.
        Answers `{object, challenge_id}`."""
        return self._request(
            "POST", self._acct(f"/linkedin/recruiter/company/{_q(company_id)}/member/verify-email"),
            json={"email": email})

    def submit_recruiter_company_otp(self, company_id: str, email: str, code: str, challenge_id: str) -> dict:
        return self._request(
            "POST", self._acct(f"/linkedin/recruiter/company/{_q(company_id)}/member/submit-otp"),
            json={"email": email, "code": code, "challenge_id": challenge_id})
