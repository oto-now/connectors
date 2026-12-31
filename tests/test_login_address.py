"""L'adresse de connexion d'un consentement qui vient d'un réglage `url` (règle 41, docs/conception/compte.md, « L'adresse
de connexion d'un consentement »), et l'hôte entier qu'un tel réglage admet (cas communs `setting_host.yaml`)."""
import copy

import pytest
import yaml

from fabrique import setting_host_cases
from fabrique.descriptions import CONNECTORS, DescriptionError, check, load_all
from fabrique.login_address import REFUSALS, login_setting
from fabrique.typescript import connector_module
from oto.connectors.engine.address import account_settings
from oto.connectors.engine.errors import AccountSettingError
from oto.connectors.rules.setting_host import same_host, setting_host_problem

CASES = setting_host_cases.load()
PATH = CONNECTORS / "salesforce" / "connector.yaml"
SOURCE = yaml.safe_load(PATH.read_text(encoding="utf-8"))
SETTING = SOURCE["connector"]["settings"][0]


def _ids(cases):
    return [case["name"] for case in cases]


@pytest.mark.parametrize("case", CASES["accepted"], ids=_ids(CASES["accepted"]))
def test_a_my_domain_is_accepted_by_the_engine(case):
    assert account_settings({"settings": [SETTING]}, {"login_url": case["value"]}) == {"login_url": case["value"]}


@pytest.mark.parametrize("case", CASES["refused"], ids=_ids(CASES["refused"]))
def test_any_other_address_is_refused_by_the_engine_without_quoting_it(case):
    with pytest.raises(AccountSettingError) as refused:
        account_settings({"settings": [SETTING]}, {"login_url": case["value"]})
    assert not case["value"].strip() or case["value"].strip() not in str(refused.value)


@pytest.mark.parametrize("case", CASES["same_host"], ids=_ids(CASES["same_host"]))
def test_the_address_of_a_token_response_is_compared_whole(case):
    assert same_host(case["login"], case["given"]) is case["same"]


def test_a_pattern_never_admits_a_part_of_the_host():
    """Une alternative mal ancrée ne laisse pas passer un hôte plus long."""
    loose = r"^a\.example\.com|b\.example\.com$"
    assert setting_host_problem(loose, "https://a.example.com") is None
    assert setting_host_problem(loose, "https://a.example.com.example.net") is not None
    assert setting_host_problem(loose, "https://x.b.example.com") is not None


def _fixed(auth):
    auth.update(authorize_url="https://login.example.com/authorize", token_url="https://login.example.com/token",
                identity={"url": "https://login.example.com/me", "path": "name", "subject": "id", "scopes": ["id"]},
                revoke={"url": "https://login.example.com/revoke", "token": "refresh_token", "client_auth": "none"})


def _without_setting(connector, organization=False):
    _fixed(connector["auth"])
    del connector["settings"]
    if organization:
        connector["base_url"] = "https://api.example.com"
        connector["auth"]["identity"]["organization"] = "org"


@pytest.mark.parametrize("code, mutate", [
    ("login_from_token_unbounded", _without_setting),
    ("login_organization_unbounded", lambda c: _without_setting(c, organization=True)),
    ("login_host_missing", lambda c: c["settings"][0].pop("host")),
    ("login_addresses_split", lambda c: c["auth"].update(authorize_url="https://login.salesforce.com/services/oauth2/authorize")),
    ("login_addresses_split", lambda c: c["auth"].update(token_url="https://login.salesforce.com/services/oauth2/token")),
    ("login_addresses_split", lambda c: c["auth"]["identity"].update(url="https://login.salesforce.com/services/oauth2/userinfo")),
    ("login_addresses_split", lambda c: c["auth"]["revoke"].update(url="https://login.salesforce.com/services/oauth2/revoke")),
    ("login_addresses_split", lambda c: c.update(base_url="https://api.example.com")),
    ("login_identity_incomplete", lambda c: c["auth"]["identity"].pop("organization")),
], ids=["from_token", "organization", "host", "authorize", "token", "identity", "revoke", "base_url", "identity_incomplete"])
def test_rule_41_refuses(code, mutate):
    assert code in REFUSALS
    description = copy.deepcopy(SOURCE)
    mutate(description["connector"])
    with pytest.raises(DescriptionError, match=f": {code}: "):
        check(description, PATH)


@pytest.mark.parametrize("key", ["identity", "revoke"])
def test_an_address_cites_only_a_declared_url_setting_at_its_head(key):
    description = copy.deepcopy(SOURCE)
    description["connector"]["auth"][key]["url"] = "{instance_url}/services/oauth2/any"
    with pytest.raises(DescriptionError, match=f"auth.{key}.url cites {{instance_url}}, which is not a declared setting"):
        check(description, PATH)


def test_no_other_consent_has_a_login_address_from_a_setting():
    """L'exigence nouvelle ne touche ni les consentements à adresses fixes, ni les réglages `url` des autres modes."""
    described = load_all(CONNECTORS)
    assert [d.name for d in described if d.data["connector"].get("auth") and login_setting(d.data["connector"])] == ["salesforce"]
    assert {d.name for d in described for s in d.data["connector"].get("settings", []) if "host" in s} == {"salesforce"}


def test_the_typescript_output_carries_the_host_and_the_addresses():
    source = connector_module(check(copy.deepcopy(SOURCE), PATH)).source
    for expected in ('"organization": "organization_id"', '"url": "{login_url}/services/oauth2/revoke"', 'trailblaze'):
        assert expected in source
