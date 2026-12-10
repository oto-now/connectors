"""Gestion des canaux Slack (`conversations.*`) — ce que le client ENVOIE, et sous quel jeton.

Chaque méthode est l'acte d'un AUTEUR, comme `post_message` : `as_user=True` agit en tant que la personne (ses propres
appartenances, sans app à inviter), `as_user=False` en tant que l'app, absent → `default_as_user` du client. Une
écriture ne retombe jamais sur l'autre jeton. Corps en JSON ; `users` en texte séparé par des virgules.
"""
import pytest

from oto.tools.slack.client import SlackClient, SlackError


def _espion(client):
    appels = []

    def fake(method, endpoint, as_user=None, **kwargs):
        appels.append({"method": method, "endpoint": endpoint, "as_user": as_user, **kwargs})
        return {"ok": True, "channel": {"id": "C1"}}

    client._request = fake
    return appels


CAS = [
    ("create_channel", {"name": "launch"}, "conversations.create", {"name": "launch"}),
    ("create_channel", {"name": "board", "is_private": True}, "conversations.create",
     {"name": "board", "is_private": True}),
    ("invite_to_channel", {"channel": "C1", "users": ["U1", "U2"]}, "conversations.invite",
     {"channel": "C1", "users": "U1,U2"}),
    ("invite_to_channel", {"channel": "C1", "users": "U1,U2"}, "conversations.invite",
     {"channel": "C1", "users": "U1,U2"}),
    ("remove_from_channel", {"channel": "C1", "user": "U1"}, "conversations.kick", {"channel": "C1", "user": "U1"}),
    ("archive_channel", {"channel": "C1"}, "conversations.archive", {"channel": "C1"}),
    ("rename_channel", {"channel": "C1", "name": "launch-2"}, "conversations.rename",
     {"channel": "C1", "name": "launch-2"}),
    ("set_channel_topic", {"channel": "C1", "topic": ""}, "conversations.setTopic", {"channel": "C1", "topic": ""}),
    ("set_channel_purpose", {"channel": "C1", "purpose": "Launch"}, "conversations.setPurpose",
     {"channel": "C1", "purpose": "Launch"}),
]


@pytest.mark.parametrize("methode, arguments, endpoint, corps", CAS)
def test_chaque_methode_envoie_son_corps_json(methode, arguments, endpoint, corps):
    c = SlackClient(bot_token="xoxb-1")
    appels = _espion(c)
    getattr(c, methode)(**arguments)
    a = appels[-1]
    assert (a["method"], a["endpoint"]) == ("POST", endpoint)
    assert a["json"] == corps
    assert "params" not in a and "data" not in a


@pytest.mark.parametrize("methode, arguments, endpoint, corps", CAS)
def test_l_auteur_choisi_part_sur_son_jeton(methode, arguments, endpoint, corps):
    c = SlackClient(bot_token="xoxb-1", user_token="xoxp-1")
    appels = _espion(c)
    getattr(c, methode)(**arguments, as_user=True)
    assert appels[-1]["as_user"] is True
    getattr(c, methode)(**arguments)
    assert appels[-1]["as_user"] is None          # → default_as_user, résolu par le transport


def test_jeton_reellement_choisi_par_le_transport(monkeypatch):
    envoyes = []

    class Reponse:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {"ok": True}

    def request(method, url, **kwargs):
        envoyes.append(kwargs["headers"]["Authorization"])
        return Reponse()

    import oto.tools.slack.client as mod
    monkeypatch.setattr(mod.requests, "request", request)
    c = SlackClient(bot_token="xoxb-1", user_token="xoxp-1")
    c.archive_channel("C1", as_user=True)
    c.archive_channel("C1")
    assert envoyes == ["Bearer xoxp-1", "Bearer xoxb-1"]
    with pytest.raises(ValueError, match="requires SLACK_BOT_TOKEN"):
        SlackClient(user_token="xoxp-1").archive_channel("C1")   # une écriture ne retombe pas


def test_desarchiver_part_toujours_sur_le_jeton_de_la_personne():
    """Slack refuse le jeton du bot sur `conversations.unarchive` : la personne seule, quel que soit le défaut."""
    c = SlackClient(bot_token="xoxb-1", user_token="xoxp-1")
    appels = _espion(c)
    c.unarchive_channel("C1")
    c.unarchive_channel("C1", as_user=True)
    assert [(a["endpoint"], a["as_user"], a["json"]) for a in appels] == [
        ("conversations.unarchive", True, {"channel": "C1"})] * 2
    with pytest.raises(ValueError, match="acts as the person only"):
        c.unarchive_channel("C1", as_user=False)
    assert len(appels) == 2                         # rien n'est parti


def test_desarchiver_sans_jeton_de_personne_est_refuse_avant_l_envoi():
    with pytest.raises(ValueError, match="requires SLACK_USER_TOKEN"):
        SlackClient(bot_token="xoxb-1").unarchive_channel("C1")


@pytest.mark.parametrize("code, statut", [
    ("already_in_channel", 409), ("already_archived", 409), ("not_archived", 409), ("name_taken", 409),
    ("cant_invite", 403), ("user_is_restricted", 403), ("cant_archive_general", 403), ("cant_kick_from_general", 403),
    ("invalid_name_specials", 400), ("cant_kick_self", 400), ("too_long", 400),
    ("not_authorized", 403), ("cant_archive_required", 403), ("method_not_supported_for_channel_type", 400),
])
def test_refus_des_actes_de_canal(code, statut):
    assert SlackError(code).status == statut
