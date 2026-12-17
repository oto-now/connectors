"""La description discord, jouée par le moteur (`oto.connectors.engine`) contre un faux tiers, sans réseau.

Discord n'a pas de client Python : la description est la seule source des requêtes. Ici, ce qu'elle envoie (le jeton
du bot sous le préfixe `Bot `, l'en-tête User-Agent d'un bot, les chemins), le corps d'un message (mentions toujours
coupées, la réponse à un message seulement quand elle est demandée), et sa table d'erreurs.
"""
from __future__ import annotations

import pytest

from engine_fake import answer, play, sent
from oto.connectors import descriptions
from oto.connectors.engine import transport

BASE = "https://discord.com/api/v10"
TOKEN = "test-token-not-real-0123456789"
CHANNEL = "100000000000000002"


@pytest.fixture(autouse=True)
def _no_wait(monkeypatch):
    monkeypatch.setattr(transport, "_sleep", lambda seconds: None)


@pytest.fixture(scope="module")
def discord() -> dict:
    return descriptions.load("discord")


def _one(description: dict, function: str, arguments: dict, body=None, status: int = 200):
    result, vendor = play(description, function, arguments, answer(status, body if body is not None else {}),
                          credential={"bot_token": TOKEN})
    (request,) = vendor.requests
    return result, sent(request, BASE)


def test_functions_and_classes(discord):
    assert {f["name"]: f["class"] for f in discord["functions"]} == {
        "get_me": "read", "list_servers": "read", "list_channels": "read", "post_message": "sensitive"}
    assert discord["connector"]["modes"] == ["byo_org", "byo_user"]
    assert discord["connector"]["probe"] == {"function": "get_me"}


def test_the_token_goes_with_the_bot_prefix_and_a_bot_user_agent(discord):
    _, parts = _one(discord, "get_me", {}, {"id": "100000000000000009", "username": "reports", "bot": True})
    assert (parts["method"], parts["path"], parts["query"]) == ("GET", "/users/@me", [])
    assert parts["headers"]["authorization"] == f"Bot {TOKEN}"
    assert parts["headers"]["user-agent"] == (
        f"DiscordBot (https://github.com/oto-now/connectors, {discord['connector']['version']})")


def test_channels_of_a_server(discord):
    _, parts = _one(discord, "list_channels", {"guild_id": "100000000000000001"},
                    [{"id": CHANNEL, "name": "general", "type": 0, "permission_overwrites": []}])
    assert (parts["method"], parts["path"]) == ("GET", "/guilds/100000000000000001/channels")


def test_a_message_never_pings_anyone(discord):
    _, parts = _one(discord, "post_message", {"channel_id": CHANNEL, "content": "Daily list ready @everyone"},
                    {"id": "100000000000000004", "channel_id": CHANNEL})
    assert (parts["method"], parts["path"]) == ("POST", f"/channels/{CHANNEL}/messages")
    assert parts["body"] == {"content": "Daily list ready @everyone", "allowed_mentions": {"parse": []}}


def test_a_reply_names_the_message(discord):
    _, parts = _one(discord, "post_message",
                    {"channel_id": CHANNEL, "content": "Done.", "reply_to": "100000000000000003"},
                    {"id": "100000000000000005", "channel_id": CHANNEL})
    assert parts["body"] == {"content": "Done.", "message_reference": {"message_id": "100000000000000003"},
                             "allowed_mentions": {"parse": []}}


def test_a_message_is_2000_characters_at_most(discord):
    (post,) = [f for f in discord["functions"] if f["name"] == "post_message"]
    assert post["input"]["properties"]["content"]["maxLength"] == 2000
    assert post["confirm"]["summary"]


@pytest.mark.parametrize("status,code", [(401, "token_refused"), (403, "forbidden"), (404, "not_found")])
def test_errors(discord, status, code):
    with pytest.raises(Exception) as caught:
        _one(discord, "post_message", {"channel_id": CHANNEL, "content": "Hello"},
             {"code": 0, "message": "refused"}, status=status)
    assert code in str(getattr(caught.value, "code", "")) + str(caught.value)
