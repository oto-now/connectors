"""LinkedIn premium products: contracts, InMail, pipeline, jobs & candidates.

Extracted from `client.py` (split by domain, frozen public surface). This mixin is never instantiated on its own — it is
composed into `UnipileClient`, which provides the transport (`_request`,
`_acct`, `_norm`, `_by_shape`, `session`).

No address that opens content without a login leaves these calls: the
answers drop them as `open_addresses` says, as the description
`linkedin_unipile` strips them.
"""

from __future__ import annotations

from typing import Any, Optional

from ..errors import UnipileError
from ..open_addresses import without_open_addresses
from ...common.path_segment import path_segment as seg


class _PremiumMixin:
    """LinkedIn premium products: contracts, InMail, pipeline, jobs & candidates."""

    def list_contracts(self) -> dict:
        return self._request("GET", self._acct("/linkedin/contracts"))

    def select_contract(self, contract_id: str) -> dict:
        return self._request(
            "POST",
            self._acct(f"/linkedin/contracts/{seg(contract_id, 'contract_id')}/select"),
        )

    def inmail_balance(self) -> dict:
        """InMail balance. v2: `GET /linkedin/inmail-credits`. Response `{object, credits}`."""
        return self._request("GET", self._acct("/linkedin/inmail-credits"))

    def endorse_profile(self, profile_id: str, skill_endorsement_id: int) -> dict:
        """v2: `POST /linkedin/member/{member_id}/endorse-skill`, body
        `{skill_id}`."""
        return self._request(
            "POST",
            self._acct(f"/linkedin/member/{seg(profile_id, 'profile_id', slashes='refused')}/endorse-skill"),
            json={"skill_id": str(skill_endorsement_id)},
        )

    def member_action(self, user_id: str, api: str, action: str,
                     hiring_project_id: Optional[str] = None,
                     stage: Optional[str] = None,
                     list_id: Optional[str] = None) -> dict:
        """Premium action (lead save / recruiter pipeline). v2 splits these
        actions by product; we map the common cases, otherwise a clear error."""
        if api == "sales_navigator" and action == "saveLead":
            if not list_id:
                raise UnipileError("saveLead: list_id (lead-list) required.")
            return self._request(
                "POST",
                self._acct(
                    f"/linkedin/sales-navigator/lead-lists/{seg(list_id, 'list_id')}/save"
                ),
                json={"user_id": user_id},
            )
        if api == "recruiter" and action in (
            "addCandidateToPipeline", "addApplicantToPipeline"
        ):
            if not hiring_project_id:
                raise UnipileError(
                    "recruiter pipeline: hiring_project_id required."
                )
            body: dict[str, Any] = {"user_id": user_id}
            if stage:
                body["stage"] = stage
            return self._request(
                "POST",
                self._acct(
                    f"/linkedin/recruiter/projects/"
                    f"{seg(hiring_project_id, 'hiring_project_id')}/pipeline/candidate/save"
                ),
                json=body,
            )
        raise UnipileError(
            f"member_action: combination api={api!r} action={action!r} "
            "not mapped."
        )

    # ---- recruiter: jobs & candidates -----------------------------------

    def list_job_postings(self, cursor: Optional[str] = None,
                         limit: Optional[int] = None) -> dict:
        params: dict[str, Any] = {}
        if cursor:
            params["cursor"] = cursor
        if limit:
            params["limit"] = limit
        return self._norm(self._request(
            "GET", self._acct("/linkedin/jobs"), params=params
        ))

    def get_job_posting(self, job_id: str) -> dict:
        return without_open_addresses("get_job_posting", self._request(
            "GET", self._acct(f"/linkedin/jobs/{seg(job_id, 'job_id')}")
        ))

    def list_job_applicants(self, job_id: str, cursor: Optional[str] = None,
                           limit: Optional[int] = None) -> dict:
        """v2: `POST /linkedin/jobs/{job_id}/applicants` (getClassicApplicants)."""
        body: dict[str, Any] = {}
        if cursor:
            body["cursor"] = cursor
        if limit:
            body["limit"] = limit
        return without_open_addresses("list_job_applicants", self._norm(self._request(
            "POST", self._acct(f"/linkedin/jobs/{seg(job_id, 'job_id')}/applicants"),
            json=body,
        )), listed=True)

    def get_job_applicant(self, job_id: str, applicant_id: str) -> dict:
        return without_open_addresses("get_job_applicant", self._request(
            "GET",
            self._acct(
                f"/linkedin/jobs/{seg(job_id, 'job_id')}"
                f"/applicants/{seg(applicant_id, 'applicant_id')}"
            ),
        ))

    def list_hiring_projects(self, cursor: Optional[str] = None,
                            limit: Optional[int] = None) -> dict:
        params: dict[str, Any] = {}
        if cursor:
            params["cursor"] = cursor
        if limit:
            params["limit"] = limit
        return without_open_addresses("list_hiring_projects", self._norm(self._request(
            "GET", self._acct("/linkedin/recruiter/projects"), params=params
        )), listed=True)
