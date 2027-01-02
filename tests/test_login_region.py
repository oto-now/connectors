"""Un fournisseur à régions (règle 41, docs/conception/compte.md, « Un fournisseur à régions ») : chaque refus, et ce que la
sortie TypeScript en porte."""
import copy

import pytest
import yaml

from fabrique.descriptions import CONNECTORS, DescriptionError, check
from fabrique.login_address import HEADER_REFUSALS, REGION_REFUSALS, auth_urls_by_setting
from fabrique.typescript import connector_module
from oto.connectors import descriptions, engine
from oto.connectors.engine.errors import Unsupported

PATH = CONNECTORS / "zohodesk_user" / "connector.yaml"
SOURCE = yaml.safe_load(PATH.read_text(encoding="utf-8"))
AWAY = "https://login.example.com/oauth/v2/any"


def _check(mutate=lambda connector, functions: None):
    description = copy.deepcopy(SOURCE)
    mutate(description["connector"], description["functions"])
    return check(description, PATH)


def _fixed_token(connector, functions):
    del connector["auth"]["token_urls"]
    connector["auth"]["token_url"] = AWAY


def _fixed_api(connector, functions):
    del connector["base_urls"]
    connector["base_url"] = "https://api.example.com"


def _fixed_login(connector, functions):
    connector["auth"].update(
        authorize_url=AWAY, token_url=AWAY, scope_separator=",",
        identity={"url": AWAY, "path": "name", "subject": "id", "scopes": ["Desk.basic.READ"]},
        revoke={"url": AWAY, "token": "refresh_token", "client_auth": "basic"})
    for key in ("authorize_urls", "token_urls"):
        del connector["auth"][key]


def _second_setting(connector, functions):
    connector["settings"].append({"name": "other", "label": "Other", "type": "text", "pattern": "^x$"})
    connector["headers"] = {"X-Other": "{other}"}


@pytest.mark.parametrize("code, mutate", [
    ("login_region_setting", lambda c, f: c["settings"][0].update(default="eu")),
    ("login_region_setting", _second_setting),
    ("login_region_from_token", lambda c, f: c["auth"].update(from_token=["api_domain"])),
    ("login_region_missing", lambda c, f: c["auth"].pop("revoke")),
    ("login_region_missing", _fixed_token),
    ("login_region_missing", _fixed_api),
    ("login_region_query", lambda c, f: c["auth"]["identity"]["urls"]["values"].update(eu="https://desk.zoho.eu/me?type=all")),
    ("login_region_split", lambda c, f: c["auth"]["token_urls"]["values"].update(eu=c["auth"]["token_urls"]["values"]["com"])),
    ("login_region_split", lambda c, f: c["auth"]["revoke"]["urls"]["values"].update(com=AWAY)),
    ("login_identity_incomplete", lambda c, f: c["auth"]["identity"].pop("organization")),
    ("login_scope_separator", lambda c, f: c["auth"]["scopes"].append("a,b")),
    ("login_organization_header_unbounded", _fixed_login),
    ("login_organization_header_taken", lambda c, f: c["auth"].update(organization_header="authorization")),
    ("login_organization_header_taken", lambda c, f: c.update(headers={"ORGID": "1"})),
    ("login_organization_header_taken", lambda c, f: f[0]["call"]["constants"].update(headers={"orgid": "1"})),
    ("login_organization_header_taken", lambda c, f: f[1]["call"].update(headers={"OrgId": "article_id"}, path="/articles")),
])
def test_rule_41_refuses_a_region(code, mutate):
    assert code in (*REGION_REFUSALS, *HEADER_REFUSALS, "login_identity_incomplete")
    with pytest.raises(DescriptionError, match=f": {code}: "):
        _check(mutate)


@pytest.mark.parametrize("key, at", [("authorize_urls", "authorize_urls"), ("identity", "identity.urls"), ("revoke", "revoke.urls"),
                                     ("organization", "identity.organization.urls")])
def test_each_region_has_its_address_everywhere(key, at):
    def forget(connector, functions):
        del auth_urls_by_setting(connector["auth"])[at]["values"]["eu"]
        auth_urls_by_setting(connector["auth"])[at]["values"]["in"] = AWAY
    with pytest.raises(DescriptionError, match=f"auth.{at}.values must give a URL to each choice"):
        _check(forget)


@pytest.mark.parametrize("mutate", [
    lambda c, f: c["auth"].update(authorize_url=AWAY),
    lambda c, f: c["auth"]["identity"].update(url=AWAY),
    lambda c, f: c["auth"]["revoke"].update(url=AWAY),
    lambda c, f: c["auth"].update(scope_separator=";"),
    lambda c, f: c["auth"]["identity"]["organization"].update(url=AWAY),
], ids=["authorize", "identity", "revoke", "separator", "organization"])
def test_the_schema_refuses_two_addresses_and_unknown_keys(mutate):
    with pytest.raises(DescriptionError):
        _check(mutate)


def test_the_typescript_output_carries_every_key():
    source = connector_module(_check()).source
    for expected in ('"authorizeUrls": ', '"scopeSeparator": ","', '"organizationHeader": "orgId"', '"path": "data.id"', '"urls": '):
        assert expected in source, expected


def test_the_python_engine_refuses_what_it_would_leave_out():
    with pytest.raises(Unsupported, match="organization_header"):
        engine.call(descriptions.load("zohodesk_user"), "list_articles", {}, credential={}, token="test-token", settings={"region": "eu"})
