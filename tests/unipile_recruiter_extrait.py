"""L'extrait de la référence Unipile v2 sur lequel les tests LinkedIn Recruiter du connecteur sont tenus.

La liste des opérations EST la définition de « tous les endpoints Recruiter » : chaque opération dont le chemin contient
`/recruiter/`, plus celles qui servent Recruiter sans le porter dans leur chemin (contrats, crédits InMail, profil
`variant=linkedin_recruiter`, ouverture d'une conversation avec `specifics.linkedin.recruiter`, boîtes de réception).
Pour chacune : méthode, chemin, paramètres, corps et réponses 200, 201 et 204, références résolues, sans la
documentation (descriptions, titres, exemples), qui ne dit rien de la forme ; les identifiants des opérations et la
version de la référence restent, avec l'empreinte du fichier lu.

    python tests/unipile_recruiter_extrait.py <openapi.json>            # compare, code 1 sur écart
    python tests/unipile_recruiter_extrait.py <openapi.json> --ecrire   # réécrit l'extrait

La référence est servie à https://api.unipile.com/v2/openapi.json.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

EXTRAIT = Path(__file__).parent / "fixtures" / "unipile_v2_recruiter_openapi_subset.json"
#: Les opérations hors `/recruiter/` qui servent un siège Recruiter.
HORS_CHEMIN = (
    "getAvailableContracts", "selectContract", "getInmailCredits", "getUserProfile",
    "getInboxesList", "getInboxChatsList", "startChat", "startChatFromInbox",
)
DOCUMENTATION = frozenset({"description", "title", "example", "examples", "externalDocs", "deprecated"})
METHODES = ("get", "post", "put", "patch", "delete")
REPONSES = ("200", "201", "204")


def _resolu(schema: dict, valeur, pile=()):
    if isinstance(valeur, dict):
        ref = valeur.get("$ref")
        if isinstance(ref, str):
            if ref in pile:
                return {}
            noeud = schema
            for part in ref.lstrip("#/").split("/"):
                noeud = noeud[part]
            return _resolu(schema, noeud, pile + (ref,))
        return {k: _resolu(schema, v, pile) for k, v in valeur.items()}
    if isinstance(valeur, list):
        return [_resolu(schema, v, pile) for v in valeur]
    return valeur


def _sans_documentation(valeur, noms=False):
    """`noms` : les clés de ce niveau sont des noms de propriétés, gardés tels quels."""
    if isinstance(valeur, dict):
        return {cle: _sans_documentation(sous, cle == "properties")
                for cle, sous in valeur.items() if noms or cle not in DOCUMENTATION}
    if isinstance(valeur, list):
        return [_sans_documentation(sous) for sous in valeur]
    return valeur


def retenue(chemin: str, operation: dict) -> bool:
    return "/recruiter/" in chemin or operation.get("operationId") in HORS_CHEMIN


def extrait(brut: bytes) -> dict:
    schema = json.loads(brut)
    operations = {}
    for chemin, ops in schema["paths"].items():
        for methode, op in ops.items():
            if methode not in METHODES or not retenue(chemin, op):
                continue
            op = _resolu(schema, op)
            parametres = [{"name": p["name"], "in": p["in"], "required": bool(p.get("required")),
                           "schema": _sans_documentation(p.get("schema") or {})}
                          for p in op.get("parameters") or [] if p["name"] != "account_id"]
            corps = (op.get("requestBody") or {}).get("content", {}).get("application/json", {}).get("schema")
            reponses = {}
            for code in REPONSES:
                r = (op.get("responses") or {}).get(code)
                if r is None:
                    continue
                s = (r.get("content") or {}).get("application/json", {}).get("schema")
                reponses[code] = _sans_documentation(s) if s is not None else None
            operations[op["operationId"]] = {
                "method": methode.upper(),
                "path": chemin.removeprefix("/v2/{account_id}"),
                "parameters": parametres,
                "requestBody": _sans_documentation(corps) if corps is not None else None,
                "requestBodyRequired": bool((op.get("requestBody") or {}).get("required")),
                "responses": reponses,
            }
    return {"info": {"version": schema["info"]["version"], "source": "https://api.unipile.com/v2/openapi.json",
                     "sha256": hashlib.sha256(brut).hexdigest()},
            "operations": dict(sorted(operations.items()))}


def charger() -> dict:
    return json.loads(EXTRAIT.read_text(encoding="utf-8"))


def main(argv: list[str]) -> int:
    nouveau = extrait(Path(argv[1]).read_bytes())
    if "--ecrire" in argv:
        EXTRAIT.write_text(json.dumps(nouveau, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n",
                           encoding="utf-8")
        print(f"{len(nouveau['operations'])} opérations écrites, référence {nouveau['info']['version']}")
        return 0
    ancien = charger()
    if ancien["operations"] != nouveau["operations"]:
        avant, apres = set(ancien["operations"]), set(nouveau["operations"])
        print("écart :", sorted(avant ^ apres) or sorted(k for k in avant if ancien["operations"][k]
                                                     != nouveau["operations"][k]))
        return 1
    print("extrait à jour")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
