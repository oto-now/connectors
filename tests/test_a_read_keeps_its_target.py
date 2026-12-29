"""A read reaches the object it names: an identifier that leaves its place in the address is refused before the request."""

import pytest
import requests

from oto.tools.amplitude.client import _segment
from oto.tools.clearbit.client import download_logo
from oto.tools.cognism.client import CognismClient
from oto.tools.common import UpstreamHTTPError
from oto.tools.common.partial_write import PartialWriteError
from oto.tools.crunchbase.client import CrunchbaseClient
from oto.tools.gemini.client import GeminiClient
from oto.tools.gocardless.client import GoCardlessClient
from oto.tools.gr.client import GrClient
from oto.tools.hithorizons.client import HitHorizonsClient
from oto.tools.infosec.client import InfosecClient
from oto.tools.instagram_business.client import InstagramBusinessClient
from oto.tools.instagram_meta.client import InstagramClient
from oto.tools.lucca.client import LuccaClient
from oto.tools.microsoft.mail import MailClient
from oto.tools.phantombuster.client import PhantombusterClient
from oto.tools.salesforce.client import SalesforceClient
from oto.tools.unsplash.client import UnsplashClient
from oto.tools.zohoanalytics.client import ZohoAnalyticsClient


class _Answer:
    status_code, ok, content, text, headers, is_redirect = 200, True, b"{}", "{}", {}, False

    def json(self):
        return {"payments": {}, "mandates": {}, "customers": {}, "payouts": {}, "data": {}}

    def raise_for_status(self):
        return None


@pytest.fixture
def sent(monkeypatch):
    seen = []

    def send(self, method, url, **kwargs):
        seen.append(requests.Request(method, url).prepare().url)
        return _Answer()

    monkeypatch.setattr(requests.Session, "request", send)
    return seen


def _bare(cls, **fields):
    client = cls.__new__(cls)
    client.__dict__.update(fields)
    return client


def _crunchbase(slug):
    client, seen = _bare(CrunchbaseClient), []
    client._get = lambda path, query=None: seen.append(path) or {}
    client.get_person(slug)
    return seen


def _zoho():
    client = _bare(ZohoAnalyticsClient, api_domain="https://analytics.example")
    client._request = lambda method, url, **kwargs: requests.Session().request(method, url) and {}
    return client


READS = {
    "lucca user": lambda v: LuccaClient("k", "acme").get_user(v),
    "lucca leave": lambda v: LuccaClient("k", "acme").get_leave(v),
    "lucca leave request": lambda v: LuccaClient("k", "acme").get_leave_request(v),
    "lucca department": lambda v: LuccaClient("k", "acme").get_department(v),
    "phantombuster agent": lambda v: PhantombusterClient("k").get_agent(v),
    "phantombuster container": lambda v: PhantombusterClient("k").get_container(v),
    "gocardless payment": lambda v: GoCardlessClient("k").get_payment(v),
    "gocardless mandate": lambda v: GoCardlessClient("k").get_mandate(v),
    "gocardless customer": lambda v: GoCardlessClient("k").get_customer(v),
    "gocardless payout": lambda v: GoCardlessClient("k").get_payout(v),
    "gocardless fetch": lambda v: GoCardlessClient("k").fetch(f"payments/{v}"),
    "instagram container": lambda v: InstagramBusinessClient("t", "1").container_status(v),
    "instagram media": lambda v: InstagramBusinessClient("t", "1").get_media(v),
    "instagram insights": lambda v: InstagramBusinessClient("t", "1").media_insights(v),
    "instagram (meta) account": lambda v: InstagramClient("t", v),
    "instagram (meta) media": lambda v: InstagramClient("t", "1").get_media_insights(v),
    "hithorizons country": lambda v: HitHorizonsClient("k", v),
    "cognism email": lambda v: CognismClient("k").opt_out_by_email(v),
    "gr vat": lambda v: GrClient().vat(v),
    "infosec whois": lambda v: InfosecClient(user_agent="x").whois(v),
    "unsplash": lambda v: _bare(UnsplashClient, _request=lambda path, params: None).get_photo(v),
    "crunchbase": _crunchbase,
    "zohoanalytics view": lambda v: _zoho().get_view_details(v),
    "zohoanalytics workspace": lambda v: _zoho().query_sql(v, "select 1"),
    "amplitude": lambda v: _segment("chart_id", v),
}


@pytest.mark.parametrize("value", ["..", ".", "..;x", "..?x", "..#x", ".. ", " .."])
@pytest.mark.parametrize("read", READS.values(), ids=READS)
def test_a_read_refuses_an_identifier_that_leaves_its_place(sent, read, value):
    with pytest.raises(ValueError):
        read(value)
    assert sent == []


@pytest.mark.parametrize("url", ["https://other.example/x", "/services/data/v60.0/sobjects/User", "/services/data/v60.0/query/../sobjects/User", "//other.example/query/1", "", None])
def test_salesforce_follows_only_the_next_records_of_a_query(url):
    client = _bare(SalesforceClient)
    client._request = lambda *args, **kwargs: pytest.fail("a request left")
    with pytest.raises(ValueError, match="nextRecordsUrl"):
        client.query_more(url)


@pytest.mark.parametrize("url", ["/services/data/v60.0/query/01gRO0000016PIAYA2-2000", "/services/data/v60.0/queryAll/01gRO0000016PIAYA2-500"])
def test_salesforce_sends_the_next_records_address_as_given(url):
    client, seen = _bare(SalesforceClient), []
    client._request = lambda method, path: seen.append((method, path))
    client.query_more(url)
    assert seen == [("GET", url)]


def test_values_the_services_accept_leave_unchanged(sent):
    LuccaClient("k", "acme").get_user(12)
    GoCardlessClient("k").get_payment("PM000123")
    GrClient().vat("094014201")
    CognismClient("k").opt_out_by_email(" ada+a/b@example.test ")
    CognismClient("k").opt_out_by_id("YWJj/ZA+=")
    assert [url.split("/", 3)[3].split("?")[0] for url in sent] == [
        "api/v3/users/12", "payments/PM000123", "taxation_customs/vies/rest-api/ms/EL/vat/094014201",
        sent[3].split("/", 3)[3], sent[4].split("/", 3)[3]]
    assert sent[3].endswith("contact/optOut/email/ada%2Ba%2Fb@example.test")
    assert sent[4].endswith("contact/optOut/id/YWJj%2FZA%2B%3D")


def test_crunchbase_reads_a_name_copied_from_an_address():
    assert _crunchbase("https://www.crunchbase.com/person/h%C3%A9l%C3%A8ne-x?a=1") == _crunchbase("hélène-x")


def test_a_logo_is_asked_for_a_domain_only():
    with pytest.raises(ValueError):
        download_logo("a.example/../b")


@pytest.mark.parametrize("error", [UpstreamHTTPError(429, "slow", service="microsoft", retry_after=3), requests.ConnectionError("cut")])
def test_an_error_after_the_creation_of_a_draft_says_it_exists_and_keeps_its_cause(error):
    client = _bare(MailClient)

    def answer(method, path, **kwargs):
        if method == "POST":
            return {"id": "AAMk", "body": {}}
        raise error

    client._json = answer
    with pytest.raises(PartialWriteError, match="draft AAMk is created, not sent, but your text.*Do not create it again") as caught:
        client.create_reply_draft("AAMk0", body_html="x")
    assert caught.value.__cause__ is error and caught.value.done == {"draft_id": "AAMk"}


def test_gemini_takes_a_model_as_its_list_names_it():
    client = GeminiClient("k")
    assert client._url("models/gemini-3-pro", "generateContent") == client._url("gemini-3-pro", "generateContent")
    with pytest.raises(ValueError):
        client._url("models/../files", "generateContent")
