"""Contrat des routes `/v1` du client Waalaxy : méthode, chemin, query et corps de
chaque opération, gardes `ValueError` avant tout appel, 429 rejoué selon
`Retry-After` (borné), 403 `PLAN_UPGRADE_REQUIRED` typé, pagination. HTTP mocké
(`requests.request`), aucun appel réel."""
from __future__ import annotations

import pytest

from oto.tools.waalaxy import client as wc
from oto.tools.waalaxy import WaalaxyPlanUpgradeRequired, problem_code
from oto.tools.common.errors import UpstreamHTTPError

BASE = "https://developers.waalaxy.com"


class _Resp:
    def __init__(self, status_code, body=None, headers=None):
        self.status_code = status_code
        self._body = body
        self.text = str(body)
        self.content = b"" if body is None else str(body).encode()
        self.headers = headers or {}

    def json(self):
        return self._body


@pytest.fixture()
def http(monkeypatch):
    """Queue of responses + log of calls."""
    state = {"calls": [], "queue": []}

    def fake_request(method, url, **kwargs):
        state["calls"].append({"method": method, "url": url, **kwargs})
        if state["queue"]:
            return state["queue"].pop(0)
        return _Resp(200, {"items": [], "hasMore": False})

    monkeypatch.setattr(wc.requests, "request", fake_request)
    sleeps = []
    monkeypatch.setattr(wc.WaalaxyClient, "_sleep", staticmethod(sleeps.append))
    state["sleeps"] = sleeps
    return state


def _c():
    return wc.WaalaxyClient(api_key="zpka_test")


def _last(http):
    return http["calls"][-1]


# --- routes ---------------------------------------------------------------

@pytest.mark.parametrize("call,method,path,params,body", [
    (lambda c: c.get_connection(), "GET", "/v1/connection", None, None),
    (lambda c: c.list_sequence_templates(limit=10), "GET", "/v1/sequence-templates",
     {"limit": 10}, None),
    (lambda c: c.list_campaigns_page(state=["running", "archived"], search="x"), "GET",
     "/v1/campaigns", {"state": ["running", "archived"], "search": "x"}, None),
    (lambda c: c.list_campaigns_page(state="paused"), "GET", "/v1/campaigns",
     {"state": ["paused"]}, None),
    (lambda c: c.get_campaign("c1"), "GET", "/v1/campaigns/c1", None, None),
    (lambda c: c.list_campaign_prospects("c1", step_id="3", status="done", offset=50),
     "GET", "/v1/campaigns/c1/prospects", {"stepId": "3", "status": "done", "offset": 50}, None),
    (lambda c: c.rename_campaign("c1", "New"), "PUT", "/v1/campaigns/c1", None, {"name": "New"}),
    (lambda c: c.pause_campaign("c1"), "POST", "/v1/campaigns/c1/pause", None, None),
    (lambda c: c.resume_campaign("c1"), "POST", "/v1/campaigns/c1/resume", None, None),
    (lambda c: c.archive_campaign("c1"), "POST", "/v1/campaigns/c1/archive", None, None),
    (lambda c: c.add_prospects_to_campaign("c1", "l1", ["p1"]), "POST",
     "/v1/campaigns/c1/prospects", None, {"prospectListId": "l1", "prospectIds": ["p1"]}),
    (lambda c: c.update_campaign_step("c1", "4", delay=3), "PUT", "/v1/campaigns/c1/steps/4",
     None, {"delay": 3}),
    (lambda c: c.get_stats("2026-10-01", date_to="2026-10-31", campaign_ids=["a", "b"]),
     "GET", "/v1/stats", {"from": "2026-10-01", "to": "2026-10-31", "campaignIds": ["a", "b"]},
     None),
    (lambda c: c.get_daily_action_stats("email", "2026-10-01"), "GET", "/v1/stats/daily",
     {"actionType": "email", "from": "2026-10-01"}, None),
    (lambda c: c.list_prospect_lists_page(sort="alphabetical"), "GET", "/v1/prospect-lists",
     {"sort": "alphabetical"}, None),
    (lambda c: c.get_prospect_list("l1"), "GET", "/v1/prospect-lists/l1", None, None),
    (lambda c: c.create_prospect_list("Webinar"), "POST", "/v1/prospect-lists", None,
     {"name": "Webinar"}),
    (lambda c: c.update_prospect_list("l1", icon_color="#000"), "PUT", "/v1/prospect-lists/l1",
     None, {"iconColor": "#000"}),
    (lambda c: c.delete_prospect_list("l1"), "DELETE", "/v1/prospect-lists/l1", None, None),
    (lambda c: c.search_prospects(prospect_list_id="l1", filters={"inCampaign": False},
                                  limit=100), "POST", "/v1/prospects/search", None,
     {"prospectListId": "l1", "filters": {"inCampaign": False}, "limit": 100}),
    (lambda c: c.list_prospect_filter_options("company", search="ac"), "GET",
     "/v1/prospects/filter-options", {"filter": "company", "search": "ac"}, None),
    (lambda c: c.get_prospect("p1"), "GET", "/v1/prospects/p1", None, None),
    (lambda c: c.update_prospect("p1", {"email": None, "company": "Acme"}), "PUT",
     "/v1/prospects/p1", None, {"email": None, "company": "Acme"}),
    (lambda c: c.set_prospect_state("p1", "interested"), "PUT", "/v1/prospects/p1/state", None,
     {"state": "interested"}),
    (lambda c: c.list_custom_variables(), "GET", "/v1/custom-variables", None, None),
    (lambda c: c.create_custom_variable("Pain"), "POST", "/v1/custom-variables", None,
     {"label": "Pain"}),
    (lambda c: c.set_prospect_custom_variable("p1", "pain", "slow"), "PUT",
     "/v1/prospects/p1/custom-variables/pain", None, {"value": "slow"}),
    (lambda c: c.move_prospects("l1", "l2", ["p1"]), "POST", "/v1/prospects/move", None,
     {"fromProspectListId": "l1", "toProspectListId": "l2", "prospectIds": ["p1"]}),
    (lambda c: c.mark_prospects_do_not_contact("l1", ["p1"], "skip"), "POST",
     "/v1/prospects/do-not-contact", None,
     {"prospectListId": "l1", "prospectIds": ["p1"], "prospectsInCampaign": "skip"}),
    (lambda c: c.delete_prospects("l1", ["p1"], "delete"), "POST", "/v1/prospects/delete", None,
     {"prospectListId": "l1", "prospectIds": ["p1"], "prospectsInCampaign": "delete"}),
    (lambda c: c.find_prospect_email("p1"), "POST", "/v1/prospects/p1/find-email", None, None),
    (lambda c: c.get_prospect_email_search("p1"), "GET", "/v1/prospects/p1/find-email", None,
     None),
    (lambda c: c.list_message_templates("connect"), "GET", "/v1/message-templates",
     {"type": "connect"}, None),
    (lambda c: c.get_message_template("t1"), "GET", "/v1/message-templates/t1", None, None),
    (lambda c: c.create_message_template({"type": "connect", "name": "n", "note": "hi"}),
     "POST", "/v1/message-templates", None, {"type": "connect", "name": "n", "note": "hi"}),
    (lambda c: c.update_message_template("t1", {"type": "email", "subject": "s"}), "PUT",
     "/v1/message-templates/t1", None, {"type": "email", "subject": "s"}),
    (lambda c: c.delete_message_template("t1"), "DELETE", "/v1/message-templates/t1", None,
     None),
    (lambda c: c.list_email_accounts(), "GET", "/v1/email-accounts", None, None),
    (lambda c: c.list_email_signatures(), "GET", "/v1/email-signatures", None, None),
    (lambda c: c.start_prospect_import("linkedin_search", "https://www.linkedin.com/search/x",
                                       "l1", quantity=200), "POST", "/v1/imports", None,
     {"kind": "linkedin_search", "url": "https://www.linkedin.com/search/x", "quantity": 200,
      "prospectListId": "l1"}),
    (lambda c: c.list_imports(), "GET", "/v1/imports", None, None),
    (lambda c: c.get_current_import(), "GET", "/v1/imports/current", None, None),
    (lambda c: c.cancel_import("i1"), "DELETE", "/v1/imports/i1", None, None),
    (lambda c: c.get_working_settings(), "GET", "/v1/working-settings", None, None),
    (lambda c: c.update_working_settings("Europe/Paris",
                                         [{"day": "monday", "start": "09:00", "end": "18:00"}]),
     "PUT", "/v1/working-settings", None,
     {"timezone": "Europe/Paris", "days": [{"day": "monday", "start": "09:00", "end": "18:00"}]}),
    (lambda c: c.get_next_invoice(), "GET", "/v1/billing/next-invoice", None, None),
    (lambda c: c.get_credits(), "GET", "/v1/billing/credits", None, None),
])
def test_route(http, call, method, path, params, body):
    call(_c())
    seen = _last(http)
    assert (seen["method"], seen["url"]) == (method, f"{BASE}{path}")
    assert seen["params"] == params
    assert seen["json"] == body
    assert seen["headers"]["Authorization"] == "Bearer zpka_test"
    assert seen["timeout"] == wc.WaalaxyClient._HTTP_TIMEOUT


def test_path_ids_stay_one_segment(http):
    _c().get_prospect("a/../b")
    assert _last(http)["url"] == f"{BASE}/v1/prospects/a%2F..%2Fb"


def test_create_campaign_body(http):
    _c().create_campaign("Webinar", "seq1", [{"stepId": "3", "messageTemplateId": "t1"}],
                         prospect_list_id="l1")
    assert _last(http)["json"] == {"name": "Webinar", "sequenceTemplateId": "seq1",
                                   "steps": [{"stepId": "3", "messageTemplateId": "t1"}],
                                   "prospectListId": "l1"}


def test_import_by_url_body(http):
    _c().import_prospects_by_url(
        [{"linkedinUrl": "https://www.linkedin.com/in/x", "firstName": "X",
          "customVariables": [{"label": "a", "value": "b"}]}],
        "l1", campaign_id="c1", allow_duplicates=False, integration_name="oto")
    assert _last(http)["json"] == {
        "prospects": [{"linkedinUrl": "https://www.linkedin.com/in/x", "firstName": "X",
                       "customVariables": [{"label": "a", "value": "b"}]}],
        "prospectListId": "l1", "campaignId": "c1", "allowDuplicates": False,
        "integrationName": "oto"}


def test_empty_204_returns_none(http):
    http["queue"].append(_Resp(204, None))
    assert _c().delete_prospect_list("l1") is None


# --- guards ---------------------------------------------------------------

@pytest.mark.parametrize("call,msg", [
    (lambda c: c.list_campaigns_page(limit=101), "limit"),
    (lambda c: c.list_campaigns_page(state="done"), "state"),
    (lambda c: c.get_campaign(""), "campaign_id"),
    (lambda c: c.set_prospect_state("p1", "hot"), "state"),
    (lambda c: c.move_prospects("l1", "l2", []), "prospect_ids"),
    (lambda c: c.move_prospects("l1", "l2", ["p"] * 1001), "1000"),
    (lambda c: c.delete_prospects("l1", ["p1"], None), "prospects_in_campaign"),
    (lambda c: c.mark_prospects_do_not_contact("l1", ["p1"], "delete"), "prospects_in_campaign"),
    (lambda c: c.import_prospects_by_url([{"url": "u"}], "l1"), "linkedinUrl"),
    (lambda c: c.import_prospects_by_url([{"linkedinUrl": "u", "phone": "1"}], "l1"), "unknown"),
    (lambda c: c.import_prospects_by_url([{"linkedinUrl": "u"}] * 101, "l1"), "100"),
    (lambda c: c.import_prospects_by_url(
        [{"linkedinUrl": "u", "customVariables": [{"label": "a", "value": "x" * 1001}]}], "l1"),
     "1000"),
    (lambda c: c.update_prospect("p1", {"headline": "x", "phone": "1"}), "unknown"),
    (lambda c: c.update_campaign_step("c1", "3"), "give"),
    (lambda c: c.create_campaign("n", "s", []), "steps"),
    (lambda c: c.create_campaign("n", "s", [{"stepId": "1"}], prospect_ids=["p"]),
     "prospect_list_id"),
    (lambda c: c.start_prospect_import("linkedin_search", "u", "l1"), "quantity"),
    (lambda c: c.start_prospect_import("profile", "u", "l1"), "kind"),
    (lambda c: c.update_working_settings("Europe/Paris", [{"day": "funday", "start": "9",
                                                           "end": "10"}]), "day"),
    (lambda c: c.get_daily_action_stats("emails", "2026-01-01"), "action_type"),
    (lambda c: c.list_message_templates("sms"), "type"),
    (lambda c: c.create_message_template({"type": "email"}), "name"),
    (lambda c: c.set_prospect_custom_variable("p1", "k", "x" * 1001), "1000"),
])
def test_guards_refuse_before_any_call(http, call, msg):
    with pytest.raises(ValueError, match=msg):
        call(_c())
    assert http["calls"] == []


# --- errors, retries ------------------------------------------------------

def _problem(status, code, **headers):
    return _Resp(status, {"type": "about:blank", "title": "t", "status": status, "code": code,
                          "detail": "d", "requestId": "r"}, headers=headers)


def test_plan_upgrade_required_is_typed(http):
    http["queue"].append(_problem(403, "PLAN_UPGRADE_REQUIRED"))
    with pytest.raises(WaalaxyPlanUpgradeRequired) as ei:
        _c().list_prospect_lists_page()
    assert isinstance(ei.value, UpstreamHTTPError)
    assert ei.value.status_code == 403 and problem_code(ei.value) == "PLAN_UPGRADE_REQUIRED"
    assert "Advanced plan" in str(ei.value)


def test_forbidden_read_only_key_is_not_a_plan_error(http):
    http["queue"].append(_problem(403, "FORBIDDEN"))
    with pytest.raises(UpstreamHTTPError) as ei:
        _c().create_prospect_list("x")
    assert not isinstance(ei.value, WaalaxyPlanUpgradeRequired)
    assert problem_code(ei.value) == "FORBIDDEN"


def test_429_short_retry_after_is_retried(http):
    http["queue"] += [_problem(429, "RATE_LIMITED", **{"Retry-After": "3"}),
                      _Resp(200, {"ok": True})]
    assert _c().get_connection() == {"ok": True}
    assert len(http["calls"]) == 2 and http["sleeps"] == [3.0]


def test_429_retries_are_bounded(http):
    http["queue"] += [_problem(429, "RATE_LIMITED", **{"Retry-After": "1"})] * 5
    with pytest.raises(UpstreamHTTPError) as ei:
        _c().get_connection()
    assert ei.value.status_code == 429
    assert len(http["calls"]) == wc.WaalaxyClient._RETRY_MAX + 1


def test_429_long_retry_after_raises_at_once(http):
    http["queue"].append(_problem(429, "RATE_LIMITED", **{"Retry-After": "1800"}))
    with pytest.raises(UpstreamHTTPError) as ei:
        _c().move_prospects("l1", "l2", ["p1"])
    assert ei.value.retry_after == 1800.0
    assert len(http["calls"]) == 1 and http["sleeps"] == []


def test_problem_code_absent_on_legacy_error():
    assert problem_code(UpstreamHTTPError(401, {"title": "Unauthorized"})) is None
    assert problem_code(UpstreamHTTPError(500, "<html>")) is None


# --- pagination -----------------------------------------------------------

def test_iter_pages_walks_has_more(http):
    http["queue"] += [_Resp(200, {"items": [{"id": 1}, {"id": 2}], "hasMore": True}),
                      _Resp(200, {"items": [{"id": 3}], "hasMore": False})]
    c = _c()
    got = list(c.iter_pages(c.list_prospect_lists_page, page_size=2))
    assert [x["id"] for x in got] == [1, 2, 3]
    assert [call["params"] for call in http["calls"]] == [{"offset": 0, "limit": 2},
                                                          {"offset": 2, "limit": 2}]


def test_iter_pages_stops_at_max_items(http):
    http["queue"] += [_Resp(200, {"items": [{"id": 1}, {"id": 2}], "hasMore": True})]
    c = _c()
    assert len(list(c.iter_pages(c.list_campaigns_page, page_size=2, max_items=1))) == 1
    assert len(http["calls"]) == 1
