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
- `confirm_read_empty` : la lecture ne montre ni n'exige rien ;
- `confirm_read_field_twice` : un champ porte le nom d'un champ d'une lecture précédente.

Ce sont les refus du moteur d'oto-core à la déclaration (`confirmReadsProblem`), ni plus ni moins : les cas communs
(`connectors/_cases/confirm_reads.yaml`) les jouent des deux côtés. `confirm_fields` les écrit pour la sortie TypeScript ;
la sortie Python servie n'en porte aucune (`fabrique/served.py`).
"""
from __future__ import annotations

from oto.connectors.rules.checks import DescriptionError
from oto.connectors.serve import PAGINATION_ARGUMENTS

RULE = 34

CONFIRM_READS_REFUSALS = (
    "confirm_reads_class",
    "confirm_read_function",
    "confirm_read_argument",
    "confirm_read_source",
    "confirm_read_argument_missing",
    "confirm_read_empty",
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


def _read_refusal(function: dict, read: dict, functions: list[dict], earlier: dict[str, dict]) -> tuple[str, str] | None:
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
    if not read["show"] and not read.get("require"):
        return ("confirm_read_empty", "shows and checks nothing")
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
    for index, read in enumerate(confirm["reads"]):
        refusal = _read_refusal(function, read, functions, earlier)
        if refusal is not None:
            code, reason = refusal
            return (code, f"reads[{index}]: {reason}")
        earlier.update(read["show"])
    return None


def check_confirm_reads(data: dict, function: dict, where: str) -> None:
    refusal = confirm_reads_refusal(function, data["functions"])
    if refusal is not None:
        code, reason = refusal
        raise DescriptionError(f"{where}: function {function['name']}: confirm.reads (rule {RULE}): {code}: {reason}")


def confirm_fields(connector: str, confirm: dict) -> dict:
    """La confirmation dans la sortie TypeScript : les mêmes clés, le nom de chaque lecture qualifié par son connecteur."""
    if "reads" not in confirm:
        return confirm
    return {**confirm, "reads": [{**read, "function": f"{connector}.{read['function']}"} for read in confirm["reads"]]}
