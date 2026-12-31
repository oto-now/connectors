"""Règle 31 : le message construit (`call.message`, docs/conception/corps-de-requete.md, « Un message construit »).

L'hôte compose, à partir d'arguments, un message RFC 5322 (MIME, UTF-8), l'encode en base64url sans remplissage et le
pose au corps JSON au chemin `at`, à côté de la table `body` et de ses constantes : le `raw` d'un brouillon Gmail. Les
champs viennent d'une liste fermée (`MESSAGE_FIELDS`) ; chaque défaut de la description a son code, jugé dans l'ordre de
`MESSAGE_REFUSALS` :

- `message_body_form` : le corps est un argument entier, ou la fonction a des parties fichier (`files`), des fichiers dans
  le corps (`inline_files`) ou un corps en liste (`body_list`) : le message va dans un corps JSON en table, et ses pièces
  jointes sont les siennes ;
- `message_place` : `at` rencontre la table `body` ou la constante du corps autrement que par des objets (la place d'une
  entrée, une valeur sur son chemin, ou un objet à sa place) ;
- `message_method` : la méthode n'envoie pas de corps (`POST`, `PUT`, `PATCH` seulement) ;
- `message_paginated` : la fonction est paginée ;
- `message_argument_type` : un argument n'a pas le type de son champ : une liste de textes pour `to`, `cc` et `bcc`, une
  liste de textes bornée par `maxItems` pour `attachments`, un texte pour les autres ;
- `message_max_bytes` : `max_bytes` sans `attachments`, ou hors de 1 à 26 214 400.

La place d'un argument du message est ce message (règle 1) : il ne va nulle part ailleurs, et `encode` ne le nomme pas.
"""
from __future__ import annotations

from oto.connectors.rules.body import MESSAGE_FIELDS, body_argument, message_arguments
from oto.connectors.rules.checks import DescriptionError

from .forward import forward_fields

RULE = 31

MESSAGE_REFUSALS = ("message_body_form", "message_place", "message_method", "message_paginated", "message_argument_type",
                    "message_max_bytes")
# Les champs qui prennent une liste d'adresses.
ADDRESS_FIELDS = ("to", "cc", "bcc")
# Les méthodes qui envoient un corps.
METHODS = ("POST", "PUT", "PATCH")
# Ce qui, dans `call`, donne au corps une autre forme qu'une table JSON qui porterait le message.
OTHER_FORMS = ("files", "inline_files", "body_list")
# Le plafond du total des octets décodés des pièces jointes d'un appel (25 Mio), et son défaut (4 Mio).
MESSAGE_MAX_BYTES = 26_214_400
MESSAGE_DEFAULT_MAX_BYTES = 4_194_304


def message_spec(connector: str, call: dict) -> dict | None:
    """Le message construit d'une requête, défauts résolus (`max_bytes` de 4 Mio, avec des pièces jointes seulement),
    dans l'ordre des champs, puis le transfert (règle 42) : la forme que porte la sortie TypeScript, pour que l'hôte n'ait
    aucun défaut à connaître."""
    message = call.get("message")
    if message is None:
        return None
    spec = {"at": message["at"], **message_arguments(call)}
    if "attachments" in message:
        spec["max_bytes"] = message.get("max_bytes", MESSAGE_DEFAULT_MAX_BYTES)
    if "forward" in message:
        spec["forward"] = forward_fields(connector, message["forward"])
    return spec


def _taken(tree: object, keys: list[str]) -> bool:
    """Le chemin `keys` rencontre `tree` (la table du corps ou sa constante) autrement que par des objets : une valeur
    sur le chemin, ou quoi que ce soit à sa place."""
    for key in keys:
        if not isinstance(tree, dict):
            return True
        if key not in tree:
            return False
        tree = tree[key]
    return True


def _typed(field: str, schema: dict) -> bool:
    """Le type qu'attend un champ : une liste de textes pour une adresse, une liste bornée d'identifiants pour les pièces
    jointes, un texte sinon."""
    if field not in ADDRESS_FIELDS and field != "attachments":
        return schema.get("type") == "string"
    items = schema.get("items")
    listed = schema.get("type") == "array" and isinstance(items, dict) and items.get("type") == "string"
    return listed and (field != "attachments" or isinstance(schema.get("maxItems"), int))


def message_refusal(function: dict) -> tuple[str, str] | None:
    """Le premier défaut d'un message construit, `(code, raison)`, ou `None` : la règle 31, hors de toute description,
    que les cas communs rejouent."""
    call = function.get("call") or {}
    message = call.get("message")
    if message is None:
        return None
    if body_argument(call) is not None or any(key in call for key in OTHER_FORMS):
        return ("message_body_form",
                "a built message goes in a JSON body map, never beside a whole-body argument, file parts (files), files "
                "encoded in the body (inline_files) or a list body (body_list): its attachments are its own")
    keys = message["at"].split(".")
    constant = (call.get("constants") or {}).get("body") or {}
    if _taken(call.get("body") or {}, keys) or _taken(constant, keys):
        return ("message_place",
                f"at {message['at']!r} meets the body map or a body constant: they meet only through objects")
    if call["method"] not in METHODS:
        return ("message_method", f"needs a method that sends a body ({', '.join(METHODS)}), not {call['method']}")
    if "pagination" in function:
        return ("message_paginated", "a function that sends a message is not paginated: a message is sent once")
    properties = function["input"]["properties"]
    for field, argument in message_arguments(call).items():
        if not _typed(field, properties.get(argument) or {}):
            return ("message_argument_type",
                    f"{field} {argument!r} must be a list of texts (to, cc, bcc), a list of file ids bounded by maxItems "
                    "(attachments) or a text (subject, in_reply_to, references, text, html)")
    if "max_bytes" in message and ("attachments" not in message or not 1 <= message["max_bytes"] <= MESSAGE_MAX_BYTES):
        return ("message_max_bytes", f"max_bytes bounds the attachments, from 1 to {MESSAGE_MAX_BYTES} (25 MiB)")
    return None


def check_message(function: dict, where: str) -> None:
    """Règle 31 : un message construit, posé au corps JSON en table, à une place libre, dans une requête qui envoie un
    corps, sans pagination ; chaque champ nomme un argument de son type ; ses pièces jointes bornées."""
    refusal = message_refusal(function)
    if refusal is not None:
        code, reason = refusal
        raise DescriptionError(f"{where}: function {function['name']}: call.message: {code}: {reason}")


__all__ = ["ADDRESS_FIELDS", "MESSAGE_DEFAULT_MAX_BYTES", "MESSAGE_FIELDS", "MESSAGE_MAX_BYTES", "MESSAGE_REFUSALS",
           "RULE", "check_message", "message_refusal", "message_spec"]
