"""La suite répartie sur plusieurs jobs de CI, sans qu'un essai se perde (`.github/workflows/ci.yml`).

`pytest --partie 2/6` collecte toute la suite et n'en joue qu'un sixième : les identifiants sont triés, puis
distribués à tour de rôle. Le rang ne dépend donc pas de l'ordre de collecte, et les essais lents d'un même fichier
tombent dans des parties différentes, sans table de durées à entretenir. Dans une partie, l'ordre reste celui de pytest.

`--releve-partie FICHIER` écrit ce que la partie a collecté et ce qu'elle a retenu. `python tests/parties.py DOSSIER
COLLECTE` (bibliothèque standard seule) exige ensuite que ces relevés reconstituent la sortie d'un
`pytest --collect-only -q` sans découpage : toutes les parties présentes, la même collecte partout, aucun essai oublié
ni pris deux fois.
"""
from __future__ import annotations

import collections
import json
import pathlib
import re
import sys


def lire_partie(valeur: str) -> tuple[int, int]:
    """`"2/6"` -> `(2, 6)`."""
    m = re.fullmatch(r"(\d+)/(\d+)", valeur)
    if not m or not 1 <= int(m[1]) <= int(m[2]):
        raise ValueError(f"partie invalide {valeur!r} : attendu i/n avec 1 <= i <= n")
    return int(m[1]), int(m[2])


def retenus(identifiants: list[str], rang: int, total: int) -> set[str]:
    return set(sorted(identifiants)[rang - 1::total])


def pytest_addoption(parser):
    parser.addoption("--partie", type=lire_partie, help="ne jouer que la partie i/n de la suite")
    parser.addoption("--releve-partie", help="fichier JSON : essais collectés et retenus (avec --partie)")


def pytest_collection_modifyitems(config, items):
    partie = config.getoption("--partie")
    if partie is None:
        return
    rang, total = partie
    identifiants = [item.nodeid for item in items]
    choisis = retenus(identifiants, rang, total)
    releve = config.getoption("--releve-partie")
    if releve:
        pathlib.Path(releve).write_text(json.dumps({
            "rang": rang, "total": total, "collectes": identifiants,
            "retenus": [i for i in identifiants if i in choisis]}))
    config.hook.pytest_deselected(items=[item for item in items if item.nodeid not in choisis])
    items[:] = [item for item in items if item.nodeid in choisis]


def lire_collecte(sortie: str) -> list[str]:
    """Les identifiants d'une sortie `pytest --collect-only -q`, recoupés avec le compte qu'elle annonce."""
    identifiants = []
    for ligne in sortie.splitlines():
        if not ligne:
            break
        identifiants.append(ligne)
    annonce = re.search(r"^(\d+) tests? collected in ", sortie, re.MULTILINE)
    if not annonce or int(annonce[1]) != len(identifiants):
        raise ValueError(f"collecte illisible ou incomplète : {len(identifiants)} identifiants lus, "
                         f"annoncé {annonce[1] if annonce else 'rien'}")
    return identifiants


def ecarts(releves: list[dict], reference: list[str]) -> list[str]:
    """Ce qui sépare les parties de la suite entière ; liste vide = rien."""
    if not reference:
        return ["collecte de référence vide"]
    if not releves:
        return ["aucun relevé de partie"]
    erreurs = []
    total = releves[0]["total"]
    rangs = sorted(r["rang"] for r in releves)
    if any(r["total"] != total for r in releves) or rangs != list(range(1, total + 1)):
        erreurs.append(f"parties attendues 1..{total}, relevés reçus : {rangs}")
    attendus = collections.Counter(reference)
    for r in releves:
        if collections.Counter(r["collectes"]) != attendus:
            erreurs.append(f"partie {r['rang']} : collecte différente de la référence "
                           f"({len(r['collectes'])} contre {len(reference)})")
    joues = collections.Counter(i for r in releves for i in r["retenus"])
    for titre, lot in (("oubliés", attendus - joues), ("en trop", joues - attendus)):
        if lot:
            erreurs.append(f"{sum(lot.values())} essais {titre}, dont {sorted(lot)[:5]}")
    return erreurs


def main(dossier: str, collecte: str) -> int:
    reference = lire_collecte(pathlib.Path(collecte).read_text())
    releves = [json.loads(p.read_text()) for p in sorted(pathlib.Path(dossier).rglob("partie-*.json"))]
    erreurs = ecarts(releves, reference)
    for erreur in erreurs:
        print(f"::error::{erreur}")
    if erreurs:
        return 1
    tailles = ", ".join(str(len(r["retenus"])) for r in sorted(releves, key=lambda r: r["rang"]))
    print(f"OK : {len(reference)} essais collectés, répartis sans oubli ni doublon ({tailles})")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
