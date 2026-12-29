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

    def inmail_balance(self, service: Optional[str] = None) -> dict:
        """InMail balance. v2: `GET /linkedin/inmail-credits`. Response `{object, credits}`.
        `service` (classic, recruiter, sales_navigator) narrows it to one product; all of them
        otherwise."""
        params = {"service": service} if service else None
        return self._request("GET", self._acct("/linkedin/inmail-credits"), params=params)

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
            # v2 body `{stage_id, candidate_id}`: the stage is an id read on the
            # project's pipeline, never a default — a missing one is refused.
            if not hiring_project_id or not stage:
                raise UnipileError(
                    "recruiter pipeline: hiring_project_id and stage (a pipeline stage "
                    "id of the project) required."
                )
            return self.save_candidate_to_pipeline(hiring_project_id, user_id, stage)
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
                            limit: Optional[int] = None,
                            status: Optional[list[str]] = None,
                            sort_by: Optional[str] = None,
                            keywords: Optional[str] = None) -> dict:
        """Recruiter hiring projects. `status` ACTIVE and/or CLOSED; `sort_by` one of the
        reference's orders (LAST_USED_BY_ME, NEWEST_TO_OLDEST, ALPHABETICAL…)."""
        params: dict[str, Any] = {}
        if cursor:
            params["cursor"] = cursor
        if limit:
            params["limit"] = limit
        if status:
            params["status"] = list(status)
        if sort_by:
            params["sort_by"] = sort_by
        if keywords:
            params["keywords"] = keywords
        return without_open_addresses("list_hiring_projects", self._norm(self._request(
            "GET", self._acct("/linkedin/recruiter/projects"), params=params
        )), listed=True)
