"""LinkedIn Recruiter : chaque requête du client tenue contre l'extrait de la référence Unipile v2.

L'extrait (`fixtures/unipile_v2_recruiter_openapi_subset.json`, écrit par `tests/unipile_recruiter_extrait.py`) liste
les opérations qui font « tous les endpoints Recruiter » : chaque chemin qui contient `/recruiter/`, et celles qui
servent un siège Recruiter hors de ce chemin. Chaque opération est appelée par le client (`CALLS`) ou écartée avec sa
raison (`SKIPPED`), jamais oubliée.

Pour chaque appel, la requête envoyée est capturée, puis jugée contre l'opération : méthode, chemin, chaque paramètre
de query contre son schéma, et le corps contre le schéma du corps rendu STRICT (`additionalProperties: false` à
chaque niveau, faute de quoi `{}` et une faute de frappe passeraient), puis chaque champ voulu présent. Les énumérés
des appels sont ceux de la référence, lus dans l'extrait.
"""
from __future__ import annotations

import copy
import re
import sys
from pathlib import Path
from unittest import mock

import jsonschema
import pytest
import yaml

from fabrique.descriptions import CONNECTORS
from oto.tools.unipile import client as unipile_client
from oto.tools.unipile import open_addresses
from oto.tools.unipile._api import recruiter, recruiter_jobs
from oto.tools.unipile._api.profiles import PROFILE_VARIANTS
from oto.tools.unipile._api.recruiter import _RecruiterMixin
from oto.tools.unipile._api.recruiter_jobs import _RecruiterJobsMixin
from oto.tools.unipile.client import UnipileClient, UnipileError

sys.path.insert(0, str(Path(__file__).parent))
import unipile_recruiter_extrait as extrait  # noqa: E402

ACCOUNT = "acc_0"
BASE = f"https://api.unipile.com/v2/{ACCOUNT}"
SPEC = extrait.charger()
OPS = SPEC["operations"]
LINKEDIN = CONNECTORS / "linkedin_unipile" / "connector.yaml"


def _enum(op: str, *path: str) -> list:
    """Les valeurs d'un énuméré du corps de `op`, lues dans l'extrait (`items` traversés)."""
    node = OPS[op]["requestBody"]
    for key in path:
        node = node["properties"][key] if "properties" in node else node["items"]["properties"][key]
    while "items" in node:
        node = node["items"]
    return node["enum"]


def _query_enum(op: str, name: str) -> list:
    schema = next(p["schema"] for p in OPS[op]["parameters"] if p["name"] == name)
    return (schema.get("items") or schema)["enum"]


PEOPLE = "performRecruiterPeopleSearch"
JOB = {
    "job_title": {"id": "9", "name": "Data engineer"},
    "company": {"id": "1441", "name": "Sample Co"},
    "workplace_type": _enum("createRecruiterJobPostingDraftInExistingProject", "workplace_type")[0],
    "location": "105015875",
    "employment_status": _enum("createRecruiterJobPostingDraftInExistingProject", "employment_status")[0],
    "seniority_level": _enum("createRecruiterJobPostingDraftInExistingProject", "seniority_level")[3],
    "description": "x" * 200,
    "industry": ["4"],
    "job_function": ["ENG"],
    "apply_method": {"method": "linkedin", "notification_email": "jobs@example.test", "resume_required": True},
}
RECRUITER_FILTERS = {
    "spotlights": ["OPEN_TO_WORK"],
    "job_title": [{"name": "Data engineer", "id": "9", "priority": "MUST_HAVE", "preferences": "OPEN_TO_WORK"}],
    "occupation": [{"name": "Software engineering", "preferences": "OPEN_TO_WORK"}],
    "seniority": ["SENIOR"],
    "years_of_experience": {"min": 3, "max": 10},
    "hide_previously_viewed": {"timespan": "PAST_MONTH"},
}

# operationId → (appel du client, champs du corps voulus, paramètres de query voulus).
CALLS = {
    "performRecruiterPeopleSearch": (
        lambda c: c.search(api="recruiter", keywords="data engineer", location=["105015875"], company=["1441"],
                           industry={"include": ["4"]}, network_distance=[2],
                           skills={"include": ["1234"], "exclude": ["5678"]}, recruiter_filters=RECRUITER_FILTERS),
        {"keywords", "location", "current_company", "industry", "network_distance", "skills", *RECRUITER_FILTERS},
        set()),
    "performRecruiterSearchFromUrl": (
        lambda c: c.search(api="recruiter", url="https://www.linkedin.com/talent/search?searchContextId=x"),
        {"url"}, set()),
    "getRecruiterSearchParameters": (
        lambda c: c.recruiter_search_parameters(type="JOB_TITLE", source="PIPELINE", keywords="data",
                                                project_id="p-0", stage_id="s-0", limit=10, cursor="cur"),
        {"source", "type", "keywords", "project_id", "stage_id"}, {"limit", "cursor"}),
    "getRecruiterHiringProjectList": (
        lambda c: c.list_hiring_projects(cursor="cur", limit=10, status=["ACTIVE"],
                                         sort_by=_query_enum("getRecruiterHiringProjectList", "sort_by")[0],
                                         keywords="data"),
        set(), {"cursor", "limit", "status", "sort_by", "keywords"}),
    "getRecruiterHiringProject": (lambda c: c.get_hiring_project("p-0"), set(), set()),
    "createRecruiterHiringProject": (
        lambda c: c.create_hiring_project({"name": "Data team", "visibility": "PRIVATE", "description": "x",
                                           "company": {"id": "1441"}, "job_title": {"id": "9", "name": "DE"},
                                           "location": "105015875", "seniority_level": "DIRECTOR",
                                           "employment_status": "FULL_TIME", "industry": ["4"],
                                           "job_function": ["ENG"]}),
        set(recruiter.PROJECT_FIELDS), set()),
    "editRecruiterHiringProject": (
        lambda c: c.edit_hiring_project("p-0", {"name": "Data team 2", "visibility": "PUBLIC"}),
        {"name", "visibility"}, set()),
    "getRecruiterPipelineCandidates": (
        lambda c: c.list_pipeline_candidates("p-0", {
            "keywords": "data", "stage_id": "s-0", "sort_by": "LAST_MODIFIED",
            "spotlights": _enum("getRecruiterPipelineCandidates", "spotlights"),
            "skills": ["1234"], "years_of_experience": [{"min": 1, "max": 5}]}, cursor="cur", limit=25),
        {"keywords", "stage_id", "sort_by", "spotlights", "skills", "years_of_experience"}, {"cursor", "limit"}),
    "saveRecruiterCandidateToPipeline": (
        lambda c: c.save_candidate_to_pipeline("p-0", candidate_id="AEMAAB1x2y3", stage_id="s-0"),
        {"stage_id", "candidate_id"}, set()),
    "getRecruiterTalentPoolApplicants": (
        lambda c: c.list_talent_pool_applicants("p-0", {
            "keywords": "data", "sort_by": "NEWEST_FIRST",
            "spotlights": _enum("getRecruiterTalentPoolApplicants", "spotlights"),
            "location": ["105015875"], "company": {"include": ["1441"]}, "network_distance": [1, "GROUP"],
            "spoken_language_proficiency": "NATIVE_OR_BILINGUAL"}, cursor="cur", limit=25),
        {"keywords", "sort_by", "spotlights", "location", "company", "network_distance",
         "spoken_language_proficiency"}, {"cursor", "limit"}),
    "getRecruiterTalentPoolApplyStarters": (
        lambda c: c.list_talent_pool_apply_starters("p-0", {"sort_by": "ALPHABETICAL",
                                                            "spotlights": ["OPEN_TO_WORK"]}, limit=10),
        {"sort_by", "spotlights"}, {"limit"}),
    "getRecruiterApplicantById": (lambda c: c.get_talent_pool_applicant("p-0", "a-0"), set(), set()),
    "performRecruiterPeopleSearchFromTalentPool": (
        lambda c: c.search_talent_pool("p-0", {"channel_id": "ch-0", "keywords": "data",
                                               "spotlights": ["OPEN_TO_WORK", "INTERESTED_IN_YOUR_COMPANY"],
                                               "workplace_type": ["REMOTE"]}, cursor="cur", limit=25),
        {"channel_id", "keywords", "spotlights", "workplace_type"}, {"cursor", "limit"}),
    "startChatFromInbox": (
        lambda c: c.send_recruiter_inmail("AEMAAB1x2y3", "Hello", inbox="INBOX-0", recruiter={
            "subject": "Data engineer role", "signature": "Jane", "visibility": "PROJECT",
            "intent": "HIRE_FOR_OWN_COMPANY", "send_as": "INMAIL", "channel_type": "RECRUITER_SEARCH",
            "follow_up": {"subject": "Following up", "text": "Any thoughts?", "scheduled_for": {"days": 3}}}),
        {"users_ids", "text", "specifics"}, set()),
    "signOutRecruiterSession": (lambda c: c.sign_out_recruiter_session(), set(), set()),
    "signOutOtherRecruiterSessions": (lambda c: c.sign_out_other_recruiter_sessions(), set(), set()),
    "getRecruiterJobPostingList": (
        lambda c: c.list_recruiter_job_postings(state=["OPEN", "DRAFT"], sort_by="CHRONOLOGICAL",
                                                location=["105015875"], job_poster=["seat-0"],
                                                contract=["ct-0"], workplace_type=["REMOTE"], cursor="cur",
                                                limit=10),
        set(), {"state", "sort_by", "location", "job_poster", "contract", "workplace_type", "cursor", "limit"}),
    "getRecruiterJobPostingById": (lambda c: c.get_recruiter_job_posting("j-0"), set(), set()),
    "getRecruiterJobPostingByProjectId": (lambda c: c.get_project_job_posting("p-0"), set(), set()),
    "createRecruiterJobPostingDraftInExistingProject": (
        lambda c: c.create_recruiter_job_posting("p-0", JOB), set(JOB), set()),
    "createRecruiterJobPostingDraftInNewProject": (
        lambda c: c.create_recruiter_job_posting_in_new_project(dict(JOB, project_name="Data team")),
        set(JOB) | {"project_name"}, set()),
    "editRecruiterJobPosting": (
        lambda c: c.edit_recruiter_job_posting("p-0", "j-0", {"description": "y" * 200,
                                                              "salary": {"currency": "EUR",
                                                                         "pay_frequency": "YEARLY",
                                                                         "min": 50000, "max": 70000}}),
        {"description", "salary"}, set()),
    "publishRecruiterJobPosting": (
        lambda c: c.publish_recruiter_job_posting("p-0", "j-0", mode="PROMOTED",
                                                  budget={"currency": "EUR", "amount": 20, "scope": "DAILY"}),
        {"mode", "budget"}, set()),
    "closeRecruiterJobPosting": (lambda c: c.close_recruiter_job_posting("p-0", "j-0"), set(), set()),
    "getRecruiterJobPostingBudget": (lambda c: c.get_recruiter_job_posting_budget("p-0", "j-0"), set(), set()),
    "getRecruiterJobSlotsCredits": (lambda c: c.recruiter_job_slots_credits(), set(), set()),
    "verifyRecruiterCompanyMemberIdentity": (
        lambda c: c.verify_recruiter_company_email("1441", "jane@example.test"), {"email"}, set()),
    "submitRecruiterOtpCode": (
        lambda c: c.submit_recruiter_company_otp("1441", "jane@example.test", "123456", "chal-0"),
        {"email", "code", "challenge_id"}, set()),
    "getAvailableContracts": (lambda c: c.list_contracts(), set(), set()),
    "selectContract": (lambda c: c.select_contract("ct-0"), set(), set()),
    "getInmailCredits": (lambda c: c.inmail_balance(service="recruiter"), set(), {"service"}),
    "getUserProfile": (lambda c: c.get_profile("AEMAAB1x2y3", variant="linkedin_recruiter"),
                       set(), {"variant"}),
    "getInboxesList": (lambda c: c.list_inboxes(), set(), set()),
    "getInboxChatsList": (lambda c: c.list_chats(inbox="INBOX-0", limit=20, cursor="cur"),
                          set(), {"limit", "cursor"}),
}
# Les opérations de la liste qu'aucune méthode n'appelle, et pourquoi.
SKIPPED = {
    "getRecruiterApplicantResume": "a file, not JSON: `talent_pool_resume_url` gives its address, which the host "
                                   "downloads with the key (no request here, checked below)",
    "startChat": "the flat route answers 501 for LinkedIn, an inbox provider: a Recruiter conversation starts "
                 "in an inbox (`startChatFromInbox`)",
}


def _strict(schema):
    """Le schéma, fermé à chaque niveau qui déclare ses propriétés."""
    schema = copy.deepcopy(schema)

    def close(node):
        if isinstance(node, dict):
            if "properties" in node and "additionalProperties" not in node:
                node["additionalProperties"] = False
            for value in node.values():
                close(value)
        elif isinstance(node, list):
            for value in node:
                close(value)
    close(schema)
    return schema


class _Answer:
    status_code = 200
    headers: dict = {}

    def __init__(self, body=None, status: int = 200):
        self._body = {} if body is None else body
        self.status_code = status
        self.text = "" if body is None and status == 204 else "{}"
        self.reason = "x"

    def json(self):
        return copy.deepcopy(self._body)


def _sent(call, answer=None, status=200):
    sent = []

    def request(self, method, url, **kwargs):
        sent.append({"method": method, "url": url, "params": kwargs.get("params"), "json": kwargs.get("json")})
        return _Answer(answer, status)

    with mock.patch.object(unipile_client.requests.Session, "request", request):
        returned = call(UnipileClient(api_key="k", account_id=ACCOUNT))
    return sent, returned


def _path_matches(template: str, url: str) -> bool:
    pattern = re.sub(r"\\\{[^}]+\\\}", "[^/]+", re.escape(BASE + template))
    return re.fullmatch(pattern, url) is not None


def test_every_operation_of_the_list_is_called_or_skipped_with_a_reason():
    assert set(CALLS) | set(SKIPPED) == set(OPS)
    assert not set(CALLS) & set(SKIPPED)
    for op, path in ((k, v["path"]) for k, v in OPS.items()):
        assert "/recruiter/" in path or op in extrait.HORS_CHEMIN, op


def test_the_list_is_every_recruiter_path_of_the_reference():
    recruiter_ops = {k for k, v in OPS.items() if "/recruiter/" in v["path"]}
    assert len(recruiter_ops) == 28
    assert SPEC["info"]["version"] == "2.85.0"


@pytest.mark.parametrize("op", sorted(CALLS))
def test_each_request_follows_the_reference(op):
    call, body_keys, query_keys = CALLS[op]
    spec = OPS[op]
    answer = None if "204" in spec["responses"] else {}
    sent, _ = _sent(call, answer, 204 if "204" in spec["responses"] else 200)
    assert len(sent) == 1, op
    request = sent[0]
    assert request["method"] == spec["method"], op
    assert _path_matches(spec["path"], request["url"]), (op, request["url"])
    query = {p["name"]: p for p in spec["parameters"] if p["in"] == "query"}
    params = request["params"] or {}
    assert set(params) <= set(query), (op, set(params) - set(query))
    assert query_keys <= set(params), (op, query_keys - set(params))
    for name, value in params.items():
        jsonschema.validate(value, query[name]["schema"])
    for name, p in query.items():
        assert not p["required"] or name in params, (op, name)
    schema = spec["requestBody"]
    if schema is None:
        assert request["json"] is None, op
    else:
        if spec["requestBodyRequired"]:
            assert request["json"] is not None, op
        jsonschema.validate(request["json"] if request["json"] is not None else {}, _strict(schema))
        assert body_keys <= set(request["json"] or {}), (op, body_keys - set(request["json"] or {}))


def test_the_open_to_work_search_sends_the_spotlight_and_the_preferences():
    sent, _ = _sent(CALLS[PEOPLE][0])
    body = sent[0]["json"]
    assert "OPEN_TO_WORK" in _enum(PEOPLE, "spotlights")
    assert body["spotlights"] == ["OPEN_TO_WORK"]
    assert "OPEN_TO_WORK" in _enum(PEOPLE, "job_title", "preferences")
    assert body["job_title"][0]["preferences"] == "OPEN_TO_WORK"
    # A (par défaut) : la forme prouvée sur un vrai siège Recruiter — l'id de compétence sous `name`.
    # Elle passe le schéma strict (`name` est une chaîne), mais la référence y attend le libellé :
    # prouvée en production, divergente de la référence sur le sens de `name`.
    assert body["location"] == [{"id": "105015875"}]
    assert body["skills"] == [{"name": "1234"}, {"name": "5678", "priority": "DOESNT_HAVE"}]


def test_the_recruiter_filters_are_refused_where_they_do_not_apply_and_never_twice():
    for kwargs in ({"api": "classic"}, {"api": "sales_navigator"}, {"api": "recruiter", "category": "companies"},
                   {"api": "recruiter", "url": "https://www.linkedin.com/talent/search"}):
        sent, _ = _sent(lambda c: pytest.raises(UnipileError, c.search, recruiter_filters={"spotlights": ["X"]},
                                                **kwargs))
        assert sent == [], kwargs
    sent, _ = _sent(lambda c: pytest.raises(UnipileError, c.search, api="recruiter", keywords="x",
                                            recruiter_filters={"keywords": "y"}))
    assert sent == []
    sent, _ = _sent(lambda c: pytest.raises(UnipileError, c.search, api="recruiter",
                                            recruiter_filters={"spotlight": ["OPEN_TO_WORK"]}))
    assert sent == []
    # Un lieu avec sa préférence passe par les filtres quand l'argument `location` est absent.
    sent, _ = _sent(lambda c: c.search(api="recruiter", recruiter_filters={
        "location": [{"id": "105015875", "preferences": "OPEN_TO_RELOCATE_ONLY"}]}))
    assert sent[0]["json"]["location"][0]["preferences"] == "OPEN_TO_RELOCATE_ONLY"


@pytest.mark.parametrize("fields, op", [
    (recruiter.PEOPLE_SEARCH_FIELDS, "performRecruiterPeopleSearch"),
    (recruiter.TALENT_POOL_SEARCH_FIELDS, "performRecruiterPeopleSearchFromTalentPool"),
    (recruiter.APPLICANT_FIELDS, "getRecruiterTalentPoolApplicants"),
    (recruiter.APPLICANT_FIELDS, "getRecruiterTalentPoolApplyStarters"),
    (recruiter.PIPELINE_FIELDS, "getRecruiterPipelineCandidates"),
    (recruiter.PROJECT_FIELDS, "createRecruiterHiringProject"),
    (recruiter.PROJECT_FIELDS, "editRecruiterHiringProject"),
    (recruiter_jobs.JOB_FIELDS, "editRecruiterJobPosting"),
    (recruiter_jobs.JOB_FIELDS, "createRecruiterJobPostingDraftInExistingProject"),
    (recruiter_jobs.JOB_FIELDS + ("project_name",), "createRecruiterJobPostingDraftInNewProject"),
])
def test_the_field_lists_are_the_reference(fields, op):
    assert set(fields) == set(OPS[op]["requestBody"]["properties"]), op
    assert len(fields) == len(set(fields))


def test_the_required_fields_are_the_reference():
    assert set(recruiter_jobs.JOB_REQUIRED) == set(
        OPS["createRecruiterJobPostingDraftInExistingProject"]["requestBody"]["required"])
    inmail = OPS["startChatFromInbox"]["requestBody"]["properties"]["specifics"]["properties"]["linkedin"][
        "properties"]["recruiter"]
    assert set(recruiter.INMAIL_FIELDS) == set(inmail["properties"])
    assert set(inmail["required"]) == {"subject", "signature"}
    variant = next(p for p in OPS["getUserProfile"]["parameters"] if p["name"] == "variant")["schema"]
    assert set(PROFILE_VARIANTS) == set(next(s["enum"] for s in variant["allOf"] if "enum" in s))
    publish = OPS["publishRecruiterJobPosting"]["requestBody"]["anyOf"]
    assert set(recruiter_jobs.PUBLISH_MODES) == {m for b in publish for m in b["properties"]["mode"]["enum"]}


def test_the_resume_is_an_address_under_the_account_never_a_request():
    sent, url = _sent(lambda c: c.talent_pool_resume_url("p-0", "AEMAAB1x2y3"))
    assert sent == []
    assert _path_matches(OPS["getRecruiterApplicantResume"]["path"], url)
    assert url.endswith("/talent-pool/applicants/AEMAAB1x2y3/resume")


@pytest.mark.parametrize("call", [
    lambda c: c.save_candidate_to_pipeline("p-0", "AEM", ""),
    lambda c: c.member_action("AEM", api="recruiter", action="addCandidateToPipeline", hiring_project_id="p-0"),
    lambda c: c.search_talent_pool("p-0", {"keywords": "x"}),
    lambda c: c.send_recruiter_inmail("AEM", "Hi", inbox="", recruiter={"subject": "s", "signature": "x"}),
    lambda c: c.send_recruiter_inmail("AEM", "Hi", inbox="INBOX-0", recruiter={"subject": "s"}),
    lambda c: c.send_recruiter_inmail("AEM", "Hi", inbox="INBOX-0",
                                      recruiter={"subject": "s", "signature": "x", "project_id": "p"}),
    lambda c: c.publish_recruiter_job_posting("p-0", "j-0", mode="FREE", budget={"amount": 1}),
    lambda c: c.publish_recruiter_job_posting("p-0", "j-0", mode="PAID"),
    lambda c: c.publish_recruiter_job_posting("p-0", "j-0", mode="PROMOTED", budget={**BUDGET, "amount": -1}),
    lambda c: c.publish_recruiter_job_posting("p-0", "j-0", mode="PROMOTED", budget={**BUDGET, "currency": "zz?"}),
    lambda c: c.send_recruiter_inmail("AEM", "  ", inbox="INBOX-0", recruiter={"subject": "s", "signature": "x"}),
    lambda c: c.send_recruiter_inmail("AEM", "Hi", inbox="INBOX-0", recruiter={
        "subject": "s", "signature": "x", "email": "a@example.test"}),
    lambda c: c.create_recruiter_job_posting("p-0", {"description": "x"}),
    lambda c: c.create_recruiter_job_posting_in_new_project(JOB),
    lambda c: c.create_hiring_project({"name": "x"}),
    lambda c: c.edit_hiring_project("p-0", {}),
    lambda c: c.recruiter_search_parameters(type="SKILL", source="APPLICANTS"),
    lambda c: c.recruiter_search_parameters(type="SKILL", source="SEARCH", stage_id="s-0"),
    lambda c: c.get_profile("x", variant="recruiter"),
])
def test_what_would_fail_upstream_is_refused_before_any_call(call):
    sent, _ = _sent(lambda c: pytest.raises(UnipileError, call, c))
    assert sent == []


def test_the_pipeline_action_saves_with_the_stage_id_and_the_candidate_id():
    sent, _ = _sent(lambda c: c.member_action("AEMAAB1x2y3", api="recruiter", action="addCandidateToPipeline",
                                              hiring_project_id="p-0", stage="s-0"))
    assert sent[0]["json"] == {"stage_id": "s-0", "candidate_id": "AEMAAB1x2y3"}
    assert sent[0]["url"] == f"{BASE}/linkedin/recruiter/projects/p-0/pipeline/candidate/save"


def test_an_error_keeps_unipile_status_and_type():
    body = {"status": 409, "type": "errors/session_conflict", "title": "Session conflict",
            "detail": f"Another session uses the seat of {ACCOUNT}."}
    sent, raised = _sent(lambda c: pytest.raises(UnipileError, c.recruiter_job_slots_credits), body, 409)
    error = raised.value
    assert error.status_code == 409
    assert error.body["type"] == "errors/session_conflict"
    assert "errors/session_conflict" in str(error) and ACCOUNT not in str(error)
    assert ACCOUNT not in str(error.body)


@pytest.mark.parametrize("body, kept", [
    ({"status": 422, "type": f"errors/x-{ACCOUNT}", "title": "Refused", "detail": "jane@example.test",
      "errors": [{"seen": [ACCOUNT, "Jane Doe"]}]}, {"type": "errors/x-<account>", "title": "Refused", "status": 422}),
    ({"title": {"name": "Jane Doe"}, "status": 422}, {"status": 422}),
    ({"detail": "jane@example.test"}, None),
    (["Jane Doe"], None),
])
def test_an_error_keeps_the_type_title_and_status_of_its_body_alone(body, kept):
    _, raised = _sent(lambda c: pytest.raises(UnipileError, c.recruiter_job_slots_credits), body, 422)
    assert raised.value.body == kept


def _open_paths(schema, prefix=()):
    """Les clés d'une réponse qui portent une adresse ouverte sans connexion, par leur chemin."""
    out = set()
    if not isinstance(schema, dict):
        return out
    for key in ("anyOf", "oneOf", "allOf"):
        for sub in schema.get(key, []):
            out |= _open_paths(sub, prefix)
    if "items" in schema:
        out |= _open_paths(schema["items"], prefix)
    for name, sub in (schema.get("properties") or {}).items():
        if name.endswith("picture_url") or name in ("logo_url", "tracking_pixel_url", "image_url"):
            out.add(".".join(prefix + (name,)))
        out |= _open_paths(sub, prefix + (name,))
    return out


# Fonction de `open_addresses` → opération, et si la réponse est une liste (`data`).
STRIPPED = {
    "get_hiring_project": ("getRecruiterHiringProject", False),
    "list_hiring_projects": ("getRecruiterHiringProjectList", True),
    "list_pipeline_candidates": ("getRecruiterPipelineCandidates", True),
    "list_talent_pool_applicants": ("getRecruiterTalentPoolApplicants", True),
    "list_talent_pool_apply_starters": ("getRecruiterTalentPoolApplyStarters", True),
    "get_talent_pool_applicant": ("getRecruiterApplicantById", False),
    "search_talent_pool": ("performRecruiterPeopleSearchFromTalentPool", True),
    "search_recruiter_people": ("performRecruiterPeopleSearch", True),
    "get_recruiter_job_posting": ("getRecruiterJobPostingById", False),
    "get_project_job_posting": ("getRecruiterJobPostingByProjectId", False),
    "get_profile": ("getUserProfile", False),
}


@pytest.mark.parametrize("function", sorted(STRIPPED))
def test_every_open_address_of_a_recruiter_answer_is_stripped(function):
    op, listed = STRIPPED[function]
    response = OPS[op]["responses"].get("200") or OPS[op]["responses"]["201"]
    target = response["properties"]["data"] if listed else response
    assert _open_paths(target) <= set(open_addresses.OPEN_ADDRESS_FIELDS[function]), function


def test_the_answers_without_open_addresses_carry_none():
    for op in ("getRecruiterJobPostingList", "getRecruiterSearchParameters", "getRecruiterJobPostingBudget",
               "getRecruiterJobSlotsCredits", "getInmailCredits", "getAvailableContracts"):
        response = OPS[op]["responses"]["200"]
        assert not _open_paths(response), op


# --- la description ------------------------------------------------------------------------------------------------

# Ce que le format ne sait pas dire, nommé dans l'en-tête de la description.
NOT_DESCRIBED = {"talent_pool_resume_url": "talent_pool_resume_url: the address of a resume"}


def _functions() -> dict:
    return {f["name"]: f for f in yaml.safe_load(LINKEDIN.read_text(encoding="utf-8"))["functions"]}


def _methods(mixin) -> set:
    return {n for n, v in vars(mixin).items() if callable(v) and not n.startswith("_")}


def test_each_recruiter_method_is_described_or_named():
    functions = _functions()
    methods = _methods(_RecruiterMixin) | _methods(_RecruiterJobsMixin)
    assert methods - set(functions) == set(NOT_DESCRIBED)
    header = LINKEDIN.read_text(encoding="utf-8").split("\nconnector:")[0].replace("\n# ", " ")
    for says in NOT_DESCRIBED.values():
        assert says in header


def _described(function: dict, arguments: dict):
    call = function["call"]
    path = call["path"].format(**{a: arguments[a] for a in re.findall(r"{(\w+)}", call["path"])})
    query = {api: arguments[a] for api, a in call.get("query", {}).items() if a in arguments}
    body = call.get("body")
    if isinstance(body, str):
        body = arguments.get(body, {})
    elif isinstance(body, dict):
        def fill(table):
            out = {}
            for api, a in table.items():
                if isinstance(a, dict):
                    # Un argument absent ne crée aucun parent (`corps-de-requete.md`).
                    if inner := fill(a):
                        out[api] = inner
                elif a in arguments:
                    out[api] = arguments[a]
            return out
        body = fill(body)
    return call["method"], BASE + path, query, body


REJECTION = ("reject_out_of_country_applicants", "reject_unqualified_applicants", "rejection_template",
             "send_rejection_notification")


def _client_arguments(name: str, arguments: dict) -> dict:
    """Les arguments d'une fonction décrite, tels que la méthode du client les prend : les options d'un InMail sont
    décrites une à une, pour que la confirmation les nomme, et le client les prend en un objet `recruiter` ; de même les
    champs modifiés d'une offre, qu'il prend en un objet `fields`."""
    if name == "edit_recruiter_job_posting":
        ids = {k: v for k, v in arguments.items() if k in ("project_id", "job_id")}
        fields = {k: v for k, v in arguments.items() if k not in ids}
        rejection = {k: fields.pop(k) for k in REJECTION if k in fields}
        if rejection:
            fields["rejection_settings"] = rejection
        # `required` ne nomme aucun champ : `minProperties` en exige un.
        return {**ids, "fields": fields}
    if name != "send_recruiter_inmail":
        return arguments
    options = {k: v for k, v in arguments.items() if k in recruiter.INMAIL_FIELDS}
    later = {k: v for k, v in arguments.items() if k.startswith("follow_up_")}
    rest = {k: v for k, v in arguments.items() if k not in options and k not in later}
    if later:
        options["follow_up"] = {k.removeprefix("follow_up_"): v for k, v in later.items()}
    return {**rest, "recruiter": options}


@pytest.mark.parametrize("name", sorted((_methods(_RecruiterMixin) | _methods(_RecruiterJobsMixin))
                                        - set(NOT_DESCRIBED)))
def test_each_recruiter_function_sends_what_the_client_sends(name):
    function = _functions()[name]
    params = set(_client_arguments(name, dict.fromkeys(function["input"]["properties"])))
    import inspect
    signature = inspect.signature(getattr(UnipileClient, name))
    assert params == {p for p in signature.parameters if p != "self"}, name
    required = {p for p, v in signature.parameters.items() if p != "self" and v.default is inspect.Parameter.empty}
    assert set(_client_arguments(name, dict.fromkeys(function["input"].get("required", [])))) == required, name
    for example in function["examples"]:
        jsonschema.validate(example["input"], function["input"])
        sent, _ = _sent(lambda c: getattr(c, name)(**_client_arguments(name, example["input"])), None, 200)
        assert len(sent) == 1, name
        request = sent[0]
        assert (request["method"], request["url"], request["params"] or {}, request["json"]) == \
            _described(function, example["input"]), (name, example["title"])


# Ce qui se confirme avant de partir : de l'argent, un crédit InMail, un email, une offre en ligne qui change (des
# candidats peuvent être refusés et prévenus) ou qui ferme, une session.
SENSITIVE = {"send_recruiter_inmail": "send", "publish_recruiter_job_posting": "send",
             "edit_recruiter_job_posting": "send", "verify_recruiter_company_email": "send",
             "close_recruiter_job_posting": "destroy", "sign_out_recruiter_session": "destroy",
             "sign_out_other_recruiter_sessions": "destroy",
             "submit_recruiter_company_otp": "send"}


def test_what_spends_or_ends_something_is_confirmed_first():
    functions = _functions()
    for name in (_methods(_RecruiterMixin) | _methods(_RecruiterJobsMixin)) - set(NOT_DESCRIBED):
        function = functions[name]
        if name in SENSITIVE:
            assert function["class"] == "sensitive" and function["effect"] == SENSITIVE[name], name
            assert function["confirm"]["summary"], name
        else:
            assert function["class"] in ("read", "write") and "confirm" not in function, name


def test_the_confirmation_names_what_goes_out_and_what_it_costs():
    functions = _functions()
    inmail = functions["send_recruiter_inmail"]
    later = {"follow_up_subject", "follow_up_text", "follow_up_scheduled_for"}
    properties = set(inmail["input"]["properties"])
    assert (set(recruiter.INMAIL_FIELDS) - {"follow_up"}) | later <= properties and "follow_up" not in properties
    given = inmail["examples"][0]["input"]
    jsonschema.validate(given, inmail["input"])
    assert "follow_up" not in _described(inmail, given)[3]["specifics"]["linkedin"]["recruiter"]
    for alone in ({"follow_up_text": "x"}, {"follow_up_scheduled_for": {"days": 3}}):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate({**given, **alone}, inmail["input"])


@pytest.mark.parametrize("name", sorted(SENSITIVE))
def test_the_confirmation_names_every_argument_that_goes_out(name):
    function = _functions()[name]
    named = set(re.findall(r"{(\w+)}", function["confirm"]["summary"]))
    assert named == set(function["input"].get("properties", {})), name


def test_the_fields_of_a_job_posting_are_all_arguments_of_the_edit():
    function = _functions()["edit_recruiter_job_posting"]
    fields = OPS["editRecruiterJobPosting"]["requestBody"]["properties"]
    assert set(fields["rejection_settings"]["properties"]) == set(REJECTION)
    assert set(function["input"]["properties"]) == (
        {"project_id", "job_id"} | (set(fields) - {"rejection_settings"}) | set(REJECTION))
    # Un défaut écrit ici partirait comme un changement que personne n'a demandé.
    assert not [k for k, v in function["input"]["properties"].items() if "default" in v]


INMAIL = {"attendee_id": "AEM", "text": "Hi", "inbox": "INBOX-0", "subject": "s", "signature": "x"}
PUBLISH = {"project_id": "p", "job_id": "j", "mode": "PROMOTED"}
BUDGET = {"currency": "EUR", "amount": 15, "scope": "DAILY"}


@pytest.mark.parametrize("name,given,accepted", [
    ("send_recruiter_inmail", INMAIL, True),
    ("send_recruiter_inmail", {**INMAIL, "text": " \n "}, False),
    ("send_recruiter_inmail", {**INMAIL, "subject": " "}, False),
    ("send_recruiter_inmail", {**INMAIL, "signature": " "}, False),
    ("send_recruiter_inmail", {**INMAIL, "send_as": "EMAIL", "email": "a@example.test"}, True),
    ("send_recruiter_inmail", {**INMAIL, "send_as": "INMAIL", "email": "a@example.test"}, False),
    ("send_recruiter_inmail", {**INMAIL, "email": "a@example.test"}, False),
    ("send_recruiter_inmail", {**INMAIL, "follow_up_subject": "s", "follow_up_text": "t",
                               "follow_up_scheduled_for": {"days": 3, "timezone": "Mars/Olympus"}}, False),
    ("publish_recruiter_job_posting", {**PUBLISH, "budget": BUDGET}, True),
    ("publish_recruiter_job_posting", PUBLISH, True),
    ("publish_recruiter_job_posting", {**PUBLISH, "mode": "FREE"}, True),
    ("publish_recruiter_job_posting", {**PUBLISH, "mode": "FREE", "budget": BUDGET}, False),
    ("publish_recruiter_job_posting", {**PUBLISH, "budget": {**BUDGET, "amount": -1}}, False),
    ("publish_recruiter_job_posting", {**PUBLISH, "budget": {**BUDGET, "amount": 0}}, False),
    ("publish_recruiter_job_posting", {**PUBLISH, "budget": {**BUDGET, "currency": "zz?"}}, False),
    ("edit_recruiter_job_posting", {"project_id": "p", "job_id": "j"}, False),
    ("edit_recruiter_job_posting", {"project_id": "p", "job_id": "j", "location": "1"}, True),
])
def test_what_the_input_accepts(name, given, accepted):
    assert jsonschema.Draft202012Validator(_functions()[name]["input"]).is_valid(given) is accepted


def _without_marks(node):
    """Le schéma sans ses marques `personal: true`, que la référence d'Unipile n'a pas."""
    if isinstance(node, dict):
        return {k: _without_marks(v) for k, v in node.items() if not (k == "personal" and v is True)}
    return [_without_marks(item) for item in node] if isinstance(node, list) else node


def test_the_enums_the_description_lists_are_the_reference():
    functions = _functions()
    projects = functions["list_hiring_projects"]["input"]["properties"]
    assert projects["sort_by"]["enum"] == _query_enum("getRecruiterHiringProjectList", "sort_by")
    assert projects["status"]["items"]["enum"] == _query_enum("getRecruiterHiringProjectList", "status")
    assert functions["inmail_balance"]["input"]["properties"]["service"]["enum"] == _query_enum(
        "getInmailCredits", "service")
    assert functions["get_profile"]["input"]["properties"]["variant"]["enum"] == list(PROFILE_VARIANTS)
    people = functions["search_recruiter_people"]["input"]["properties"]
    assert not set(recruiter.SEARCH_WRITES) & set(people)
    for field in set(recruiter.PEOPLE_SEARCH_FIELDS) - set(recruiter.SEARCH_WRITES) - {
            "keywords", "location", "current_company", "industry", "network_distance", "skills"}:
        expected = OPS[PEOPLE]["requestBody"]["properties"][field]
        assert _without_marks(people[field]) == expected, field


# ---- la recherche telle qu'on la fait : Open to Work + compétence + lieu + intitulé ------------

def _search_with_names(**kwargs):
    """La recherche Recruiter avec des NOMS : A (défaut) les résout par la recherche de facettes
    classique, B (`recruiter_lookup="recruiter"`) par les paramètres Recruiter ; la recherche part ensuite."""
    def answer_for(method, url, json):
        if url.endswith("/linkedin/search/parameters"):
            return {"object": "LinkedinSearchParametersList", "items": [{"id": "1001", "name": "x"}]}
        if url.endswith("/linkedin/recruiter/search/parameters"):
            return {"object": "LinkedinSearchParametersList", "data": [
                {"object": "SearchParameter", "id": f"{json['type'].lower()}-1", "name": json["keywords"]}]}
        return {"object": "LinkedinSearch", "items": [], "paging": {}}

    sent = []

    def request(self, method, url, **kw):
        sent.append({"method": method, "url": url, "params": kw.get("params"), "json": kw.get("json")})
        return _Answer(answer_for(method, url, kw.get("json")))

    with mock.patch.object(unipile_client.requests.Session, "request", request):
        UnipileClient(api_key="k", account_id=ACCOUNT).search(api="recruiter", **kwargs)
    return sent


OPEN_TO_WORK_QUERY = dict(keywords="data", skills=["Python"], location=["Paris"],
                          recruiter_filters={"spotlights": ["OPEN_TO_WORK"], "job_title": [
                              {"name": "Data engineer", "preferences": "OPEN_TO_WORK"}]})


def test_open_to_work_skill_location_title_the_proven_way():
    """A (défaut) — prouvé sur un vrai siège : ids de la recherche de facettes classique, la
    compétence par son id sous `name`. Divergence avec la référence : `name` y est le libellé."""
    sent = _search_with_names(**OPEN_TO_WORK_QUERY)
    assert [s["url"] for s in sent[:-1]] == [BASE + "/linkedin/search/parameters"] * 2
    assert sent[-1]["json"] == {
        "keywords": "data", "location": [{"id": "1001"}], "skills": [{"name": "1001"}],
        "spotlights": ["OPEN_TO_WORK"],
        "job_title": [{"name": "Data engineer", "preferences": "OPEN_TO_WORK"}]}
    jsonschema.validate(sent[-1]["json"], _strict(OPS[PEOPLE]["requestBody"]))


def test_open_to_work_skill_location_title_is_one_body_of_the_reference():
    """B — la forme de la référence, jamais exécutée sur un vrai siège."""
    sent = _search_with_names(
        recruiter_lookup="recruiter", keywords="data", skills=["Python"], location=["Paris"],
        recruiter_filters={"spotlights": ["OPEN_TO_WORK"],
                           "job_title": [{"name": "Data engineer", "preferences": "OPEN_TO_WORK"}]})
    lookups = [s for s in sent if s["url"].endswith("/search/parameters")]
    for s in lookups:
        jsonschema.validate(s["json"], _strict(OPS["getRecruiterSearchParameters"]["requestBody"]))
    search = sent[-1]
    assert search["url"] == BASE + "/linkedin/recruiter/search/people"
    assert search["json"] == {
        "keywords": "data", "location": [{"id": "location-1"}], "skills": [{"name": "Python", "id": "skill-1"}],
        "spotlights": ["OPEN_TO_WORK"],
        "job_title": [{"name": "Data engineer", "preferences": "OPEN_TO_WORK"}]}
    jsonschema.validate(search["json"], _strict(OPS[PEOPLE]["requestBody"]))


@pytest.mark.parametrize("kwargs", [
    {"company": ["Acme"], "industry": {"include": ["Tech"], "exclude": ["Bank"]},
     "skills": {"include": ["Python"], "exclude": ["PHP"]}, "network_distance": [1, 2]},
    {"company": ["1441"], "location": ["105015875"], "skills": ["Python"]},
])
@pytest.mark.parametrize("lookup", ["classic", "recruiter"])
def test_the_arguments_of_the_older_search_follow_the_reference_for_recruiter(kwargs, lookup):
    jsonschema.validate(_search_with_names(recruiter_lookup=lookup, **kwargs)[-1]["json"],
                        _strict(OPS[PEOPLE]["requestBody"]))


def test_advanced_keywords_is_refused_for_recruiter_before_any_call():
    with mock.patch.object(unipile_client.requests.Session, "request") as request:
        with pytest.raises(UnipileError, match="recruiter_filters"):
            UnipileClient(api_key="k", account_id=ACCOUNT).search(
                api="recruiter", advanced_keywords={"title": "CTO"})
    assert not request.called


@pytest.mark.parametrize("call", [
    lambda c: c.search(api="recruiter", recruiter_filters={"save_search": {"name": "x", "project_id": "p"}}),
    lambda c: c.search_talent_pool("p", {"channel_id": "c", "save_custom_filter": {"name": "x"}}),
])
def test_a_search_never_saves_on_the_account(call):
    with mock.patch.object(unipile_client.requests.Session, "request") as request:
        with pytest.raises(UnipileError, match="only reads"):
            call(UnipileClient(api_key="k", account_id=ACCOUNT))
    assert not request.called


# ---- la vue Recruiter d'un profil passe la garde d'identité ---------------------------------------

@pytest.mark.parametrize("member_id", ["ACoAAB1x2y3", "123456789", None])
@pytest.mark.parametrize("requested", ["marie-dupont", "ACoAAB1x2y3", "AEMAAB9z8y7", "123456789"])
def test_the_recruiter_view_of_a_profile_passes_the_identity_guard(requested, member_id):
    """Au format de la référence : `id` et `specifics.member_id`, formats non documentés. Demandé par
    id à travers un produit, la réponse peut nommer le membre par un autre id : seul le type est
    contrôlé. Demandé par slug, le slug l'est toujours."""
    answer = {"object": "UserProfile", "id": "AEMAAB9z8y7", "provider": "linkedin", "type": "user",
              "display_name": "Marie Dupont", "is_blocked": False, "public_identifier": "marie-dupont",
              "specifics": {} if member_id is None else {"member_id": member_id}}
    sent, returned = _sent(lambda c: c.get_profile(requested, variant="linkedin_recruiter"), answer)
    assert returned["public_identifier"] == "marie-dupont"
    assert sent[0]["params"] == {"variant": "linkedin_recruiter"}


@pytest.mark.parametrize("requested,variant", [
    ("marie-dupont", "linkedin_recruiter"),     # un slug se compare toujours
    ("ACoAAZZZ9y8x7", None),                    # sans produit, un id se compare toujours
    ("ACoAAZZZ9y8x7", "linkedin_classic"),
])
def test_a_profile_of_someone_else_is_still_rejected(requested, variant):
    answer = {"object": "UserProfile", "id": "ACoAAB1x2y3", "public_identifier": "jean-martin",
              "specifics": {"member_id": "123456789"}}
    with pytest.raises(UnipileError, match="identity_mismatch"):
        _sent(lambda c: c.get_profile(requested, variant=variant), answer)


@pytest.mark.parametrize("answer", [
    # Revue : même famille d'id que la demande (ACoA…), différent → un autre membre.
    {"object": "UserProfile", "id": "AEMAAB9z8y7", "provider_id": "ACoAZZZZZZ",
     "public_identifier": "jean-autre", "specifics": {"member_id": "ACoAZZZZZZ"}},
    {"object": "UserProfile", "id": "ACoAZZZZZZ", "public_identifier": "jean-autre"},
])
def test_through_recruiter_an_id_of_the_same_family_that_differs_is_rejected(answer):
    with pytest.raises(UnipileError, match="identity_mismatch"):
        _sent(lambda c: c.get_profile("ACoAAB1x2y3", variant="linkedin_recruiter"), answer)


def test_through_recruiter_a_numeric_id_that_differs_is_rejected():
    answer = {"object": "UserProfile", "id": "AEMAAB9z8y7", "public_identifier": "jean-autre",
              "specifics": {"member_id": "987654321"}}
    with pytest.raises(UnipileError, match="identity_mismatch"):
        _sent(lambda c: c.get_profile("123456789", variant="linkedin_recruiter"), answer)


@pytest.mark.parametrize("requested,variant,answer", [
    # Familles d'id différentes : rien à comparer, le type seul est contrôlé — accepté, et voulu.
    ("AEMAAB9z8y7", "linkedin_recruiter",
     {"object": "UserProfile", "provider_id": "ACoAAB1x2y3", "public_identifier": "marie-dupont"}),
    ("ACoAAB1x2y3", "linkedin_sales_navigator",
     {"object": "UserProfile", "id": "ACwAAB1x2y3", "public_identifier": "marie-dupont"}),
])
def test_through_a_product_an_id_of_another_family_only_is_accepted(requested, variant, answer):
    _, returned = _sent(lambda c: c.get_profile(requested, variant=variant), answer)
    assert returned["public_identifier"] == "marie-dupont"
    assert returned["identity_verified"] is False and "never send a message" in returned["identity_note"]


@pytest.mark.parametrize("requested,variant,answer,verified", [
    ("ACoAAB1x2y3", "linkedin_recruiter", {"object": "UserProfile", "id": "AEMAAB9z8y7", "provider_id": "ACoAAB1x2y3"}, True),
    ("ACoAAB1x2y3", None, {"object": "UserProfile", "id": "ACoAAB1x2y3"}, True),
    ("marie-dupont", "linkedin_recruiter", {"object": "UserProfile", "id": "AEMAAB9z8y7", "public_identifier": "marie-dupont"}, True),
    ("ACoAAB1x2y3", "linkedin_recruiter", {"object": "UserProfile", "id": "AEMAAB9z8y7", "public_identifier": "jean-autre"}, False),
    ("marie-dupont", None, {"object": "UserProfile", "display_name": "Jean Autre"}, False),
])
def test_a_profile_says_when_no_id_proves_who_it_is(requested, variant, answer, verified):
    _, returned = _sent(lambda c: c.get_profile(requested, variant=variant), answer)
    assert ("identity_verified" in returned, "identity_note" in returned) == (not verified, not verified)


def test_a_company_is_rejected_even_by_id_through_recruiter():
    with pytest.raises(UnipileError, match="identity_mismatch"):
        _sent(lambda c: c.get_profile("ACoAAB1x2y3", variant="linkedin_recruiter"),
              {"object": "CompanyProfile", "id": "1441"})


def test_a_skill_given_by_bare_id_is_refused_for_recruiter():
    """La référence exige `name` (le libellé) : un id seul n'en a pas."""
    with mock.patch.object(unipile_client.requests.Session, "request") as request:
        with pytest.raises(UnipileError, match="recruiter_filters.skills"):
            UnipileClient(api_key="k", account_id=ACCOUNT).search(api="recruiter", skills=["5678"],
                                                                  recruiter_lookup="recruiter")
    assert not request.called


def _search_with_matches(matches, **kwargs):
    def request(self, method, url, **kw):
        if url.endswith("/linkedin/recruiter/search/parameters"):
            return _Answer({"object": "LinkedinSearchParametersList", "data": [
                {"object": "SearchParameter", "id": i, "name": n} for i, n in matches]})
        sent.append(kw.get("json"))
        return _Answer({"object": "LinkedinSearch", "items": [], "paging": {}})
    sent = []
    with mock.patch.object(unipile_client.requests.Session, "request", request):
        res = UnipileClient(api_key="k", account_id=ACCOUNT).search(
            api="recruiter", recruiter_lookup="recruiter", **kwargs)
    return sent[0], res


def test_an_ambiguous_name_is_said_with_the_other_matches():
    body, res = _search_with_matches([("7", "Paris, Texas"), ("8", "Paris Area"), ("9", "Parisot")],
                                     location=["Paris"])
    assert body["location"] == [{"id": "7"}]
    (note,) = res["warnings"]
    assert "'Paris Area' (id 8)" in note and "'Parisot' (id 9)" in note and "kept 'Paris, Texas'" in note


def test_the_exact_label_wins_and_is_not_ambiguous():
    body, res = _search_with_matches([("1", "Python (Programming Language)"), ("2", "Python")],
                                     skills=["python"])
    assert body["skills"] == [{"name": "Python", "id": "2"}]
    assert "warnings" not in res
