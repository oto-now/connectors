"""Identifiers placed in a path are validated before a request."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.unipile import UnipileClient
from oto.tools.unipile._api.recruiter_jobs import JOB_REQUIRED
from oto.tools.unipile.errors import UnipileError

ACCOUNT = "/acc"

PROJECT, JOB, COMPANY = "1234567", "4012345678", "1441"
APPLICANT = "AEMAAAUfV_kBx-9zQ1rT0"
INBOX = "RECRUITER_123"
_PROJECTS, _POOL = "/linkedin/recruiter/projects", f"/linkedin/recruiter/projects/{PROJECT}/talent-pool"
_POSTING = f"{_PROJECTS}/{PROJECT}/jobs/{JOB}"
_FIELDS = {k: "x" for k in JOB_REQUIRED}
_INMAIL = {"subject": "S", "signature": "J"}

# LinkedIn Recruiter, one line per identifier placed in a path: the call, the identifier a list returns, the path.
RECRUITER_CALLS = [
    (lambda c, v: c.get_hiring_project(v), PROJECT, f"{_PROJECTS}/{PROJECT}"),
    (lambda c, v: c.edit_hiring_project(v, {"name": "N"}), PROJECT, f"{_PROJECTS}/{PROJECT}"),
    (lambda c, v: c.list_pipeline_candidates(v, {}), PROJECT, f"{_PROJECTS}/{PROJECT}/pipeline"),
    (lambda c, v: c.save_candidate_to_pipeline(v, APPLICANT, "88"), PROJECT, f"{_PROJECTS}/{PROJECT}/pipeline/candidate/save"),
    (lambda c, v: c.list_talent_pool_applicants(v, {}), PROJECT, f"{_POOL}/applicants"),
    (lambda c, v: c.list_talent_pool_apply_starters(v, {}), PROJECT, f"{_POOL}/apply-starters"),
    (lambda c, v: c.get_talent_pool_applicant(v, APPLICANT), PROJECT, f"{_POOL}/applicants/{APPLICANT}"),
    (lambda c, v: c.get_talent_pool_applicant(PROJECT, v), APPLICANT, f"{_POOL}/applicants/{APPLICANT}"),
    (lambda c, v: c.talent_pool_resume_url(v, APPLICANT), PROJECT, f"{_POOL}/applicants/{APPLICANT}/resume"),
    (lambda c, v: c.talent_pool_resume_url(PROJECT, v), APPLICANT, f"{_POOL}/applicants/{APPLICANT}/resume"),
    (lambda c, v: c.search_talent_pool(v, {"channel_id": "7"}), PROJECT, f"{_POOL}/search"),
    (lambda c, v: c.send_recruiter_inmail(APPLICANT, "Hello", v, _INMAIL), INBOX, f"/inboxes/{INBOX}/chats/send"),
    (lambda c, v: c.get_recruiter_job_posting(v), JOB, f"/linkedin/recruiter/jobs/{JOB}"),
    (lambda c, v: c.get_project_job_posting(v), PROJECT, f"{_PROJECTS}/{PROJECT}/jobs"),
    (lambda c, v: c.create_recruiter_job_posting(v, _FIELDS), PROJECT, f"{_PROJECTS}/{PROJECT}/jobs"),
    (lambda c, v: c.edit_recruiter_job_posting(v, JOB, {"job_title": "T"}), PROJECT, _POSTING),
    (lambda c, v: c.edit_recruiter_job_posting(PROJECT, v, {"job_title": "T"}), JOB, _POSTING),
    (lambda c, v: c.publish_recruiter_job_posting(v, JOB, "FREE"), PROJECT, f"{_POSTING}/publish"),
    (lambda c, v: c.publish_recruiter_job_posting(PROJECT, v, "FREE"), JOB, f"{_POSTING}/publish"),
    (lambda c, v: c.close_recruiter_job_posting(v, JOB), PROJECT, f"{_POSTING}/close"),
    (lambda c, v: c.close_recruiter_job_posting(PROJECT, v), JOB, f"{_POSTING}/close"),
    (lambda c, v: c.get_recruiter_job_posting_budget(v, JOB), PROJECT, f"{_POSTING}/budget"),
    (lambda c, v: c.get_recruiter_job_posting_budget(PROJECT, v), JOB, f"{_POSTING}/budget"),
    (lambda c, v: c.verify_recruiter_company_email(v, "a@example.com"), COMPANY, f"/linkedin/recruiter/company/{COMPANY}/member/verify-email"),
    (lambda c, v: c.submit_recruiter_company_otp(v, "a@example.com", "1", "ch"), COMPANY, f"/linkedin/recruiter/company/{COMPANY}/member/submit-otp"),
]


@pytest.fixture
def client():
    return UnipileClient(api_key="k", account_id="acc")


@pytest.mark.parametrize("value", ["..", ".", "", "a/../b", "%2e%2e"])
@pytest.mark.parametrize("call", [
    lambda client, value: client.delete_account(value),
    lambda client, value: client.patch_chat(value, "setPinnedStatus", True),
    lambda client, value: client.cancel_invitation(value),
    lambda client, value: client.react_message(value, "LIKE", chat_id="c1"),
    lambda client, value: client.comment_post("p1", "Hello", comment_id=value),
])
def test_an_invalid_identifier_is_refused_before_a_request(monkeypatch, client, call, value):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))
    with pytest.raises(PathSegmentRefused):
        call(client, value)


def test_an_account_id_holds_no_slash(monkeypatch, client):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))
    with pytest.raises(PathSegmentRefused):
        client.delete_account("a/b")


@pytest.mark.parametrize("call,path", [
    (lambda client: client.react_message("m2==", "LIKE", chat_id="c/1=="), "/chats/c%2F1%3D%3D/messages/m2%3D%3D/reactions"),
    (lambda client: client.comment_post("p1", "Hello", comment_id="c%1"), "/posts/p1/comments/c%251"),
    (lambda client: client.comment_post("p1", "Hello"), "/posts/p1/comments"),
    (lambda client: client.endorse_profile("n%c3%a9e-1", 7), "/linkedin/member/n%25c3%25a9e-1/endorse-skill"),
    (lambda client: client.cancel_invitation("i%1"), "/users/me/relation-requests/i%251/cancel"),
])
def test_an_opaque_identifier_stays_one_segment(monkeypatch, client, call, path):
    sent = []
    monkeypatch.setattr(client, "_request", lambda method, url, **k: sent.append(url) or {})
    call(client)
    assert sent[-1].endswith(ACCOUNT + path)


@pytest.mark.parametrize("value", ["..", ".", "a/../b", "a/b", "%2e%2e", " "])
@pytest.mark.parametrize("call", [call for call, _, _ in RECRUITER_CALLS])
def test_an_invalid_recruiter_identifier_is_refused_before_a_request(monkeypatch, client, call, value):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))
    with pytest.raises(PathSegmentRefused):
        call(client, value)


@pytest.mark.parametrize("value", ["", None])
@pytest.mark.parametrize("call", [call for call, _, _ in RECRUITER_CALLS])
def test_an_absent_recruiter_identifier_is_refused_before_a_request(monkeypatch, client, call, value):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))
    # A method that requires its argument by name says so first.
    with pytest.raises((PathSegmentRefused, UnipileError)):
        call(client, value)


@pytest.mark.parametrize("call,value,path", RECRUITER_CALLS)
def test_the_recruiter_identifier_a_list_returns_passes(monkeypatch, client, call, value, path):
    sent = []
    monkeypatch.setattr(client, "_request", lambda method, url, **k: sent.append(url) or {})
    given = call(client, value)
    assert (sent[-1] if sent else given).endswith(ACCOUNT + path)
