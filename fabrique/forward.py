"""Règle 42 : transférer un message (`call.message.forward`, docs/conception/corps-de-requete.md, « Transférer un message »).

Un message construit (règle 31) peut reprendre un message du compte, avec son contenu et ses pièces. La fonction nomme deux
lectures de son connecteur, que l'hôte fait lui-même avant de composer : `message`, qui rend l'original en arbre de parties,
et `files`, qui rend les octets d'une pièce. Le schéma tient la forme ; cette règle, le reste, chaque défaut avec son code,
dans l'ordre de `FORWARD_REFUSALS` :

- `message_forward_sends` : la fonction n'est pas une écriture simple (`write`), ou compte comme un envoi (`send`, `sends`) :
  un transfert n'écrit qu'un brouillon, dont l'envoi garde sa confirmation ;
- `message_forward_to` : `to` n'est pas un argument requis : un destinataire ne vient jamais du message transféré ;
- `message_forward_reply` : `in_reply_to` ou `references` : un transfert n'est pas une réponse ;
- `message_forward_bound` : pas de pièces jointes (`attachments`), donc pas de `max_bytes`, qui borne ensemble les textes et
  toutes les pièces ;
- `message_forward_files` : `max` hors de 1 à 20 ;
- `message_forward_read` : une lecture qui n'est pas une fonction `read` du connecteur, appelée par `GET`, sans coût facturé,
  pagination, `background` ni `async` ; `message` qui rend un fichier, ou `files` qui n'en rend pas un encodé dans sa réponse ;
- `message_forward_argument` : un argument qui n'est pas de la lecture, un argument requis d'elle qui manque, ou une source
  qui n'est pas permise : un argument requis de la fonction, une constante, ou pour `files` seulement un champ de la partie.

Ce sont les refus du moteur d'oto-core à la déclaration (`forwardProblem`) ; les cas communs (`connectors/_cases/forward.yaml`)
les jouent des deux côtés.

**Servie en TypeScript seulement** (`typescript_only`) : aucun client Python ne sait transférer. Une fonction qui déclare un
transfert, quel que soit son connecteur, est absente des descriptions servies en Python (`fabrique/served.py`) et de
`oto/connectors/declared.py`, et la carte du parc la nomme à part (`fabrique/carte.py`).
"""
from __future__ import annotations

from oto.connectors.rules.checks import DescriptionError

from .confirm_reads import COUNTS_THE_CALL

RULE = 42
FORWARD_REFUSALS = ("message_forward_sends", "message_forward_to", "message_forward_reply", "message_forward_bound",
                    "message_forward_files", "message_forward_read", "message_forward_argument")
#: Pièces reprises d'un message, au plus.
FORWARD_FILES_MAX = 20
_READS = ("message", "files")


def forward_of(function: dict) -> dict | None:
    """Le transfert que déclare une fonction, ou `None`."""
    return ((function.get("call") or {}).get("message") or {}).get("forward")


def typescript_only(function: dict) -> bool:
    """La fonction n'est servie qu'en TypeScript : son message en transfère un autre."""
    return forward_of(function) is not None


def _readable(function: dict) -> bool:
    return (function["class"] == "read" and (function.get("call") or {}).get("method") == "GET"
            and not any(key in function for key in ("background", "async", "pagination"))
            and function.get("cost", COUNTS_THE_CALL) == COUNTS_THE_CALL)


def _gives(target: dict, kind: str) -> bool:
    """`message` rend sa réponse, pas un fichier ; `files`, un fichier encodé à un chemin de sa réponse."""
    file = (target.get("output") or {}).get("file")
    if kind == "message":
        return file is None
    return file is not None and file["from"] in ("base64", "base64url") and "within" not in file and "path" in file


def _source_problem(function: dict, source: dict, kind: str) -> str | None:
    if "argument" in source and source["argument"] not in function["input"].get("required", []):
        return f"names {source['argument']!r}, which the function does not require"
    if "part" in source and kind != "files":
        return "comes from a part, which only the read of the files has"
    return None


def _read_refusal(function: dict, kind: str, read: dict, functions: list[dict]) -> tuple[str, str] | None:
    target = next((f for f in functions if f["name"] == read["function"]), None)
    if target is None or not _readable(target) or not _gives(target, kind):
        given = "its answer, not a file" if kind == "message" else "a file encoded in its answer (output.file, base64 or base64url)"
        return ("message_forward_read", f"{kind}: {read['function']!r} is not a read of this connector sent by GET, without "
                                        f"billed cost, pages, background or async, that gives {given}")
    for name, source in read["arguments"].items():
        problem = (_source_problem(function, source, kind) if name in target["input"]["properties"]
                   else f"is not an argument of {target['name']!r}")
        if problem is not None:
            return ("message_forward_argument", f"{kind}: argument {name!r} {problem}")
    missing = next((name for name in target["input"].get("required", []) if name not in read["arguments"]), None)
    if missing is not None:
        return ("message_forward_argument", f"{kind}: argument {missing!r} of {target['name']!r} is required")
    return None


def forward_refusal(function: dict, functions: list[dict]) -> tuple[str, str] | None:
    """Le premier défaut du transfert d'une fonction, `(code, raison)`, ou `None` (aussi sans transfert), parmi les fonctions
    de son connecteur."""
    forward = forward_of(function)
    if forward is None:
        return None
    message = function["call"]["message"]
    if function["class"] != "write" or "send" in function or "sends" in function:
        return ("message_forward_sends", "a forward writes a draft: refused on a function that is sensitive or sends")
    if message.get("to") not in function["input"].get("required", []):
        return ("message_forward_to", "to is a required argument: a recipient never comes from the message forwarded")
    if "in_reply_to" in message or "references" in message:
        return ("message_forward_reply", "a message forwarded is not a reply: in_reply_to and references are refused")
    if "attachments" not in message:
        return ("message_forward_bound", "needs attachments: max_bytes bounds the texts and every file together")
    if not 1 <= forward["files"]["max"] <= FORWARD_FILES_MAX:
        return ("message_forward_files", f"files.max is from 1 to {FORWARD_FILES_MAX}")
    return next(filter(None, (_read_refusal(function, kind, forward[kind], functions) for kind in _READS)), None)


def check_forward(data: dict, function: dict, where: str) -> None:
    refusal = forward_refusal(function, data["functions"])
    if refusal is not None:
        code, reason = refusal
        raise DescriptionError(f"{where}: function {function['name']}: call.message.forward (rule {RULE}): {code}: {reason}")


def forward_fields(connector: str, forward: dict) -> dict:
    """Le transfert dans la sortie TypeScript : les mêmes clés, le nom de chaque lecture qualifié par son connecteur."""
    return {kind: {**forward[kind], "function": f"{connector}.{forward[kind]['function']}"} for kind in _READS}
