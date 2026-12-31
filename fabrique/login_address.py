"""Règle 41 : l'adresse de connexion d'un consentement (`oauth2_user`) qui vient d'un réglage `url`.

Le secret de l'application, le code d'autorisation et les jetons ne vont qu'à un hôte : celui que le réglage nomme, admis en
entier par son motif `host`. La règle se juge pour chaque accès, après les citations (règle 6), dans l'ordre de `REFUSALS` :

- `login_from_token_unbounded` : `base_url` ne commence par une valeur de `from_token` que si un réglage de connexion la
  borne : l'exécution exige qu'elle porte l'hôte de ce réglage ;
- `login_organization_unbounded` : `identity.organization` ne va qu'avec un tel réglage ;
- `login_host_missing` : le réglage déclare `host` ;
- `login_addresses_split` : l'autorisation, le jeton, l'identité (lue à une `url`) et la révocation commencent toutes par ce
  même réglage, et `base_url` par lui ou par une valeur de `from_token`, qu'il borne ;
- `login_identity_incomplete` : l'identité déclare `subject` et `organization`.
"""
from __future__ import annotations

import re

from oto.connectors.rules.checks import DescriptionError

HEAD = re.compile(r"^\{([a-z][a-z0-9_]*)\}")
REFUSALS = ("login_from_token_unbounded", "login_organization_unbounded", "login_host_missing", "login_addresses_split",
            "login_identity_incomplete")


def _head(address: str | None) -> str | None:
    """Le nom cité en tête d'une adresse, ou `None`."""
    match = HEAD.match(address or "")
    return match.group(1) if match else None


def _addresses(auth: dict) -> dict[str, str | None]:
    """Les adresses où vont le secret, le code ou un jeton ; `None` pour celle que rien n'écrit en gabarit."""
    addresses = {"authorize_url": auth["authorize_url"], "token_url": auth.get("token_url"),
                 "identity.url": auth["identity"].get("url")}
    if "revoke" in auth:
        addresses["revoke.url"] = auth["revoke"]["url"]
    return addresses


def login_setting(connector: dict) -> str | None:
    """Le réglage `url` dont vient l'adresse de connexion d'un `oauth2_user`, ou `None` quand ses adresses sont fixes."""
    auth = connector["auth"]
    if auth["kind"] != "oauth2_user":
        return None
    return next((name for name in map(_head, _addresses(auth).values()) if name is not None), None)


def login_address_refusal(connector: dict) -> tuple[str, str] | None:
    """Le premier refus de la règle 41, son code et ce qu'il faut écrire ; `None` quand la forme est admise."""
    auth = connector["auth"]
    if auth["kind"] != "oauth2_user":
        return None
    name = login_setting(connector)
    identity = auth["identity"]
    if name is None:
        head = _head(connector.get("base_url"))
        if head in auth.get("from_token", []):
            return "login_from_token_unbounded", (f"base_url starts with {{{head}}}, which the token response gives: authorize_url "
                                                  "and token_url must start with a url setting, whose host bounds it")
        if "organization" in identity:
            return "login_organization_unbounded", "identity.organization goes with a login address that comes from a url setting"
        return None
    setting = next(s for s in connector["settings"] if s["name"] == name)
    if "host" not in setting:
        return "login_host_missing", (f"the url setting {name!r} gives the login address: it must declare host, the anchored "
                                      "pattern of the whole hosts it admits")
    elsewhere = [f"auth.{at}" for at, address in _addresses(auth).items() if _head(address) != name]
    if _head(connector.get("base_url")) not in (name, *auth.get("from_token", [])):
        elsewhere.append("base_url")
    if elsewhere:
        return "login_addresses_split", (f"{', '.join(elsewhere)} must start with {{{name}}} too: the client secret, the code and "
                                         "the tokens go to one host only")
    missing = [key for key in ("subject", "organization") if key not in identity]
    if missing:
        return "login_identity_incomplete", (f"auth.identity must declare {' and '.join(missing)}: who consented, and in which "
                                             "organization of the provider")
    return None


def check_login_address(connector: dict, where: str) -> None:
    """Règle 41, sur la description telle que la voit un accès."""
    refusal = login_address_refusal(connector)
    if refusal is not None:
        raise DescriptionError(f"{where}: {refusal[0]}: {refusal[1]}")
