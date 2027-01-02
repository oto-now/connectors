"""`connectors/notion/connector.yaml` : les deux accès, et ce que le moteur de la lib en envoie. Aucun appel réel."""
from __future__ import annotations

import engine_fake
import pytest
import yaml

from fabrique.descriptions import CONNECTORS, check
from oto.connectors import engine

NOTION = CONNECTORS / "notion" / "connector.yaml"


def _description() -> dict:
    return yaml.safe_load(NOTION.read_text(encoding="utf-8"))


def test_the_description_is_version_2_0_0_and_passes_the_fabrique():
    description = _description()
    assert description["connector"]["version"] == "2.0.0"
    check(description, NOTION)


def test_the_integration_token_is_the_original_access():
    """Un compte connecté avant les accès n'en retient aucun : il s'ouvre par `key`, comme avant."""
    key, oauth = _description()["connector"]["accesses"]
    assert key["name"] == "key" and key["original"] is True and "original" not in oauth
    assert key["auth"] == {"kind": "bearer", "token": "token"} and key["modes"] == ["byo_user", "byo_org"]


def test_the_oauth_access_signs_a_person_in():
    """L'accès `oauth` : aucun droit, du JSON, HTTP Basic et `Notion-Version` au point de jeton et au retrait, qui n'admettent
    que deux versions, plus récentes que celle des fonctions."""
    oauth = _description()["connector"]["accesses"][1]
    auth = oauth["auth"]
    assert oauth["modes"] == ["byo_user"] and "credential" not in oauth
    assert auth["no_scopes"] is True and not {"scopes", "access_levels", "pkce"} & set(auth)
    assert auth["authorize_url"] == "https://api.notion.com/v1/oauth/authorize" and auth["authorize_params"] == {"owner": "user"}
    assert auth["token_url"] == "https://api.notion.com/v1/oauth/token"
    assert (auth["token_request"], auth["client_auth"]) == ("json", "basic")
    assert auth["token_headers"] == auth["revoke"]["headers"] == {"Notion-Version": "2026-12-01"}
    assert auth["refresh"] == "refresh_token" and auth["rotates"] is True
    assert auth["identity"] == {"function": "get_me", "path": "bot.owner.user.person.email", "subject": "id",
                                "workspace": "bot.workspace_name"}
    assert auth["revoke"]["url"] == "https://api.notion.com/v1/oauth/revoke"


@pytest.mark.parametrize("how, sent", [
    ({"credential": {"token": "k"}}, "Bearer k"),
    ({"access": "key", "credential": {"token": "k"}}, "Bearer k"),
    ({"access": "oauth", "credential": {}, "token": "t"}, "Bearer t"),
], ids=["no_access_retained", "key", "oauth"])
def test_get_me_reads_the_bot_by_each_access(how, sent):
    vendor = engine_fake.Vendor(engine_fake.answer(200, {"id": "b1"}))
    assert engine.call(_description(), "get_me", {}, session=engine_fake.session(vendor), **how) == {"id": "b1"}
    (request,) = vendor.requests
    assert request.url == "https://api.notion.com/v1/users/me"
    assert request.headers["Authorization"] == sent
    assert request.headers["Notion-Version"] == "2025-09-03"
