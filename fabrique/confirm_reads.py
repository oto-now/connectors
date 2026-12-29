"""Règle 34 : lire avant de demander l'accord (`confirm.reads`, docs/conception/format-de-description.md, « Lire avant
de demander l'accord »).

Une fonction sensible nomme une à trois lectures de son connecteur, que l'hôte fait avant de demander l'accord et dont il
montre les champs déclarés. Le schéma tient la forme (clés, genres, textes, une à trois lectures) ; cette règle, ce qui se
lit entre les fonctions, chaque défaut avec son code, dans l'ordre de `CONFIRM_READS_REFUSALS` pour une même lecture :

- `confirm_reads_class` : la fonction n'est pas `sensitive` ;
- `confirm_read_function` : la lecture nommée n'est pas une fonction `read` du même connecteur, appelée par `GET`, sans
  coût facturé (`per: request` seul ne fait que compter l'appel), fichier rendu, `background` ni `async` ;
- `confirm_read_argument` : un argument donné à la lecture n'est pas de son entrée servie ;
- `confirm_read_source` : `argument` ne nomme pas un argument requis de la fonction, ou `field` pas un champ `value`, sans
  `optional`, d'une lecture précédente ;
- `confirm_read_argument_missing` : un argument requis de la lecture n'est pas donné ;
- `confirm_read_condition` : une condition (`require`) ne porte pas exactement un de `equals` et `same_number_as`, ou
  `same_number_as` ne nomme pas un argument texte requis de la fonction, dont le `pattern` impose la forme internationale
  (ce dernier point est propre à la fabrique : oto-core compare ce qu'il reçoit) ;
- `confirm_read_empty` : la lecture ne montre ni n'exige rien ;
- `confirm_read_not_found` : `not_found: empty` sur une lecture qui n'en suit pas une qui a trouvé le même objet, par le
  même argument de la fonction ou par un champ qu'elle en reprend ;
- `confirm_read_field_twice` : un champ porte le nom d'un champ d'une lecture précédente.

Ce sont les refus du moteur d'oto-core à la déclaration (`confirmReadsProblem`), le `pattern` d'un numéro en plus : les cas
communs (`connectors/_cases/confirm_reads.yaml`) les jouent des deux côtés, sauf ceux marqués `fabrique_only`. `confirm_fields` les écrit pour la sortie TypeScript ;
la sortie Python servie n'en porte aucune (`fabrique/served.py`).
"""
from __future__ import annotations

import re

from oto.connectors.rules.checks import DescriptionError
from oto.connectors.serve import PAGINATION_ARGUMENTS

from .sends import text_argument

RULE = 34

CONFIRM_READS_REFUSALS = (
    "confirm_reads_class",
    "confirm_read_function",
    "confirm_read_argument",
    "confirm_read_source",
    "confirm_read_argument_missing",
    "confirm_read_condition",
    "confirm_read_empty",
    "confirm_read_not_found",
    "confirm_read_field_twice",
)


#: Le seul coût qu'une lecture puisse déclarer : il compte l'appel. Une unité, des pages ou des éléments se facturent.
COUNTS_THE_CALL = {"per": "request"}


def _readable(function: dict) -> bool:
    """Une lecture que l'hôte peut faire seul, sans rien facturer ni effet."""
    return (function["class"] == "read" and (function.get("call") or {}).get("method") == "GET"
            and not any(key in function for key in ("background", "async"))
            and function.get("cost", COUNTS_THE_CALL) == COUNTS_THE_CALL
            and "file" not in function.get("output", {}))


def _source_problem(function: dict, source: dict, earlier: dict[str, dict]) -> str | None:
    if "argument" in source and source["argument"] not in function["input"].get("required", []):
        return f"names {source['argument']!r}, which the function does not require"
    if "field" in source:
        field = earlier.get(source["field"])
        if field is None or field["kind"] != "value" or "optional" in field:
            return f"names {source['field']!r}, no required value field of an earlier read"
    return None


#: Ce qu'un auteur écrit : `+`, l'indicatif, quinze chiffres au plus (E.164).
INTERNATIONAL = r"^\+[1-9][0-9]{7,14}$"
#: Des numéros sans indicatif, ou sans `+`, que ce `pattern` n'admet pas.
_NOT_INTERNATIONAL = ("0612345678", "33612345678", "0033612345678")


def _international(function: dict, name: str) -> bool:
    """Le schéma de l'argument impose la forme internationale : un `+` facultatif ou une alternative ne l'impose pas."""
    pattern = function["input"]["properties"][name].get("pattern", "")
    return pattern.startswith(r"^\+") and not any(re.search(pattern, number) for number in _NOT_INTERNATIONAL)


def _condition_problem(function: dict, condition: dict) -> str | None:
    if ("equals" in condition) == ("same_number_as" in condition):
        return "write { path, equals, message } or { path, same_number_as, message }, one of the two"
    name = condition.get("same_number_as")
    if name is not None and not text_argument(function, name):
        return f"same_number_as {name!r} must be a required argument of {function['name']!r}, type: string"
    if name is not None and not _international(function, name):
        return (f"same_number_as {name!r}: the argument takes a number in international form only, a national one being never "
                f"compared with it: write pattern: {INTERNATIONAL!r}, or a stricter one that starts with ^\\+")
    return None


def _arguments_of(read: dict) -> set[str]:
    return {source["argument"] for source in read["arguments"].values() if "argument" in source}


def _follows_a_found_object(read: dict, found: set[str]) -> bool:
    return any("field" in source for source in read["arguments"].values()) or bool(_arguments_of(read) & found)


def _read_refusal(function: dict, read: dict, functions: list[dict], earlier: dict[str, dict],
                  found: set[str]) -> tuple[str, str] | None:
    target = next((f for f in functions if f["name"] == read["function"]), None)
    if target is None or not _readable(target):
        return ("confirm_read_function", f"{read['function']!r} is not a read of this connector sent by GET, without "
                                         "billed cost, file, background or async")
    served = {*target["input"]["properties"], *(PAGINATION_ARGUMENTS if "pagination" in target else ())}
    for name, source in read["arguments"].items():
        if name not in served:
            return ("confirm_read_argument", f"{name!r} is not an argument of {target['name']!r}")
        problem = _source_problem(function, source, earlier)
        if problem is not None:
            return ("confirm_read_source", f"argument {name!r} {problem}")
    missing = next((name for name in target["input"].get("required", []) if name not in read["arguments"]), None)
    if missing is not None:
        return ("confirm_read_argument_missing", f"argument {missing!r} of {target['name']!r} is required")
    condition = next(filter(None, (_condition_problem(function, one) for one in read.get("require", []))), None)
    if condition is not None:
        return ("confirm_read_condition", f"require: {condition}")
    if not read["show"] and not read.get("require"):
        return ("confirm_read_empty", "shows and checks nothing")
    if "not_found" in read and not _follows_a_found_object(read, found):
        return ("confirm_read_not_found", "not_found follows a read that found the same object, by the same argument "
                                          "or by a field it gave")
    twice = next((name for name in read["show"] if name in earlier), None)
    if twice is not None:
        return ("confirm_read_field_twice", f"show.{twice} is the name of an earlier field")
    return None


def confirm_reads_refusal(function: dict, functions: list[dict]) -> tuple[str, str] | None:
    """Le premier défaut des lectures d'une fonction, `(code, raison)`, ou `None` (aussi pour une fonction qui n'en
    déclare pas), parmi les fonctions de son connecteur."""
    confirm = function.get("confirm") or {}
    if "reads" not in confirm:
        return None
    if function["class"] != "sensitive":
        return ("confirm_reads_class", f"is said of a sensitive function only, not of class {function['class']}")
    earlier: dict[str, dict] = {}
    found: set[str] = set()  # les arguments de la fonction qu'une lecture précédente a trouvés chez le service
    for index, read in enumerate(confirm["reads"]):
        refusal = _read_refusal(function, read, functions, earlier, found)
        if refusal is not None:
            code, reason = refusal
            return (code, f"reads[{index}]: {reason}")
        earlier.update(read["show"])
        if "not_found" not in read:
            found |= _arguments_of(read)
    return None


def check_confirm_reads(data: dict, function: dict, where: str) -> None:
    refusal = confirm_reads_refusal(function, data["functions"])
    if refusal is not None:
        code, reason = refusal
        raise DescriptionError(f"{where}: function {function['name']}: confirm.reads (rule {RULE}): {code}: {reason}")


def confirm_fields(connector: str, confirm: dict) -> dict:
    """La confirmation dans la sortie TypeScript : les mêmes clés, `not_found` en `notFound`, `same_number_as` en
    `sameNumberAs`, le nom de chaque lecture qualifié par son connecteur."""
    if "reads" not in confirm:
        return confirm
    return {**confirm, "reads": [_read_fields(connector, read) for read in confirm["reads"]]}


def _read_fields(connector: str, read: dict) -> dict:
    fields = {"notFound" if key == "not_found" else key: value for key, value in read.items()}
    if isinstance(fields.get("require"), list):
        fields["require"] = [{"sameNumberAs" if key == "same_number_as" else key: value for key, value in one.items()}
                             for one in fields["require"]]
    return {**fields, "function": f"{connector}.{read['function']}"}
