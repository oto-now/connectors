"""Règle 41 : l'adresse de connexion d'un consentement (`oauth2_user`) qui vient d'un réglage, `url` ou `choice`.

Le secret de l'application, le code d'autorisation et les jetons ne vont qu'à un hôte : celui que le réglage nomme, admis en
entier par son motif `host`. La règle se juge pour chaque accès, après les citations (règle 6), dans l'ordre de `REFUSALS` :

- `login_from_token_unbounded` : `base_url` ne commence par une valeur de `from_token` que si un réglage de connexion la
  borne : l'exécution exige qu'elle porte l'hôte de ce réglage ;
- `login_organization_unbounded` : `identity.organization` ne va qu'avec un tel réglage ;
- `login_host_missing` : le réglage déclare `host` ;
- `login_addresses_split` : l'autorisation, le jeton, l'identité (lue à une `url`) et la révocation commencent toutes par ce
  même réglage, et `base_url` par lui ou par une valeur de `from_token`, qu'il borne ;
- `login_identity_incomplete` : l'identité déclare `subject` et `organization`.

Chez un fournisseur à régions, l'adresse vient d'une liste fermée (`authorize_urls`) : toutes sont écrites dans la description,
et l'API peut avoir un autre hôte que la connexion. Dans l'ordre de `REGION_REFUSALS`, avant `login_identity_incomplete` :

- `login_region_setting` : un seul réglage, `choice`, sans défaut : un administrateur la choisit avec l'application ;
- `login_region_from_token` : pas de `from_token`, aucune adresse ne vient d'une réponse ;
- `login_region_missing` : l'autorisation, le jeton, la révocation, l'identité et l'API ont chacune une adresse par région ;
- `login_region_query` : aucune ne porte de query ni de fragment (`identity.query` dit les paramètres de l'identité) ;
- `login_region_split` : l'autorisation, le jeton et la révocation d'une région ont le même hôte.

Dans les deux formes, `HEADER_REFUSALS` : `login_scope_separator`, aucun droit ne contient `scope_separator` ;
`login_organization_header_unbounded`, `organization_header` ne va qu'avec une adresse de connexion qui vient d'un réglage ;
`login_organization_header_taken`, il n'est ni `Authorization`, ni un en-tête du connecteur ou d'une fonction.
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from oto.connectors.rules.checks import DescriptionError

HEAD = re.compile(r"^\{([a-z][a-z0-9_]*)\}")
REFUSALS = ("login_from_token_unbounded", "login_organization_unbounded", "login_host_missing", "login_addresses_split",
            "login_identity_incomplete")
REGION_REFUSALS = ("login_region_setting", "login_region_from_token", "login_region_missing", "login_region_query",
                   "login_region_split")
HEADER_REFUSALS = ("login_scope_separator", "login_organization_header_unbounded", "login_organization_header_taken")
#: Les adresses d'une région où vont le secret, le code ou le jeton de rafraîchissement : un seul hôte.
SECRET_ADDRESSES = ("authorize_urls", "token_urls", "revoke.urls")


def _head(address: str | None) -> str | None:
    """Le nom cité en tête d'une adresse, ou `None`."""
    match = HEAD.match(address or "")
    return match.group(1) if match else None


def auth_urls_by_setting(auth: dict) -> dict[str, dict]:
    """Les adresses par valeur d'un réglage que déclare un `auth`, par leur chemin."""
    organization = auth.get("identity", {}).get("organization")
    found = {"authorize_urls": auth.get("authorize_urls"), "token_urls": auth.get("token_urls"),
             "revoke.urls": auth.get("revoke", {}).get("urls"), "identity.urls": auth.get("identity", {}).get("urls"),
             "identity.organization.urls": organization.get("urls") if isinstance(organization, dict) else None}
    return {at: urls for at, urls in found.items() if urls is not None}


def _addresses(auth: dict) -> dict[str, str | None]:
    """Les adresses où vont le secret, le code ou un jeton ; `None` pour celle que rien n'écrit en gabarit."""
    addresses = {"authorize_url": auth.get("authorize_url"), "token_url": auth.get("token_url"),
                 "identity.url": auth["identity"].get("url")}
    if "revoke" in auth:
        addresses["revoke.url"] = auth["revoke"].get("url")
    return addresses


def login_setting(connector: dict) -> str | None:
    """Le réglage `url` dont vient l'adresse de connexion d'un `oauth2_user`, ou `None` quand ses adresses sont fixes."""
    auth = connector["auth"]
    if auth["kind"] != "oauth2_user":
        return None
    return next((name for name in map(_head, _addresses(auth).values()) if name is not None), None)


def _incomplete_identity(identity: dict) -> tuple[str, str] | None:
    missing = [key for key in ("subject", "organization") if key not in identity]
    if not missing:
        return None
    return "login_identity_incomplete", (f"auth.identity must declare {' and '.join(missing)}: who consented, and in which "
                                         "organization of the provider")


def _region_refusal(connector: dict) -> tuple[str, str] | None:
    """Le premier refus d'un fournisseur à régions ; que chaque région ait son adresse se juge avec les réglages (règle 6)."""
    auth = connector["auth"]
    settings = connector.get("settings", [])
    if len(settings) != 1 or settings[0]["type"] != "choice" or "default" in settings[0]:
        return "login_region_setting", ("the region is the single setting of the connector, a choice without default: an "
                                        "administrator chooses it with the OAuth application")
    if "from_token" in auth:
        return "login_region_from_token", "from_token does not go with a region: every address is in the description"
    declared = auth_urls_by_setting(auth)
    if "base_urls" in connector:
        declared["base_urls"] = connector["base_urls"]
    missing = [at for at in (*SECRET_ADDRESSES, "identity.urls", "base_urls") if at not in declared]
    if missing:
        return "login_region_missing", f"{', '.join(missing)}: a region needs its own address there too"
    queried = [at for at, urls in declared.items() if any("?" in url or "#" in url for url in urls["values"].values())]
    if queried:
        return "login_region_query", f"{', '.join(queried)}: no query nor fragment (identity.query gives the parameters of the identity)"
    for region in settings[0]["choices"]:
        hosts = {at: urlsplit(declared[at]["values"][region]).netloc for at in SECRET_ADDRESSES}
        elsewhere = [at for at, host in hosts.items() if host != hosts["authorize_urls"]]
        if elsewhere:
            return "login_region_split", (f"{', '.join(elsewhere)} of {region} must be on the host of authorize_urls: the client "
                                          "secret, the code and the refresh token go to one host only")
    return _incomplete_identity(auth["identity"])


def _header_refusal(connector: dict, functions: list[dict]) -> tuple[str, str] | None:
    """Ce qui joint les droits, et l'en-tête de l'organisation, que l'hôte pose seul."""
    auth = connector["auth"]
    separator = auth.get("scope_separator")
    scopes = [*auth.get("scopes", []), *auth["identity"].get("scopes", []),
              *(scope for level in auth.get("access_levels", {}).values() for scope in level["scopes"])]
    if separator is not None and any(separator in scope for scope in scopes):
        return "login_scope_separator", f"a scope holds {separator!r}, which joins the scopes"
    header = auth.get("organization_header")
    if header is None:
        return None
    if login_setting(connector) is None and "authorize_urls" not in auth:
        return "login_organization_header_unbounded", "organization_header goes with a login address that comes from a setting"
    taken = {"authorization": "the access token"} | {name.lower(): "the connector" for name in connector.get("headers") or {}}
    for function in functions:
        call = function.get("call", {})
        for names in (call.get("headers", {}), call.get("constants", {}).get("headers", {})):
            taken |= {name.lower(): f"function {function['name']}" for name in names}
    if header.lower() in taken:
        return "login_organization_header_taken", f"the header {header!r} is set by {taken[header.lower()]}: the host alone sets it"
    return None


def login_address_refusal(connector: dict, functions: list[dict]) -> tuple[str, str] | None:
    """Le premier refus de la règle 41, son code et ce qu'il faut écrire ; `None` quand la forme est admise."""
    auth = connector["auth"]
    if auth["kind"] != "oauth2_user":
        return None
    by_region = _region_refusal if auth_urls_by_setting(auth) else _login_url_refusal
    return by_region(connector) or _header_refusal(connector, functions)


def _login_url_refusal(connector: dict) -> tuple[str, str] | None:
    """Le premier refus d'une adresse de connexion fixe, ou qui vient d'un réglage `url`."""
    auth = connector["auth"]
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
    return _incomplete_identity(identity)


def check_login_address(connector: dict, where: str, functions: list[dict]) -> None:
    """Règle 41, sur la description telle que la voit un accès."""
    refusal = login_address_refusal(connector, functions)
    if refusal is not None:
        raise DescriptionError(f"{where}: {refusal[0]}: {refusal[1]}")
