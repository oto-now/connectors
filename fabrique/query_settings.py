"""Règle 34 : un réglage du compte en query (`call.query_settings`, docs/conception/compte.md, « Champs, réglages et
adresses »).

`call.query_settings` associe un paramètre de query, sous son nom côté API, à un réglage du compte : l'identifiant de
compte qu'une API exige à chaque appel, à côté du jeton. L'hôte envoie la valeur du compte à chaque requête, chaque page
comprise ; l'agent ne la donne pas. Chaque défaut de la description a son code, jugé dans l'ordre de
`QUERY_SETTING_REFUSALS` :

- `query_setting_undeclared` : le nom cité n'est pas un réglage du connecteur (un champ de `credential`, secret ou non,
  une valeur de `from_token` ou l'identité du compte n'en sont pas) ;
- `query_setting_url` : le réglage cité est une adresse (`type: url`) ;
- `query_setting_twice` : le paramètre est aussi un argument de query, une constante de query ou le paramètre de
  l'authentification (`auth.in: query`), ou un autre de ces paramètres, à la casse et à un `[]` final près : une API qui
  ne les distingue pas prendrait la valeur de l'agent.

Jugée pour chaque accès d'un connecteur qui en déclare plusieurs. Que tout réglage déclaré soit cité reste la règle 6,
pour laquelle `call.query_settings` est une citation.
"""
from __future__ import annotations

from oto.connectors.rules.body import argument_table
from oto.connectors.rules.checks import DescriptionError, _auth_query

QUERY_SETTING_REFUSALS = ("query_setting_undeclared", "query_setting_url", "query_setting_twice")


def query_settings(function: dict) -> dict[str, str]:
    """Paramètre de query → réglage du compte ; vide sans `call.query_settings`, ou sans `call`."""
    return (function.get("call") or {}).get("query_settings") or {}


def query_settings_refusal(connector: dict, function: dict) -> tuple[str, str, str] | None:
    """Le premier défaut, `(code, paramètre, raison)`, ou `None`."""
    placed = query_settings(function)
    types = {setting["name"]: setting["type"] for setting in connector.get("settings", [])}
    for parameter, setting in placed.items():
        if setting not in types:
            return ("query_setting_undeclared", parameter,
                    f"cites {setting!r}, which is not a declared setting ({', '.join(sorted(types)) or 'none declared'})")
    for parameter, setting in placed.items():
        if types[setting] == "url":
            return ("query_setting_url", parameter,
                    f"cites the url setting {setting!r}: a query cites a choice or text setting")
    others = [
        ("an argument", argument_table(function.get("call") or {}, "query")),
        ("a constant", ((function.get("call") or {}).get("constants") or {}).get("query") or {}),
        ("the parameter of the authentication", (_auth_query(connector["auth"]),)),
    ]
    for i, parameter in enumerate(placed):
        for what, names in [*others, ("another setting", list(placed)[:i])]:
            if any(_same_query_name(parameter, name) for name in names):
                return ("query_setting_twice", parameter, f"is also {what}")
    return None


def _same_query_name(one: str | None, other: str | None) -> bool:
    """Two query parameters an API may read as one: neither the case nor a final `[]` tells them apart."""
    if one is None or other is None:
        return False
    return one.removesuffix("[]").lower() == other.removesuffix("[]").lower()


def check_query_settings(connector: dict, function: dict, where: str) -> None:
    refusal = query_settings_refusal(connector, function)
    if refusal is not None:
        code, parameter, reason = refusal
        raise DescriptionError(
            f"{where}: function {function['name']}: call.query_settings {parameter!r}: {code}: {reason}")
