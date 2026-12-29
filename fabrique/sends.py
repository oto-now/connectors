"""Règle 36 : dire ce qui part (`send`, `sends` d'une fonction, `send_limits` du connecteur ;
docs/conception/format-de-description.md, « Dire ce qui part »).

Une fonction sensible porte `send` (elle envoie, sous les plafonds du compte hébergé), `sends: true` (elle envoie à
quelqu'un, sans plafond) ou `sends: false` (elle n'envoie rien à personne). Le schéma tient la forme (clés, bornes, noms) ;
cette règle, le reste, chaque défaut avec son code, dans l'ordre de `SEND_REFUSALS` pour une même fonction :

- `sends_missing` : une fonction sensible d'un connecteur `accounts_never_shared`, ou hébergé avec `send_limits`, ne
  porte ni `send` ni `sends` ;
- `sends_with_send` : `sends` à côté de `send` ;
- `sends_class` : `sends` sur une fonction qui n'est pas `sensitive` ;
- `sends_effect` : `sends: false` à côté d'`effect: send`, qui dit que quelque chose part vers un tiers ;
- `sends_without_limits` : `sends: true` sur un connecteur hébergé avec `send_limits`, ou jamais partagé, où un envoi se
  plafonne ;
- `send_class` : `send` sur une fonction qui n'est pas `sensitive` ;
- `send_call` : `send` avec `pagination` ou `background` ;
- `send_target_missing` : pas de `target`, alors que la sorte a un plafond par destinataire ;
- `send_target` : `target` ne nomme pas un argument texte requis ;

puis, sur le connecteur :

- `send_account` : une fonction porte `send`, sans `account_identity` ;
- `send_limits_alone` : `send_limits`, et aucune fonction ne porte `send` ;
- `send_limits_kind` : un plafond pour une sorte qu'aucune fonction n'envoie ;
- `send_limits_missing` : une sorte envoyée n'a pas de plafond.

Ce sont les refus d'oto-core à la déclaration (`send-declaration.ts`) : les cas communs (`connectors/_cases/sends.yaml`)
les jouent des deux côtés. `sends_effect` est propre à la fabrique : la sortie TypeScript ne porte pas `effect`. `send_fields` et `limits_fields` écrivent ces clés pour la sortie TypeScript ; la sortie Python
servie n'en porte aucune (`fabrique/served.py`).
"""
from __future__ import annotations

from oto.connectors.rules.checks import DescriptionError

RULE = 36

SEND_REFUSALS = (
    "sends_missing",
    "sends_with_send",
    "sends_class",
    "sends_effect",
    "sends_without_limits",
    "send_class",
    "send_call",
    "send_target_missing",
    "send_target",
    "send_account",
    "send_limits_alone",
    "send_limits_kind",
    "send_limits_missing",
)

MS_PER_SECOND = 1000
MS_PER_HOUR = 3_600_000


def text_argument(function: dict, name: object) -> bool:
    """`name` est un argument requis de la fonction, de type texte seul."""
    entry = function["input"]
    schema = entry["properties"].get(name)
    return isinstance(schema, dict) and schema.get("type") == "string" and name in entry.get("required", [])


def _limited(connector: dict) -> bool:
    """Un compte hébergé chez le service, avec des plafonds ou jamais partagé : ses envois se plafonnent."""
    return "account_identity" in connector and ("accounts_never_shared" in connector or "send_limits" in connector)


def _sends_refusal(connector: dict, function: dict) -> tuple[str, str] | None:
    sensitive = function["class"] == "sensitive"
    asked = "send: { kind, target } with its limits in send_limits" if _limited(connector) else "sends: true"
    if "sends" not in function:
        marked = "accounts_never_shared" if "accounts_never_shared" in connector else "send_limits" if _limited(connector) else None
        if marked is None or not sensitive or "send" in function:
            return None
        return ("sends_missing", f"with {marked}, each sensitive function says whether it sends: write "
                                 f"{asked} if it sends something to someone, or sends: false if it sends nothing to anyone")
    if "send" in function:
        return ("sends_with_send", "send already says that the function sends: drop sends")
    if not sensitive:
        return ("sends_class", f"sends is said of a sensitive function only, not of class {function['class']}: drop sends, "
                               "or make the function sensitive if it sends")
    if not function["sends"] and function.get("effect") == "send":
        return ("sends_effect", "effect: send says that something leaves towards someone, and sends: false that nothing does: "
                                f"write {asked} if the function sends, or drop effect: send if it sends nothing to anyone")
    if function["sends"] and _limited(connector):
        return ("sends_without_limits", "sends: true has no limits: a hosted account "
                                        f"{'that is never shared' if 'accounts_never_shared' in connector else 'with send_limits'} needs {asked}")
    return None


def function_send_refusal(connector: dict, function: dict) -> tuple[str, str] | None:
    """Le premier défaut de ce que la fonction dit de son envoi, `(code, raison)`, ou `None`."""
    refusal = _sends_refusal(connector, function)
    if refusal is not None or "send" not in function:
        return refusal
    if function["class"] != "sensitive":
        return ("send_class", f"send is said of a sensitive function only, not of class {function['class']}: a send is confirmed")
    beside = next((key for key in ("pagination", "background") if key in function), None)
    if beside is not None:
        return ("send_call", f"send does not go with {beside}: one call is one send")
    send = function["send"]
    if "target" not in send:
        limit = connector.get("send_limits", {}).get("kinds", {}).get(send["kind"], {})
        if "per_target_per_day" not in limit:
            return None
        return ("send_target_missing", f"the kind {send['kind']} has a limit per recipient (per_target_per_day): write "
                                       "send.target, the argument that names the recipient, or drop that limit")
    if not text_argument(function, send["target"]):
        return ("send_target", f"send.target {send['target']!r} must be a required argument of the function, type: string")
    return None


def connector_send_refusal(connector: dict, functions: list[dict]) -> tuple[str, str] | None:
    """Le premier défaut des plafonds du connecteur, `(code, raison)`, ou `None`."""
    sent = {function["send"]["kind"]: None for function in functions if "send" in function}  # dans l'ordre des fonctions
    if not sent:
        return None if "send_limits" not in connector else (
            "send_limits_alone", "no function carries send: write send: { kind } on the functions that send, or drop send_limits")
    if "account_identity" not in connector:
        return ("send_account", "send needs account_identity, sends being counted per hosted account: elsewhere, write "
                                "sends: true instead of send")
    kinds = connector.get("send_limits", {}).get("kinds", {})
    alone = next((kind for kind in kinds if kind not in sent), None)
    if alone is not None:
        return ("send_limits_kind", f"no function sends the kind {alone}: drop it, or write it in the send of a function")
    missing = next((kind for kind in sent if kind not in kinds), None)
    if missing is not None:
        return ("send_limits_missing", f"the kind {missing} has no limit: write send_limits.kinds.{missing}: {{ per_day: … }}")
    return None


def check_sends(data: dict, where: str) -> None:
    connector, functions = data["connector"], data["functions"]
    for function in functions:
        refusal = function_send_refusal(connector, function)
        if refusal is not None:
            code, reason = refusal
            raise DescriptionError(f"{where}: function {function['name']}: sends (rule {RULE}): {code}: {reason}")
    refusal = connector_send_refusal(connector, functions)
    if refusal is not None:
        code, reason = refusal
        raise DescriptionError(f"{where}: send_limits (rule {RULE}): {code}: {reason}")


def send_fields(send: dict) -> dict:
    """`send` dans la sortie TypeScript : `message_id` en `messageId`."""
    return {"messageId" if key == "message_id" else key: value for key, value in send.items()}


def limits_fields(limits: dict) -> dict:
    """`send_limits` dans la sortie TypeScript : les durées en millisecondes."""
    interval = {"intervalMs": limits["interval_s"] * MS_PER_SECOND} if "interval_s" in limits else {}
    return {**interval, "kinds": {kind: _limit_fields(limit) for kind, limit in limits["kinds"].items()}}


def _limit_fields(limit: dict) -> dict:
    out = {"perDay": limit["per_day"]}
    if "per_target_per_day" in limit:
        out["perTargetPerDay"] = limit["per_target_per_day"]
    if "after_link_h" in limit:
        out["afterLinkMs"] = limit["after_link_h"] * MS_PER_HOUR
    return out
