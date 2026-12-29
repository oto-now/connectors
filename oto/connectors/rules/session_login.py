"""La connexion par session (`auth.kind: session_login`, docs/conception/compte.md, « La connexion par session ») : la règle 37
de la fabrique, et les lectures que les deux moteurs font pareil : le motif du cookie, la durée de la session et la page qui
dit la session fermée.

Les cas communs, `connectors/_cases/session_login.json`, sont ceux d'oto-core, à l'octet près : le motif s'y lit en
correspondance entière, un chiffre est ASCII, un booléen n'est pas un nombre. En Python, `$` admet un retour à la ligne
final et `\\d` tout chiffre Unicode : d'où `fullmatch` et des classes écrites.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Optional

from .checks import DescriptionError

KIND = "session_login"
#: Une session se garde de 5 minutes à une heure, quoi que dise le service.
LIFE_MIN_S = 300
LIFE_MAX_S = 3600
#: Ce que compte au plus un cookie de session, nom compris.
COOKIE_MAX = 4096

#: Un chemin fixe sous l'adresse du connecteur : des segments simples, jamais `.` ni `..`.
LOGIN_PATH = re.compile(r"(?:/(?!\.{1,2}(?:/|\Z))[A-Za-z0-9._-]+)+")
#: La forme d'un motif : `^NOM=[classe]` suivi de `+`, `{n}` ou `{n,m}`, puis `$`. Ni groupe, ni `.`, ni barre inverse.
COOKIE_PATTERN = re.compile(r"\^([A-Za-z0-9_-]{1,64}=\[[A-Za-z0-9,._~%+/=-]+\](?:\+|\{[0-9]{1,4}(?:,[0-9]{1,4})?\}))\$")
#: Ce qu'un cookie peut porter, quel que soit le motif : ASCII visible, sans espace, guillemet, point-virgule ni barre inverse.
COOKIE_SAFE = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+=[!#-:<-\[\]-~]+")
#: Le début d'une page HTML où se cherche `closed_page`, en octets.
PAGE_HEAD = 300
#: Le texte de `closed_page` : ASCII visible, sans espace, pour se chercher octet par octet quel que soit l'encodage.
CLOSED_PAGE = re.compile(r"[!-~]{3,80}")
_SECONDS = re.compile(r"([0-9]{1,9})s?")


def cookie_matcher(pattern: Any) -> Optional[Callable[[str], bool]]:
    """Le contrôle d'un cookie rendu, ou `None` si le motif n'est pas de la forme admise."""
    shape = COOKIE_PATTERN.fullmatch(pattern) if isinstance(pattern, str) else None
    if shape is None:
        return None
    try:
        whole = re.compile(shape.group(1))
    except (re.error, OverflowError):  # un intervalle à l'envers (`[z-a]`, `{3,2}`)
        return None
    return lambda value: (len(value) <= COOKIE_MAX and COOKIE_SAFE.fullmatch(value) is not None
                          and whole.fullmatch(value) is not None)


def session_life(given: Any, default: int) -> int:
    """La durée d'une session, en secondes : un entier positif, ou son texte suivi ou non de `s` ; toute autre valeur, celle
    par défaut ; toujours de `LIFE_MIN_S` à `LIFE_MAX_S`."""
    if isinstance(given, str):
        written = _SECONDS.fullmatch(given)
        given = int(written.group(1)) if written else None
    if isinstance(given, float) and given.is_integer():
        given = int(given)  # JSON n'a qu'une sorte de nombre : 1800.0 est 1800
    seconds = given if isinstance(given, int) and not isinstance(given, bool) and given > 0 else default
    return min(max(seconds, LIFE_MIN_S), LIFE_MAX_S)


def closed_page_admitted(text: Any) -> bool:
    """Vrai si `text` est un texte admis pour `closed_page`."""
    return isinstance(text, str) and CLOSED_PAGE.fullmatch(text) is not None


def says_closed_page(text: str, body: bytes) -> bool:
    """Vrai si `text` est, entier, dans les `PAGE_HEAD` premiers octets de `body`."""
    return text.encode("ascii") in body[:PAGE_HEAD]


def names_closed_page(auth: Optional[dict]) -> bool:
    """Vrai pour l'authentification d'une session dont `closed_page` dit la page fermée : une autre page HTML peut y être un
    document."""
    return bool(auth) and auth.get("kind") == KIND and closed_page_admitted(auth.get("closed_page"))


def _account_field(connector: dict, name: str) -> Optional[dict]:
    """Le champ du compte de ce nom, tenu par le compte, jamais par l'hôte."""
    return next((field for field in connector.get("credential", [])
                 if field["name"] == name and field.get("holder", "account") == "account"), None)


def session_login_refusal(data: dict) -> Optional[str]:
    """Le premier défaut d'un connecteur à session, ou `None` (aussi pour toute autre authentification)."""
    connector = data["connector"]
    auth = connector["auth"]
    if auth["kind"] != KIND:
        return None
    if LOGIN_PATH.fullmatch(auth["login_path"]) is None:
        return "login_path is a fixed path under the address of the connector (/api/login), without . nor .. segment"
    login, password = _account_field(connector, auth["login"]), _account_field(connector, auth["password"])
    if login is None or password is None or login is password:
        return "login and password name two different credential fields held by the account"
    if password["secret"] is not True:
        return f"password names {auth['password']!r}, which must be a secret field (secret: true)"
    if auth["in"] != "cookie":
        return "in is cookie"
    if cookie_matcher(auth["session"]["pattern"]) is None:
        return "session.pattern is written ^NAME=[class]+$ or ^NAME=[class]{n,m}$, without group, dot nor backslash"
    default = auth.get("expires_in", {}).get("default", LIFE_MAX_S)
    if isinstance(default, bool) or not isinstance(default, int) or not LIFE_MIN_S <= default <= LIFE_MAX_S:
        return f"expires_in.default goes from {LIFE_MIN_S} to {LIFE_MAX_S} seconds"
    if "closed_page" in auth and not closed_page_admitted(auth["closed_page"]):
        return "closed_page is a fixed text of 3 to 80 visible ASCII characters"
    return _beside(data)


def _host_from_setting(connector: dict) -> bool:
    """Vrai si l'hôte dépend d'un réglage du compte : cité avant le premier `/`, ou choisi parmi plusieurs hôtes."""
    addresses = [connector["base_url"]] if "base_url" in connector else []
    addresses += list((connector.get("base_urls") or {}).get("values", {}).values())
    hosts = {address.removeprefix("https://").split("/")[0] for address in addresses}
    return len(hosts) > 1 or any("{" in host for host in hosts)


def _beside(data: dict) -> Optional[str]:
    """Ce qu'un connecteur à session ne déclare pas à côté de son authentification."""
    connector, functions = data["connector"], data["functions"]
    if "account_identity" in connector:
        return "takes no account_identity"
    if _host_from_setting(connector):
        return "needs a fixed host in the address of the connector: a setting may only follow it"
    refusals = connector["errors"] + [refusal for function in functions for refusal in function.get("refusals", [])]
    if any("marks_account" in entry for entry in refusals):
        return "only a refused sign-in marks the account: no marks_account in errors nor in refusals"
    if "balance" in (connector.get("probe") or {}):
        return "only a refused sign-in marks the account: no probe.balance"
    for function in functions:
        if ((function.get("output") or {}).get("file") or {}).get("auth") == "account":
            return (f"function {function['name']} would send the session cookie to an address read in an answer "
                    "(output.file auth: account)")
        path = (function.get("call") or {}).get("path", "")
        if any(segment in (".", "..") or "%" in segment for segment in path.split("/")):
            return f"function {function['name']}: call.path stays under the address that gave the cookie (no ., .. nor %)"
    return None


def check_session_login(data: dict, where: str) -> None:
    """Règle 37 : un connecteur à session (`session_login`)."""
    refusal = session_login_refusal(data)
    if refusal is not None:
        raise DescriptionError(f"{where}: auth.kind {KIND}: {refusal}")
