"""L'extrait du schéma public de Nextmotion sur lequel les tests du connecteur sont tenus.

Pour chaque fonction de la description, son opération (identifiant, corps de requête,
réponses 200, 201 et 204), et chaque schéma qu'elles atteignent ; sans la documentation
(descriptions, titres, exemples), qui ne dit rien de la forme. `tests/fixtures/
nextmotion_openapi_subset.json` est cet extrait, écrit par `--ecrire`.

La CI hebdomadaire (`.github/workflows/nextmotion-schema.yml`) le reconstruit depuis le
schéma servi à https://api.nextmotion.net/open_api/docs/schema (public, sans clé) et
échoue sur tout écart : un champ que l'éditeur ajoute au patient, un texte libre nouveau,
une opération changée se voient alors, au lieu de passer sans bruit jusqu'à l'agent.

    python tests/nextmotion_extrait.py <schema.json>            # compare, code 1 sur écart
    python tests/nextmotion_extrait.py <schema.json> --ecrire   # réécrit l'extrait
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

EXTRAIT = Path(__file__).parent / "fixtures" / "nextmotion_openapi_subset.json"
#: La documentation, retirée à tout niveau d'un schéma (jamais un nom de propriété).
DOCUMENTATION = frozenset({"description", "title", "example", "examples", "externalDocs",
                           "deprecated"})
#: Ce que l'extrait garde d'une opération, et de ses réponses.
OPERATION = ("operationId", "requestBody", "responses")
REPONSES = ("200", "201", "204")


def _sans_documentation(valeur, noms=False):
    """`noms` : les clés de ce niveau sont des noms de propriétés, gardés tels quels."""
    if isinstance(valeur, dict):
        return {cle: _sans_documentation(sous, cle == "properties")
                for cle, sous in valeur.items() if noms or cle not in DOCUMENTATION}
    if isinstance(valeur, list):
        return [_sans_documentation(sous) for sous in valeur]
    return valeur


def forme(chemin: str) -> str:
    """Un chemin sans le nom de ses paramètres : `/a/{id}` et `/a/{x_id}` se valent."""
    return re.sub(r"\{[^}]+\}", "{}", chemin)


def _refs(valeur):
    if isinstance(valeur, dict):
        if isinstance(valeur.get("$ref"), str):
            yield valeur["$ref"].rsplit("/", 1)[1]
        for sous in valeur.values():
            yield from _refs(sous)
    elif isinstance(valeur, list):
        for sous in valeur:
            yield from _refs(sous)


def extrait(schema: dict, fonctions: list) -> dict:
    """L'extrait de `schema` (le schéma public entier) pour `fonctions` (la description)."""
    par_forme = {(m, forme(p)): (p, m) for p, ops in schema["paths"].items() for m in ops}
    chemins: dict = {}
    absentes = []
    for fn in fonctions:
        cle = (fn["call"]["method"].lower(), forme("/open_api" + fn["call"]["path"]))
        if cle not in par_forme:
            absentes.append(fn["name"])
            continue
        p, m = par_forme[cle]
        op = schema["paths"][p][m]
        garde = {k: _sans_documentation(op[k]) for k in OPERATION if k in op}
        garde["responses"] = {c: r for c, r in garde.get("responses", {}).items()
                              if c in REPONSES}
        chemins.setdefault(p, {})[m] = garde
    if absentes:
        raise LookupError(f"absentes du schéma public : {sorted(absentes)}")
    tous = schema["components"]["schemas"]
    vus: set = set()
    a_voir = list(_refs(chemins))
    while a_voir:
        nom = a_voir.pop()
        if nom in vus:
            continue
        vus.add(nom)
        a_voir.extend(_refs(tous[nom]))
    return {"components": {"schemas": {n: _sans_documentation(tous[n]) for n in sorted(vus)}},
            "info": _sans_documentation(schema["info"]),
            "openapi": schema["openapi"],
            "paths": chemins}


def texte(valeur: dict) -> str:
    return json.dumps(valeur, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n"


def ecarts(avant: dict, apres: dict) -> list:
    """Les opérations et schémas qui diffèrent, par leur nom."""
    out = []
    for p in sorted(set(avant["paths"]) | set(apres["paths"])):
        a, b = avant["paths"].get(p, {}), apres["paths"].get(p, {})
        out += [f"opération {m.upper()} {p}" for m in sorted(set(a) | set(b))
                if a.get(m) != b.get(m)]
    a, b = avant["components"]["schemas"], apres["components"]["schemas"]
    out += [f"schéma {n}" for n in sorted(set(a) | set(b)) if a.get(n) != b.get(n)]
    return out


def main(argv: list) -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from oto.connectors import descriptions

    schema = json.loads(Path(argv[0]).read_text())
    neuf = extrait(schema, descriptions.load("nextmotion")["functions"])
    if "--ecrire" in argv[1:]:
        EXTRAIT.write_text(texte(neuf))
        return 0
    liste = ecarts(json.loads(EXTRAIT.read_text()), neuf)
    if liste:
        print("Le schéma public de Nextmotion a changé : à relire, puis "
              "`python tests/nextmotion_extrait.py <schema.json> --ecrire` et les tests.")
        print("\n".join(f"- {e}" for e in liste))
        return 1
    print("L'extrait suit le schéma public.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
