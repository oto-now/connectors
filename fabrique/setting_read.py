"""Règle 43 : un réglage que l'hôte lit auprès du service, avec la clé, quand elle est saisie (`settings[].read_from`).

L'adresse reçoit la clé, et n'est pas toujours sur l'hôte de l'API : chaque connecteur qui lit a sa ligne dans `READ_HOSTS`,
une liste fermée que la relecture voit changer. La règle se juge pour chaque accès, dans l'ordre de `REFUSALS` :

- `setting_read_auth` : la clé est saisie avec le compte et part en en-tête (`bearer`, `api_key` en en-tête, `basic`) ; ni
  consentement, ni échange de jeton, ni session, ni compte rattaché, ni champ que fournit l'hôte ;
- `setting_read_host` : l'hôte de l'adresse est celui de `READ_HOSTS` pour ce connecteur ;
- `setting_read_body` : le corps ne prend que des champs du credential, et seulement en `POST` ;
- `setting_read_twice` : un seul réglage se lit.

`read_value` juge une réponse comme l'hôte la juge, pour rejouer les cas communs : la lib ne fait pas cette lecture.
"""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

from oto.connectors.rules.checks import DescriptionError

#: Le seul hôte où chaque connecteur envoie la clé pour lire un réglage.
READ_HOSTS = {"payfit": "oauth.payfit.com"}
REFUSALS = ("setting_read_auth", "setting_read_host", "setting_read_body", "setting_read_twice")
#: Ce que l'hôte dit d'une lecture sans valeur : la clé refusée, le service en panne, une réponse sans valeur admise.
READ_REFUSALS = ("key_refused", "service_unavailable", "setting_unreadable")
SAFE_INTEGER = 2**53 - 1
SUBSTITUTABLE = re.compile(r"[A-Za-z0-9_-]+")


def setting_read_refusal(connector: dict, hosts: dict[str, str] = READ_HOSTS) -> tuple[str, str] | None:
    """Le premier refus de la règle 43, son code et ce qu'il faut écrire ; `None` quand la forme est admise."""
    read = [setting for setting in connector.get("settings", []) if "read_from" in setting]
    if not read:
        return None
    auth, credential = connector["auth"], connector.get("credential", [])
    typed = auth["kind"] in ("bearer", "basic") or (auth["kind"] == "api_key" and auth["in"] == "header")
    if not typed or "account_identity" in connector or any(field.get("holder") == "host" for field in credential):
        return "setting_read_auth", ("read_from sends the key of the account in a header: bearer, basic, or api_key in a header, "
                                     "every field entered with the account, without account_identity")
    fields = {field["name"] for field in credential}
    for setting in read:
        source = setting["read_from"]
        host = urlsplit(source["url"]).netloc
        if hosts.get(connector["name"]) != host:
            return "setting_read_host", (f"setting {setting['name']!r} sends the key to {host}: list that host for "
                                         f"{connector['name']} in READ_HOSTS (fabrique/setting_read.py)")
        body = source.get("body", {})
        if (body and source["method"] != "POST") or not set(body.values()) <= fields:
            return "setting_read_body", (f"setting {setting['name']!r}: read_from.body maps a name of the API to a credential "
                                         "field, in a POST only")
    if len(read) > 1:
        return "setting_read_twice", "one setting at most is read with the key"
    return None


def check_setting_read(connector: dict, where: str) -> None:
    """Règle 43, sur la description telle que la voit un accès."""
    refusal = setting_read_refusal(connector)
    if refusal is not None:
        raise DescriptionError(f"{where}: {refusal[0]}: {refusal[1]}")


def _at(answer: Any, path: str) -> Any:
    for name in path.split("."):
        if not isinstance(answer, dict) or name not in answer:
            return None
        answer = answer[name]
    return answer


def read_value(setting: dict, status: int, answer: Any) -> tuple[str | None, str | None]:
    """La valeur que porte une réponse, ou le refus (`READ_REFUSALS`) : l'un des deux est `None`."""
    source = setting["read_from"]
    if status in (401, 403):
        return None, "key_refused"
    if status == 429 or status >= 500:
        return None, "service_unavailable"
    if not 200 <= status < 300 or not isinstance(answer, dict):
        return None, "setting_unreadable"
    for path, expected in source.get("require", {}).items():
        found = _at(answer, path)
        if type(found) is not type(expected) or found != expected:
            return None, "key_refused"
    value = _at(answer, source["path"])
    if type(value) is int and abs(value) <= SAFE_INTEGER:
        value = str(value)
    if not isinstance(value, str) or not SUBSTITUTABLE.fullmatch(value) or not re.fullmatch(setting["pattern"], value):
        return None, "setting_unreadable"
    return value, None
