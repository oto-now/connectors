"""LinkedIn Recruiter: search parameters, hiring projects, pipeline, talent pool, InMail, sessions.

Every call acts under the Recruiter contract selected on the account (`select_contract`): Unipile serves Recruiter
routes only for an account connected with the Recruiter product. This mixin is never instantiated on its own — it is
composed into `UnipileClient`, which provides the transport (`_request`, `_acct`, `_norm`).

Bodies follow the Unipile v2 reference. A body made of many optional filters is taken as one dict whose keys must
be the reference's field names for that operation (`*_FIELDS`, kept equal to the reference by the tests): an unknown
key is refused here, before any call, instead of being dropped or misread upstream. The values pass as given.

Identifiers (from the reference): a Recruiter search result carries `id` ("the ID of the user"), `candidate_id`
and `member_id`, formats undocumented; an InMail takes a search result's `id`, unchanged; the pipeline takes
`candidate_id` ("the ID of the Candidate (or the User Profile ID)"); one applicant and its resume take the
applicant's Profile ID (`profile.id`, "AEM…" for the resume); a pipeline stage and a talent-pool channel are ids
read on the hiring project (`pipeline.stages[].id`, `talent_pool.channels[].id`).
"""

from __future__ import annotations

from typing import Any, Optional

from ..errors import UnipileError
from ..open_addresses import without_open_addresses
from ...common.path_segment import path_segment as seg

# Field names of each body, as the Unipile v2 reference names them.
PEOPLE_SEARCH_FIELDS = (
    "keywords", "spotlights", "load_saved_search", "load_custom_filter", "save_search", "save_custom_filter",
    "network_distance", "location", "postal_code", "postal_code_radius", "job_title", "occupation", "skills",
    "company", "current_company", "past_company", "company_size", "years_of_experience",
    "years_in_current_position", "years_in_current_company", "degree", "workplace_type", "school",
    "field_of_study", "employment_type", "graduation_year", "industry", "seniority", "spoken_language",
    "profile_language", "project", "job_function", "first_name", "last_name", "recently_joined",
    "is_military_veteran", "recruiting_activity", "hide_previously_viewed", "group", "is_past_applicant", "notes",
    "tags",
)
TALENT_POOL_SEARCH_FIELDS = PEOPLE_SEARCH_FIELDS + ("channel_id",)
# The people-search fields that SAVE on the account (a saved search, a custom filter): a search reads, so the
# client refuses them there.
SEARCH_WRITES = ("save_search", "save_custom_filter")
APPLICANT_FIELDS = (
    "keywords", "sort_by", "spotlights", "location", "company", "skills", "school", "industry", "job_title",
    "spoken_language", "spoken_language_proficiency", "network_distance", "years_of_experience",
    "years_in_current_position", "years_in_current_company", "degree", "field_of_study", "seniority",
    "job_function", "current_company", "company_size", "tags",
)
PIPELINE_FIELDS = (
    "keywords", "stage_id", "sort_by", "spotlights", "recruiting_activity", "added_by", "skills",
    "years_of_experience", "job_title", "current_company", "current_location",
)
PROJECT_FIELDS = (
    "name", "visibility", "description", "company", "job_title", "location", "seniority_level",
    "employment_status", "industry", "job_function",
)
# `specifics.linkedin.recruiter` of a new conversation (InMail).
INMAIL_FIELDS = (
    "subject", "signature", "visibility", "intent", "send_as", "email", "channel_type", "follow_up",
)


def _only(what: str, given: Optional[dict], allowed: tuple) -> dict:
    """The fields of `given` that are set, refused if one is not a field of the reference."""
    if given is None:
        return {}
    if not isinstance(given, dict):
        raise UnipileError(f"{what}: expected an object of fields, got {type(given).__name__}.")
    unknown = sorted(k for k in given if k not in allowed)
    if unknown:
        raise UnipileError(
            f"{what}: unknown field(s) {', '.join(unknown)}; the fields are: {', '.join(allowed)}.")
    return {k: v for k, v in given.items() if v is not None}


def _page(cursor: Optional[str], limit: Optional[int]) -> dict:
    params: dict[str, Any] = {}
    if cursor:
        params["cursor"] = cursor
    if limit:
        params["limit"] = limit
    return params


# A list filtered by a body takes `filters` always: `{}` lists without a filter.


class _RecruiterMixin:
    """LinkedIn Recruiter: parameters, projects, pipeline, talent pool, InMail, sessions."""

    # ---- search parameters ----------------------------------------------

    def recruiter_search_parameters(self, type: str, source: str,
                                    keywords: Optional[str] = None,
                                    project_id: Optional[str] = None,
                                    stage_id: Optional[str] = None,
                                    limit: Optional[int] = None,
                                    cursor: Optional[str] = None) -> dict:
        """Ids of the Recruiter filters (`POST /linkedin/recruiter/search/parameters`). `source` says which
        filters the ids are for: SEARCH or JOB_POSTING (people search, job postings), APPLICANTS (talent pool,
        `project_id` required), PIPELINE (`project_id` required, `stage_id` optional), JOBS (job list)."""
        if source in ("APPLICANTS", "PIPELINE") and not project_id:
            raise UnipileError(f"recruiter search parameters: source {source} requires project_id.")
        if stage_id and source != "PIPELINE":
            raise UnipileError("recruiter search parameters: stage_id applies to source PIPELINE only.")
        if project_id and source not in ("APPLICANTS", "PIPELINE"):
            raise UnipileError("recruiter search parameters: project_id applies to sources APPLICANTS and "
                               "PIPELINE only.")
        body: dict[str, Any] = {"source": source, "type": type}
        for key, value in (("keywords", keywords), ("project_id", project_id), ("stage_id", stage_id)):
            if value:
                body[key] = value
        return self._norm(self._request(
            "POST", self._acct("/linkedin/recruiter/search/parameters"),
            params=_page(cursor, limit), json=body))

    # ---- hiring projects ------------------------------------------------

    def get_hiring_project(self, project_id: str) -> dict:
        """One hiring project: its pipeline stages (`pipeline.stages[].id`) and talent-pool channels
        (`talent_pool.channels[].id`)."""
        return without_open_addresses("get_hiring_project", self._request(
            "GET", self._acct(f"/linkedin/recruiter/projects/{seg(project_id, 'project_id')}")))

    def create_hiring_project(self, fields: dict) -> dict:
        """New hiring project (`name` and `visibility` required). Answers `{object, project_id}`."""
        body = _only("create hiring project", fields, PROJECT_FIELDS)
        missing = [k for k in ("name", "visibility") if k not in body]
        if missing:
            raise UnipileError(f"create hiring project: {', '.join(missing)} required.")
        return self._request("POST", self._acct("/linkedin/recruiter/projects"), json=body)

    def edit_hiring_project(self, project_id: str, fields: dict) -> dict:
        body = _only("edit hiring project", fields, PROJECT_FIELDS)
        if not body:
            raise UnipileError("edit hiring project: no field to change.")
        return self._request(
            "PATCH", self._acct(f"/linkedin/recruiter/projects/{seg(project_id, 'project_id')}"), json=body)

    # ---- pipeline -------------------------------------------------------

    def list_pipeline_candidates(self, project_id: str, filters: dict,
                                 cursor: Optional[str] = None, limit: Optional[int] = None) -> dict:
        body = _only("pipeline candidates", filters, PIPELINE_FIELDS)
        return without_open_addresses("list_pipeline_candidates", self._norm(self._request(
            "POST", self._acct(f"/linkedin/recruiter/projects/{seg(project_id, 'project_id')}/pipeline"),
            params=_page(cursor, limit), json=body)), listed=True)

    def save_candidate_to_pipeline(self, project_id: str, candidate_id: str, stage_id: str) -> dict:
        """Save a candidate at a stage of a project's pipeline. `candidate_id`: the candidate id (or user profile
        id) of a Recruiter result; `stage_id`: a `pipeline.stages[].id` of the project."""
        if not candidate_id or not stage_id:
            raise UnipileError("save candidate to pipeline: candidate_id and stage_id required "
                               "(the stage id is read on the hiring project's pipeline).")
        return self._request(
            "POST",
            self._acct(f"/linkedin/recruiter/projects/{seg(project_id, 'project_id')}/pipeline/candidate/save"),
            json={"stage_id": stage_id, "candidate_id": candidate_id})

    # ---- talent pool ----------------------------------------------------

    def list_talent_pool_applicants(self, project_id: str, filters: dict,
                                    cursor: Optional[str] = None, limit: Optional[int] = None) -> dict:
        body = _only("talent pool applicants", filters, APPLICANT_FIELDS)
        return without_open_addresses("list_talent_pool_applicants", self._norm(self._request(
            "POST", self._acct(f"/linkedin/recruiter/projects/{seg(project_id, 'project_id')}/talent-pool/applicants"),
            params=_page(cursor, limit), json=body)), listed=True)

    def list_talent_pool_apply_starters(self, project_id: str, filters: dict,
                                        cursor: Optional[str] = None, limit: Optional[int] = None) -> dict:
        body = _only("talent pool apply starters", filters, APPLICANT_FIELDS)
        return without_open_addresses("list_talent_pool_apply_starters", self._norm(self._request(
            "POST", self._acct(f"/linkedin/recruiter/projects/{seg(project_id, 'project_id')}/talent-pool/apply-starters"),
            params=_page(cursor, limit), json=body)), listed=True)

    def get_talent_pool_applicant(self, project_id: str, applicant_id: str) -> dict:
        """One applicant. `applicant_id` is the applicant's Profile ID (`profile.id` of an applicants item)."""
        return without_open_addresses("get_talent_pool_applicant", self._request(
            "GET", self._acct(f"/linkedin/recruiter/projects/{seg(project_id, 'project_id')}"
                              f"/talent-pool/applicants/{seg(applicant_id, 'applicant_id')}")))

    def talent_pool_resume_url(self, project_id: str, applicant_profile_id: str) -> str:
        """The address of an applicant's resume (a file, behind the API key): the caller downloads it with the
        key. `applicant_profile_id` is the applicant's Profile ID (`profile.id`, `AEM…`). No call."""
        if not applicant_profile_id:
            raise UnipileError("talent pool resume: applicant_profile_id required.")
        return (f"{self.base_url}"
                + self._acct(f"/linkedin/recruiter/projects/{seg(project_id, 'project_id')}"
                             f"/talent-pool/applicants/{seg(applicant_profile_id, 'applicant_profile_id')}/resume"))

    def search_talent_pool(self, project_id: str, filters: dict,
                           cursor: Optional[str] = None, limit: Optional[int] = None) -> dict:
        """People search inside a project's talent pool. `filters`: the people search fields, plus
        `channel_id` (required), the id of the project's RECRUITER_SEARCH channel
        (`talent_pool.channels[].id`)."""
        body = _only("talent pool search", filters, TALENT_POOL_SEARCH_FIELDS)
        writes = sorted(k for k in body if k in SEARCH_WRITES)
        if writes:
            raise UnipileError(f"talent pool search: {', '.join(writes)} would save on the Recruiter account: a "
                               "search only reads.")
        if not body.get("channel_id"):
            raise UnipileError("talent pool search: channel_id required (the project's RECRUITER_SEARCH "
                               "channel).")
        return without_open_addresses("search_talent_pool", self._norm(self._request(
            "POST", self._acct(f"/linkedin/recruiter/projects/{seg(project_id, 'project_id')}/talent-pool/search"),
            params=_page(cursor, limit), json=body)), listed=True)

    # ---- InMail ---------------------------------------------------------

    def send_recruiter_inmail(self, attendee_id: str, text: str, inbox: str, recruiter: dict) -> dict:
        """Start a Recruiter conversation (InMail by default, or email with `send_as` EMAIL) in `inbox`, an id
        from `list_inboxes`: `POST /inboxes/{inbox}/chats/send` with `specifics.linkedin.recruiter`
        (`subject` and `signature` required). `attendee_id` is the `id` of a Recruiter search result, passed
        unchanged. Spends an InMail credit when sent as InMail."""
        if not inbox:
            raise UnipileError("recruiter InMail: inbox required (an inbox id of the account).")
        if not attendee_id:
            raise UnipileError("recruiter InMail: attendee_id required.")
        options = _only("recruiter InMail", recruiter, INMAIL_FIELDS)
        missing = [k for k in ("subject", "signature") if not options.get(k)]
        if missing:
            raise UnipileError(f"recruiter InMail: {', '.join(missing)} required.")
        blank = [k for k, v in (("text", text), ("subject", options["subject"]), ("signature", options["signature"]))
                 if not str(v or "").strip()]
        if blank:
            raise UnipileError(f"recruiter InMail: {', '.join(blank)} is blank.")
        if options.get("email") and options.get("send_as") != "EMAIL":
            raise UnipileError("recruiter InMail: email goes with send_as EMAIL only.")
        body = {"users_ids": attendee_id, "text": text,
                "specifics": {"linkedin": {"recruiter": options}}}
        return self._request("POST", self._acct(f"/inboxes/{seg(inbox, 'inbox')}/chats/send"), json=body)

    # ---- sessions -------------------------------------------------------

    def sign_out_recruiter_session(self) -> dict:
        """Sign out of the current Recruiter session of the selected contract. Unipile answers 204."""
        self._request("POST", self._acct("/linkedin/recruiter/sessions/sign-out"))
        return {"signed_out": "current_session"}

    def sign_out_other_recruiter_sessions(self) -> dict:
        """Sign out of every OTHER session of the Recruiter seat, keeping this one: the cure for a session
        conflict (another browser on the same seat). Unipile answers 204."""
        self._request("POST", self._acct("/linkedin/recruiter/sessions/sign-out-others"))
        return {"signed_out": "other_sessions"}
