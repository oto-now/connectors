"""Matched Audiences (DMP segments) du connecteur LinkedIn Ads.

Aucun réseau : une doublure de session capture les appels. Vérifié ici : la lecture des
segments (finder `q=account` à l'URN encodé, segment, destination), le consentement
séparé (`AUDIENCE_SCOPES` sur-ensemble des portées de lecture, demandé seulement sur
demande), le hachage des emails (règle de LinkedIn, jamais d'email en clair dans un
corps ni dans un message d'erreur), le découpage par lots de 5 000, le reçu par index
(refus locaux et refus de LinkedIn élément par élément), la création (id lu dans
`x-restli-id`), la suppression, et que les écritures ne suivent aucune redirection.
"""
from __future__ import annotations

import hashlib
import json
from urllib.parse import parse_qs, urlparse

import pytest

from oto.tools.common.errors import UpstreamHTTPError
from oto.tools.linkedin_ads import LinkedInAudiencesClient, auth, hash_email
from oto.tools.linkedin_ads import audiences as aud
from oto.tools.linkedin_ads import client as mod

BASE = "https://api.linkedin.com/rest"
COMPTE = "516848833"


class _Reponse:
    def __init__(self, status=200, payload=None, headers=None):
        self.status_code = status
        self._payload = {} if payload is None else payload
        self.headers = headers or {}
        self.text = json.dumps(self._payload)
        self.request = None

    def json(self):
        return self._payload


class _Session:
    def __init__(self):
        self.headers: dict = {}
        self.appels: list = []
        self.reponses: list = []

    def _rendre(self):
        return self.reponses.pop(0) if self.reponses else _Reponse(201, {})

    def get(self, url, headers=None, timeout=None, allow_redirects=True):
        self.appels.append({"verbe": "GET", "url": url, "headers": headers or {},
                            "allow_redirects": allow_redirects})
        return self._rendre()

    def post(self, url, json=None, headers=None, timeout=None, allow_redirects=True):
        self.appels.append({"verbe": "POST", "url": url, "json": json,
                            "headers": headers or {}, "timeout": timeout,
                            "allow_redirects": allow_redirects})
        return self._rendre()

    def delete(self, url, timeout=None, allow_redirects=True):
        self.appels.append({"verbe": "DELETE", "url": url, "timeout": timeout,
                            "allow_redirects": allow_redirects})
        return self._rendre()


@pytest.fixture
def li():
    c = LinkedInAudiencesClient("JETON")
    c.session = _Session()
    return c


def _sha(email: str) -> str:
    return hashlib.sha256(email.encode()).hexdigest()


# --- consentement -----------------------------------------------------------------------

def test_audience_scopes_are_a_superset_of_the_read_scopes_without_rw_ads():
    assert auth.SCOPES == ("r_ads", "r_ads_reporting")
    assert auth.AUDIENCE_SCOPES == ("r_ads", "r_ads_reporting", "rw_dmp_segments")
    assert set(auth.SCOPES) < set(auth.AUDIENCE_SCOPES)
    assert "rw_ads" not in auth.AUDIENCE_SCOPES


def test_authorize_url_asks_audiences_only_on_request():
    url = auth.authorize_url("CID", "https://h.test/cb", "S1", scopes=auth.AUDIENCE_SCOPES)
    assert parse_qs(urlparse(url).query)["scope"] == ["r_ads r_ads_reporting rw_dmp_segments"]
    assert auth.authorize_url("CID", "https://h.test/cb", "S1") == auth.authorize_url(
        "CID", "https://h.test/cb", "S1", scopes=auth.SCOPES)


@pytest.mark.parametrize("scopes", [(), ("rw_ads",), ("r_ads", "w_member_social")])
def test_an_unknown_or_empty_scope_set_is_refused(scopes):
    with pytest.raises(ValueError, match="scopes"):
        auth.authorize_url("CID", "https://h.test/cb", "S1", scopes=scopes)


# --- lectures (GET, dans le client en lecture seule) -------------------------------------

def test_segments_of_an_account_use_the_account_finder_with_an_encoded_urn(li):
    li.session.reponses.append(_Reponse(payload={"elements": [], "paging": {}}))
    li.list_segments(COMPTE, start=10, count=50)
    appel = li.session.appels[-1]
    assert appel["verbe"] == "GET" and appel["allow_redirects"] is False
    assert appel["url"] == (f"{BASE}/dmpSegments?q=account&account=urn%3Ali%3A"
                            f"sponsoredAccount%3A{COMPTE}&start=10&count=50")


def test_segment_and_destination_reads(li):
    li.get_segment("11204")
    li.get_segment_destination(11204)
    assert [a["url"] for a in li.session.appels] == [
        f"{BASE}/dmpSegments/11204", f"{BASE}/dmpSegments/11204/destinations/LINKEDIN"]


@pytest.mark.parametrize("valeur", ["", "12a", "../1", None, True, "1/users", "\u0661\u0662"])
def test_only_digits_reach_a_segment_path(li, valeur):
    with pytest.raises(ValueError, match="segment_id"):
        li.get_segment(valeur)
    assert li.session.appels == []


def test_segment_paging_bounds(li):
    with pytest.raises(ValueError):
        li.list_segments(COMPTE, count=101)
    with pytest.raises(ValueError):
        li.list_segments(COMPTE, start=-1)
    assert li.session.appels == []


# --- hachage ------------------------------------------------------------------------------

def test_hash_email_follows_linkedin_rule():
    assert hash_email("  Jane.Doe@Example.COM ") == _sha("jane.doe@example.com")
    assert hash_email("jane . doe@example.com") == _sha("jane.doe@example.com")


def test_an_already_hashed_value_is_not_hashed_twice():
    h = _sha("jane@example.com")
    assert hash_email(h) == h
    assert hash_email(h.upper()) == h


@pytest.mark.parametrize("valeur", ["jane", "@example.com", "jane@", "jane@localhost", 42,
                                    "ab" * 31])
def test_what_is_neither_an_email_nor_a_digest_is_refused_without_being_quoted(valeur):
    with pytest.raises(ValueError) as e:
        hash_email(valeur)
    assert str(valeur) not in str(e.value) or isinstance(valeur, int)


# --- membres --------------------------------------------------------------------------------

def test_users_are_sent_hashed_in_a_batch_create(li):
    li.session.reponses.append(_Reponse(200, {"elements": [{"status": 201}, {"status": 201}]}))
    recu = li.stream_users("10804", "ADD", [
        {"email": "Jane@Example.com", "firstName": "Jane", "lastName": "Doe",
         "title": "x" * 150, "company": "ACME", "country": "fr"},
        {"firstName": "Mike", "lastName": "Smith"},
    ])
    assert recu == {"total": 2, "succeeded": 2, "unconfirmed": [], "failed": []}
    appel = li.session.appels[-1]
    assert appel["verbe"] == "POST" and appel["url"] == f"{BASE}/dmpSegments/10804/users"
    assert appel["headers"]["X-RestLi-Method"] == "BATCH_CREATE"
    assert appel["allow_redirects"] is False and appel["timeout"] == mod.HTTP_TIMEOUT
    premier = appel["json"]["elements"][0]
    assert premier["userIds"] == [{"idType": "SHA256_EMAIL",
                                   "idValue": _sha("jane@example.com")}]
    assert premier["action"] == "ADD" and premier["country"] == "FR"
    assert len(premier["title"]) == 100
    assert "jane@example.com" not in json.dumps(appel["json"]).lower()


def test_local_refusals_are_indexed_and_not_sent(li):
    li.session.reponses.append(_Reponse(200, {"elements": [{"status": 201}]}))
    recu = li.stream_users("10804", "REMOVE", [
        {"firstName": "Seul"},                       # ni email ni nom complet
        {"email": "ok@example.com"},
        {"email": "pas-un-email"},
        {"email": "a@b.co", "country": "France"},
        {"email": "a@b.co", "cle@example.com": "x"},  # clé inconnue
    ])
    assert recu["total"] == 5 and recu["succeeded"] == 1
    assert [f["index"] for f in recu["failed"]] == [0, 2, 3, 4]
    assert "pas-un-email" not in json.dumps(recu)
    assert "cle@example.com" not in json.dumps(recu) and "accepted: email" in recu["failed"][3]["error"]
    assert len(li.session.appels[-1]["json"]["elements"]) == 1
    assert li.session.appels[-1]["json"]["elements"][0]["action"] == "REMOVE"


def test_linkedin_per_element_refusals_map_back_to_the_caller_index(li):
    li.session.reponses.append(_Reponse(200, {"elements": [
        {"status": 201},
        {"status": 400, "error": {"message": "Validation failed because [...]",
                                  "status": 400}},
    ]}))
    recu = li.stream_users("10804", "ADD", [{"email": "pas-un-email"},
                                            {"email": "a@b.co"}, {"email": "c@d.co"}])
    assert recu["succeeded"] == 1
    assert recu["failed"][0]["index"] == 0
    assert recu["failed"][1] == {"index": 2, "error": "refused by LinkedIn (status 400)"}
    assert "Validation" not in json.dumps(recu)


def test_more_than_5000_members_are_split_into_chunks(li):
    membres = [{"email": f"p{i}@example.com"} for i in range(aud.MAX_BATCH + 2)]
    li.session.reponses += [_Reponse(200, {"elements": [{"status": 201}] * n}) for n in (aud.MAX_BATCH, 2)]
    recu = li.stream_users("10804", "ADD", membres)
    tailles = [len(a["json"]["elements"]) for a in li.session.appels]
    assert tailles == [aud.MAX_BATCH, 2]
    assert recu == {"total": aud.MAX_BATCH + 2, "succeeded": aud.MAX_BATCH + 2,
                    "unconfirmed": [], "failed": []}


class _Illisible(_Reponse):
    def json(self):
        raise ValueError("pas du JSON")


@pytest.mark.parametrize("action", ["ADD", "REMOVE"])
@pytest.mark.parametrize("reponse", [
    _Reponse(201, {}), _Reponse(200, {"elements": []}), _Reponse(200, []), _Illisible(200),
    _Reponse(200, {"elements": [{"status": 201}]}),                  # un état pour deux envois
    _Reponse(200, {"elements": [{}, {"status": "201"}]}),            # aucun état lisible
])
def test_a_2xx_without_a_status_per_element_is_not_a_success(li, action, reponse):
    li.session.reponses.append(reponse)
    recu = li.stream_users("10804", action, [
        {"firstName": "Seul"}, {"email": "a@b.co"}, {"email": "c@d.co"}])
    assert recu["succeeded"] == 0 and recu["unconfirmed"] == [1, 2]
    assert [f["index"] for f in recu["failed"]] == [0]


def test_a_missing_status_leaves_the_others_as_answered(li):
    li.session.reponses.append(_Reponse(200, {"elements": [{"status": 201}, None, {"status": 400}]}))
    recu = li.stream_users("10804", "ADD", [{"email": f"p{i}@example.com"} for i in range(3)])
    assert recu == {"total": 3, "succeeded": 1, "unconfirmed": [1],
                    "failed": [{"index": 2, "error": "refused by LinkedIn (status 400)"}]}


def test_nothing_is_sent_when_every_member_is_refused(li):
    recu = li.stream_users("10804", "ADD", [{"firstName": "Seul"}])
    assert recu["succeeded"] == 0 and len(recu["failed"]) == 1
    assert li.session.appels == []


def test_a_bad_action_is_refused_before_any_call(li):
    with pytest.raises(ValueError, match="action"):
        li.stream_users("10804", "UPSERT", [{"email": "a@b.co"}])
    assert li.session.appels == []


def test_a_whole_batch_refusal_is_a_typed_upstream_error(li):
    li.session.reponses.append(_Reponse(429, {"message": "Too many requests"},
                                        headers={"Retry-After": "60"}))
    with pytest.raises(UpstreamHTTPError) as e:
        li.stream_users("10804", "ADD", [{"email": "a@b.co"}])
    assert e.value.status_code == 429 and e.value.service == "linkedin_ads"


def test_companies(li):
    li.session.reponses.append(_Reponse(200, {"elements": [{"status": 201}]}))
    recu = li.stream_companies("10804", "ADD", [
        {"companyName": "ACME", "companyWebsiteDomain": "ACME.com"},
        {"organizationUrn": "urn:li:company:1"},
        {},
    ])
    appel = li.session.appels[-1]
    assert appel["url"] == f"{BASE}/dmpSegments/10804/companies"
    assert appel["json"]["elements"] == [{"action": "ADD", "companyName": "ACME",
                                          "companyWebsiteDomain": "acme.com"}]
    assert recu["succeeded"] == 1 and [f["index"] for f in recu["failed"]] == [1, 2]


# --- segments -------------------------------------------------------------------------------

def test_create_segment_reads_the_new_id_from_the_header(li):
    li.session.reponses.append(_Reponse(201, {}, headers={"x-restli-id": "10804"}))
    out = li.create_segment(COMPTE, "Prospects Q1", source_platform="PARTNER_API")
    assert out == {"id": "10804", "account": f"urn:li:sponsoredAccount:{COMPTE}",
                   "name": "Prospects Q1", "type": "USER"}
    appel = li.session.appels[-1]
    assert appel["url"] == f"{BASE}/dmpSegments" and appel["allow_redirects"] is False
    assert "X-RestLi-Method" not in appel["headers"]
    assert appel["json"] == {"name": "Prospects Q1",
                             "account": f"urn:li:sponsoredAccount:{COMPTE}",
                             "type": "USER", "sourcePlatform": "PARTNER_API",
                             "destinations": [{"destination": "LINKEDIN"}]}


def test_a_creation_without_an_id_says_the_segment_may_exist(li):
    li.session.reponses.append(_Reponse(201, {}))
    with pytest.raises(aud.SegmentNotConfirmed, match="may exist.*list_segments"):
        li.create_segment(COMPTE, "Prospects Q1", source_platform="PARTNER_API")
    assert len(li.session.appels) == 1


@pytest.mark.parametrize("kwargs", [
    {"name": "", "source_platform": "PARTNER_API"},
    {"name": "x", "source_platform": "LIST_UPLOAD"},
    {"name": "x", "source_platform": "PARTNER_API", "segment_type": "USER_LIST_UPLOAD"},
])
def test_create_segment_checks_before_any_call(li, kwargs):
    with pytest.raises(ValueError):
        li.create_segment(COMPTE, **kwargs)
    assert li.session.appels == []


def test_delete_segment(li):
    li.session.reponses.append(_Reponse(204, {}))
    assert li.delete_segment("10804") == {"id": "10804", "deleted": True}
    appel = li.session.appels[-1]
    assert appel["verbe"] == "DELETE" and appel["url"] == f"{BASE}/dmpSegments/10804"
    assert appel["allow_redirects"] is False


def test_a_redirect_on_a_write_is_refused(li):
    li.session.reponses.append(_Reponse(307, {}, headers={"Location": "https://ailleurs.test"}))
    with pytest.raises(Exception):
        li.stream_users("10804", "ADD", [{"email": "a@b.co"}])
