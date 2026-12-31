"""PipecornClient: the hosts, the body sent, the local refusals, the cost read, an unreadable
answer; the synchronous lookups (profile, account, technologies, jobs) and the contact
fields removed from what they answer."""
from unittest.mock import MagicMock

import pytest

from oto.tools.common.errors import UpstreamHTTPError
from oto.tools.http.client import RedirectRefused
from oto.tools.pipecorn import (PipecornClient, PipecornUnreadable, credits_spent, found_kinds,
                                without_contacts)
from oto.tools.common.credentials import MissingCredential


def _resp(status=200, body=None, headers=None):
    import json as _json
    r = MagicMock()
    r.status_code = status
    r.headers = headers or {}
    r.content = _json.dumps(body if body is not None else {}).encode()
    r.json.return_value = body if body is not None else {}
    r.text = r.content.decode()
    return r


@pytest.fixture
def client():
    c = PipecornClient(api_key="pc_test_demo")
    c.session.request = MagicMock(return_value=_resp(body={"status": "finished"}))
    return c


def _sent(c):
    args, kwargs = c.session.request.call_args
    return args[0], args[1], kwargs


def test_key_is_required():
    with pytest.raises(MissingCredential):
        PipecornClient(api_key=None)


def test_key_goes_in_x_api_key(client):
    assert client.session.headers["X-API-KEY"] == "pc_test_demo"
    assert "Authorization" not in client.session.headers


def test_sync_enrichment_goes_to_the_api_host_never_the_app_host(client):
    # The same path on app.pipecorn.com/api/v2 is the ASYNC enrichment: it answers
    # 200 "pending" with no result, silently.
    client.enrich_contact(["phone"], linkedin_url="https://www.linkedin.com/in/x/")
    method, url, _ = _sent(client)
    assert method == "POST"
    assert url == "https://api.pipecorn.com/v2/contacts/single_enrich"


def test_credits_and_account_go_to_the_app_host(client):
    client.get_credits()
    assert _sent(client)[1] == "https://app.pipecorn.com/api/v2/credits"
    client.get_account_info()
    assert _sent(client)[1] == "https://app.pipecorn.com/api/v2/account"
    client.probe()
    assert _sent(client)[:2] == ("GET", "https://app.pipecorn.com/api/v2/credits")


def test_body_phone_type_and_countries(client):
    client.enrich_contact(["phone", "phone"], linkedin_url=" https://www.linkedin.com/in/x/ ",
                          phone_type="mobile", phone_country_codes=["fr", "US"],
                          idempotency_key="k-1", timeout=15)
    _, _, kw = _sent(client)
    assert kw["json"] == {"enrichment_type": ["phone"],
                          "linkedin_url": "https://www.linkedin.com/in/x/",
                          "phone_type": ["mobile"], "phone_country_codes": ["FR", "US"]}
    assert kw["headers"] == {"Idempotency-Key": "k-1"}
    assert kw["timeout"] == 15
    assert kw["allow_redirects"] is False


def test_email_by_name_and_domain(client):
    client.enrich_contact(["email"], firstname="Ada", lastname="Lovelace", domain="acme.com")
    assert _sent(client)[2]["json"] == {"enrichment_type": ["email"], "firstname": "Ada",
                                        "lastname": "Lovelace", "domain": "acme.com"}
    assert _sent(client)[2]["headers"] is None


@pytest.mark.parametrize("kwargs, match", [
    ({"enrichment_type": ["phone"]}, "linkedin_url"),
    ({"enrichment_type": ["personal_email"], "linkedin_url": "u"}, "personal email"),
    ({"enrichment_type": ["phone", "personal_email"], "linkedin_url": "u"}, "personal email"),
    ({"enrichment_type": ["email"], "firstname": "A", "domain": "a.com"}, "firstname"),
    ({"enrichment_type": ["email"], "firstname": "A", "lastname": "B"}, "domain"),
    ({"enrichment_type": []}, "non-empty"),
    ({"enrichment_type": ["fax"], "linkedin_url": "u"}, "Unknown"),
    ({"enrichment_type": ["phone"], "linkedin_url": "u", "phone_type": "landline"}, "phone_type"),
    ({"enrichment_type": ["phone"], "linkedin_url": "u", "phone_country_codes": ["FRA"]}, "alpha-2"),
    ({"enrichment_type": ["phone"], "linkedin_url": "u", "phone_country_codes": []}, "alpha-2"),
    ({"enrichment_type": ["phone"], "linkedin_url": "u", "custom": "x"}, "custom"),
])
def test_refused_before_any_call(client, kwargs, match):
    with pytest.raises(ValueError, match=match):
        client.enrich_contact(**kwargs)
    client.session.request.assert_not_called()


def test_upstream_refusal_is_typed_and_never_retried(client):
    client.session.request.return_value = _resp(
        402, {"error": "Not enough enrichment credits left", "code": "insufficient_credits"})
    with pytest.raises(UpstreamHTTPError) as e:
        client.enrich_contact(["phone"], linkedin_url="u")
    assert e.value.status_code == 402
    assert client.session.request.call_count == 1


def test_a_third_party_personal_email_is_refused_on_any_call_before_sending(client):
    for call in (client.enrich_contact, client.submit_enrichment):
        with pytest.raises(ValueError, match="personal email is never looked up"):
            call(["personal_email"], linkedin_url="https://www.linkedin.com/in/x/")
    client.session.request.assert_not_called()


def test_an_unreadable_answer_is_named_and_is_not_a_value_error(client):
    # A ValueError would read as a refused input, or a refused key at the probe.
    unreadable = _resp(200)
    unreadable.content = b"<html>maintenance</html>"
    unreadable.text = "<html>maintenance</html>"
    unreadable.json.side_effect = ValueError("Expecting value")
    client.session.request.return_value = unreadable
    with pytest.raises(PipecornUnreadable, match="unreadable answer") as e:
        client.get_credits()
    assert not isinstance(e.value, ValueError)


def test_redirect_is_refused(client):
    client.session.request.return_value = _resp(302, headers={"Location": "https://evil.example"})
    with pytest.raises(RedirectRefused):
        client.get_credits()


@pytest.mark.parametrize("answer, spent", [
    ({"phones": [], "phone_details": [], "phone_status": "not_found"}, 0),
    ({"phone_details": [{"number": "+33639985678", "type": "mobile"}]}, 30),
    ({"phone_details": [{"number": "+12015550123", "type": "fixed_or_mobile"}]}, 30),
    ({"phone_details": [{"number": "+33199008901", "type": "fixed_line"}]}, 0),
    ({"phone_details": [{"number": "Contacts not shared", "type": "mobile"}]}, 0),
    # Written without its `+`: still a mobile Pipecorn billed.
    ({"phone_details": [{"number": "06 39 98 56 78", "type": "mobile"}]}, 30),
    ({"email": "a@b.com", "email_status": "deliverable",
      "phone_details": [{"number": "+33639985678", "type": "mobile"},
                        {"number": "+33639985679", "type": "mobile"}]}, 33),
    # A personal email is never asked, hence never counted.
    ({"email": None, "personal_email": "adresse.fictive@gmail.com"}, 0),
    (None, 0),
    ("oops", 0),
])
def test_credits_spent(answer, spent):
    assert credits_spent(answer) == spent


def test_found_kinds_says_what_was_found_among_what_was_asked():
    answer = {"email": "a@b.com", "phone_details": [{"number": "0639985678", "type": "mobile"}]}
    assert found_kinds(answer, ["phone"]) == {"phone": True}
    assert found_kinds(answer, ["email", "phone"]) == {"email": True, "phone": True}
    assert found_kinds({"phone_details": []}, ["email", "phone"]) == {"email": False, "phone": False}
    assert found_kinds(None, ["phone"]) == {"phone": False}


def test_credits_spent_counts_only_what_was_asked():
    # The sandbox answers every field whatever was asked: a phone-only call that
    # comes back with an email too costs the phone alone.
    answer = {"email": "a@b.com",
              "phone_details": [{"number": "+33639985678", "type": "mobile"}]}
    assert credits_spent(answer, ["phone"]) == 30
    assert credits_spent(answer, ["email"]) == 3
    assert credits_spent(answer) == 33


# --- asynchronous: submitted on the app host, read back by id ---------------------

ID = "9d8c7b6a-5f4e-4d3c-8b2a-1f0e9d8c7b6a"


def test_submit_goes_to_the_app_host_with_the_same_body(client):
    client.submit_enrichment(["phone"], linkedin_url="https://www.linkedin.com/in/x/",
                             phone_type="mobile", idempotency_key="k-2")
    method, url, kw = _sent(client)
    assert (method, url) == ("POST", "https://app.pipecorn.com/api/v2/contacts/single_enrich")
    assert kw["json"] == {"enrichment_type": ["phone"],
                          "linkedin_url": "https://www.linkedin.com/in/x/",
                          "phone_type": ["mobile"]}
    assert "webhook_url" not in kw["json"]
    assert kw["headers"] == {"Idempotency-Key": "k-2"}


def test_submit_refuses_what_pipecorn_would_before_any_call(client):
    with pytest.raises(ValueError, match="linkedin_url"):
        client.submit_enrichment(["phone"])
    client.session.request.assert_not_called()


def test_result_is_read_by_id_on_the_app_host(client):
    client.get_enrichment(f" {ID} ")
    assert _sent(client)[:2] == ("GET", f"https://app.pipecorn.com/api/v2/contacts/{ID}")


@pytest.mark.parametrize("bad", ["", "../credits", "abc", None, 12])
def test_result_id_never_reshapes_the_path(client, bad):
    with pytest.raises(ValueError, match="enrichment_id"):
        client.get_enrichment(bad)
    client.session.request.assert_not_called()


def test_credits_spent_reads_an_async_result():
    # `GET /contacts/{id}` lists numbers under `phone`, details under `phone_details`.
    result = {"status": "finished", "phone": ["+33639985678"],
              "phone_details": [{"number": "+33639985678", "type": "mobile"}]}
    assert credits_spent(result, ["phone"]) == 30


# --- profiles, accounts, technologies, jobs ---------------------------------------

APP = "https://app.pipecorn.com/api/v2"


def test_person_by_profile_or_by_name_at_a_company(client):
    client.enrich_person(linkedin_url=" https://www.linkedin.com/in/x/ ")
    assert _sent(client)[:2] == ("POST", f"{APP}/leads/single_enrich")
    assert _sent(client)[2]["json"] == {"linkedin_url": "https://www.linkedin.com/in/x/"}
    client.enrich_person(first_name="Ada", last_name="Lovelace", company_name="Acme")
    assert _sent(client)[2]["json"] == {"first_name": "Ada", "last_name": "Lovelace",
                                        "company_name": "Acme"}


def test_person_needs_a_way_in(client):
    with pytest.raises(ValueError, match="company_name"):
        client.enrich_person(first_name="Ada", last_name="Lovelace")
    client.session.request.assert_not_called()


def test_account_body_names_its_own_keys(client):
    client.enrich_account(domain="acme.com", name="Acme", country_code="fr")
    assert _sent(client)[:2] == ("POST", f"{APP}/accounts/single_enrich")
    assert _sent(client)[2]["json"] == {"domain": "acme.com", "name": "Acme",
                                        "country_code": "FR"}


def test_stack_and_hiring_take_company_keys(client):
    client.company_stack(domain="acme.com")
    assert _sent(client)[:2] == ("POST", f"{APP}/accounts/company_stack")
    assert _sent(client)[2]["json"] == {"company_domain": "acme.com"}
    client.company_hiring(name="Acme", posted_within_days=90, limit=20,
                          job_title_keywords=["sales"], job_country_codes=["fr"])
    assert _sent(client)[:2] == ("POST", f"{APP}/accounts/company_hiring")
    assert _sent(client)[2]["json"] == {"company_name": "Acme", "posted_within_days": 90,
                                        "limit": 20, "job_title_keywords": ["sales"],
                                        "job_country_codes": ["FR"]}


@pytest.mark.parametrize("method, kwargs", [
    ("enrich_person", {"linkedin_url": "https://www.linkedin.com/in/x/"}),
    ("enrich_account", {"domain": "acme.com"}),
    ("company_stack", {"domain": "acme.com"}),
    ("company_hiring", {"domain": "acme.com"}),
])
def test_a_lookup_waits_the_callers_timeout_else_the_clients(client, method, kwargs):
    getattr(client, method)(**kwargs)
    assert _sent(client)[2]["timeout"] == (10, 60)
    getattr(client, method)(**kwargs, timeout=(7, 23))
    assert _sent(client)[2]["timeout"] == (7, 23)


@pytest.mark.parametrize("kwargs, match", [
    ({}, "domain"),
    ({"domain": "acme.com", "posted_within_days": 14}, "posted_within_days"),
    ({"domain": "acme.com", "limit": 0}, "limit"),
    ({"domain": "acme.com", "limit": 101}, "limit"),
    ({"domain": "acme.com", "limit": True}, "limit"),
    ({"domain": "acme.com", "job_title_keywords": "sales"}, "job_title_keywords"),
    ({"domain": "acme.com", "job_country_codes": ["FRA"]}, "job_country_codes"),
])
def test_hiring_refuses_before_any_call(client, kwargs, match):
    with pytest.raises(ValueError, match=match):
        client.company_hiring(**kwargs)
    client.session.request.assert_not_called()


def test_a_synchronous_lookup_is_never_redirected_nor_retried(client):
    client.session.request.return_value = _resp(500, {"error": "boom"})
    with pytest.raises(UpstreamHTTPError):
        client.enrich_account(domain="acme.com")
    assert client.session.request.call_count == 1
    assert _sent(client)[2]["allow_redirects"] is False


def test_without_contacts_removes_every_email_and_phone_at_any_depth():
    """A profile, an account or a hiring team that carries a contact: removed, a third
    party's personal email first — none of these lookups is priced for one."""
    answer = {"full_name": "Jane Doe", "personal_email": "jane@example.test",
              "Email": "jane@example.test", "emails": ["jane@example.test"],
              "mobile_phone": "+33639980000", "phone_numbers": ["+33639980000"],
              "positions": [{"title": "VP Sales", "company_domain": "example.test",
                             "work_email": "jane@example.test"}],
              "jobs": [{"job_title": "AE", "hiring_team": [
                  {"name": "John Roe", "e-mail": "john@example.test", "phone": "+1555"}]}]}
    assert without_contacts(answer) == {
        "full_name": "Jane Doe",
        "positions": [{"title": "VP Sales", "company_domain": "example.test"}],
        "jobs": [{"job_title": "AE", "hiring_team": [{"name": "John Roe"}]}]}
    assert without_contacts([{"phone": "1"}, "x"]) == [{}, "x"]
    assert without_contacts(None) is None


# --- people searches (database only) -------------------------------------------------------

PAGE = "https://www.linkedin.com/company/example/"
SEARCH = "9d8c7b6a-5f4e-4d3c-8b2a-1f0e9d8c7b6a"


def test_a_search_goes_to_leads_search_on_the_database(client):
    client.search_people_at_company(name="Sales", company_linkedin_url=PAGE, job_titles=[" sales ", "sales"],
                                    limit=20)
    method, url, kwargs = _sent(client)
    assert (method, url) == ("POST", "https://app.pipecorn.com/api/v2/leads/search")
    assert kwargs["json"] == {"name": "Sales", "company_linkedin_url": PAGE, "job_titles": ["sales"],
                              "limit": 20, "live": False}


def test_a_search_by_linkedin_id_sends_the_id(client):
    client.search_people_at_company(name="Leaders", company_linkedin_id="100000002",
                                    seniority_levels=["300", 310])
    assert _sent(client)[2]["json"] == {"name": "Leaders", "company_linkedin_id": "100000002",
                                        "seniority_levels": ["300", "310"], "live": False}


@pytest.mark.parametrize("kwargs, words", [
    ({"name": " ", "company_linkedin_url": PAGE, "job_titles": ["a"]}, "name"),
    ({"name": "x", "job_titles": ["a"]}, "company"),
    ({"name": "x", "company_linkedin_url": "https://www.linkedin.com/in/jane/", "job_titles": ["a"]},
     "company page"),
    ({"name": "x", "company_linkedin_id": "acme", "job_titles": ["a"]}, "numeric"),
    ({"name": "x", "company_linkedin_url": PAGE}, "people filter"),
    ({"name": "x", "company_linkedin_url": PAGE, "seniority_levels": ["999"]}, "unknown codes"),
    ({"name": "x", "company_linkedin_url": PAGE, "job_titles": ["a"], "limit": 2501}, "2500"),
    ({"name": "x", "company_linkedin_url": PAGE, "job_titles": "sales"}, "list of texts"),
])
def test_a_search_pipecorn_would_refuse_is_refused_before_any_call(client, kwargs, words):
    with pytest.raises(ValueError, match=words):
        client.search_people_at_company(**kwargs)
    client.session.request.assert_not_called()


def test_a_search_is_read_by_its_id_with_its_page(client):
    client.get_search(f" {SEARCH} ", page=2, per_page=50)
    method, url, _ = _sent(client)
    assert (method, url) == ("GET", f"https://app.pipecorn.com/api/v2/searches/{SEARCH}?page=2&per_page=50")
    client.get_search(SEARCH)
    assert _sent(client)[1] == f"https://app.pipecorn.com/api/v2/searches/{SEARCH}"


@pytest.mark.parametrize("search_id, kwargs", [("../credits", {}), (SEARCH, {"page": 0}),
                                               (SEARCH, {"per_page": 501}), (None, {})])
def test_a_search_id_or_page_that_could_reshape_the_url_is_refused(client, search_id, kwargs):
    with pytest.raises(ValueError):
        client.get_search(search_id, **kwargs)
    client.session.request.assert_not_called()


def test_the_preview_goes_to_the_free_preview_on_the_database(client):
    client.preview_people(included_companies=[100000002], job_titles=["head of sales"], keyword=" saas ")
    method, url, kwargs = _sent(client)
    assert (method, url) == ("POST", "https://app.pipecorn.com/api/v2/leads/advanced_search/preview")
    assert kwargs["json"] == {"job_titles": ["head of sales"], "included_companies": ["100000002"],
                              "keyword": "saas", "live": False}


def test_a_preview_without_any_filter_is_refused(client):
    with pytest.raises(ValueError, match="at least one filter"):
        client.preview_people()
    client.session.request.assert_not_called()


def test_a_lead_is_served_without_its_contact_fields():
    lead = {"lead": {"first_name": "Jane", "title": "CEO", "email": "j@example.test", "email_status": "valid",
                     "phone": ["+33639980000"]}, "company": {"name": "Example"}}
    assert without_contacts({"leads": [lead]}) == {
        "leads": [{"lead": {"first_name": "Jane", "title": "CEO"}, "company": {"name": "Example"}}]}


# --- company searches (database only) -------------------------------------------------------

HOOK = "https://hooks.example.com/pipecorn"


def test_a_company_search_goes_to_accounts_search_on_the_database(client):
    client.search_companies(webhook_url=HOOK, name="SaaS", keyword=" saas ", company_size=["51-200"],
                            naf_codes=["62.01Z"], min_headcount=50, limit=100)
    method, url, kwargs = _sent(client)
    assert (method, url) == ("POST", "https://app.pipecorn.com/api/v2/accounts/search")
    assert kwargs["json"] == {"webhook_url": HOOK, "name": "SaaS", "keyword": "saas",
                              "company_size": ["51-200"], "min_headcount": 50,
                              "industry_codes": [{"system": "naf_rev2", "code": "62.01Z"}],
                              "limit": 100, "live": False}


@pytest.mark.parametrize("kwargs, words", [
    ({"name": "x", "keyword": "saas"}, "webhook_url"),
    ({"webhook_url": "ftp://x", "name": "x", "keyword": "saas"}, "webhook_url"),
    ({"webhook_url": HOOK, "name": " ", "keyword": "saas"}, "name"),
    ({"webhook_url": HOOK, "name": "x"}, "at least one filter"),
    ({"webhook_url": HOOK, "name": "x", "company_size": ["50-200"]}, "unknown bands"),
    ({"webhook_url": HOOK, "name": "x", "naf_codes": ["software"]}, "NAF"),
    ({"webhook_url": HOOK, "name": "x", "min_headcount": -1}, "whole number"),
    ({"webhook_url": HOOK, "name": "x", "keyword": "saas", "limit": 1001}, "1000"),
])
def test_a_company_search_pipecorn_would_refuse_is_refused_before_any_call(client, kwargs, words):
    kwargs = {"webhook_url": None, **kwargs} if "webhook_url" not in kwargs else kwargs
    with pytest.raises(ValueError, match=words):
        client.search_companies(**kwargs)
    client.session.request.assert_not_called()


def test_a_company_list_is_read_by_its_id(client):
    client.get_list(f" {SEARCH} ")
    assert _sent(client)[:2] == ("GET", f"https://app.pipecorn.com/api/v2/lists/{SEARCH}")
    with pytest.raises(ValueError):
        client.get_list("../credits")


def test_the_company_preview_is_free_and_on_the_database(client):
    client.preview_companies(included_locations=["country:fr"], company_size=["201-500"])
    method, url, kwargs = _sent(client)
    assert (method, url) == ("POST", "https://app.pipecorn.com/api/v2/accounts/search/preview")
    assert kwargs["json"] == {"included_locations": ["country:fr"], "company_size": ["201-500"],
                              "live": False}
    with pytest.raises(ValueError, match="at least one filter"):
        client.preview_companies()
