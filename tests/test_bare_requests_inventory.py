"""Aucun appel réseau nu NOUVEAU dans `oto/tools/`.

Un client neuf sort par `oto.tools.common.url_guard.pinned_session` (ou par la session que le
consommateur fournit, admise par `require_guarded`). `BARE` est le compte des sorties nues restantes, par
forme : il ne fait que décroître. Une sortie de plus échoue, une sortie retirée aussi, jusqu'à ce
que le compte le dise. Le compte est global : dans un même changement, une sortie retirée peut en
cacher une ajoutée ; c'est à la relecture de le voir. Hors du relevé : les clients de Google
(`googleapiclient`) et le navigateur (`o_browser`), qui ont leur propre transport.
"""
from __future__ import annotations

import ast
import pathlib
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parent.parent / "oto" / "tools"
#: Le transport gardé lui-même.
GUARD = "common/url_guard.py"

_VERBS = {"get", "post", "put", "patch", "delete", "head", "options", "request"}
_SESSIONS = {"Session", "session"}
_OTHER_CLIENTS = {"httpx", "aiohttp", "urllib3", "http.client", "urllib.request", "websockets"}
#: Sous-modules d'urllib3 qui n'ouvrent rien.
_INERT = {"urllib3.util", "urllib3.exceptions"}

#: Le compte au 23/12/2026, par forme.
BARE = {
    "import httpx": 4,
    "import urllib.request": 3,
    "import websockets": 1,
    "requests": 12,
    "requests.<verb>": 61,
    "requests.Session": 101,
}


def _bare(source: str) -> Counter:
    """Les sorties nues d'un fichier, par forme. `requests` sous un autre nom compte, ainsi que
    le module passé en valeur (`session or requests`)."""
    tree = ast.parse(source)
    found: Counter = Counter()
    aliases = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                if a.name == "requests":
                    aliases.add(a.asname or a.name)
                elif a.name in _OTHER_CLIENTS or a.name.split(".")[0] in _OTHER_CLIENTS:
                    found[f"import {a.name}"] += 1
        elif isinstance(n, ast.ImportFrom) and n.level == 0:
            for a in n.names:
                full = f"{n.module}.{a.name}"
                if n.module in ("requests", "requests.api", "requests.sessions") \
                        and a.name in _VERBS | _SESSIONS:
                    found[f"from requests import {a.name}"] += 1
                elif n.module not in _INERT and {n.module, full, (n.module or "").split(".")[0]} & _OTHER_CLIENTS:
                    found[f"from {n.module} import {a.name}"] += 1
    attributes = {id(n.value): n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and n.id in aliases:
            attr = attributes.get(id(n))
            if attr is None:
                found["requests"] += 1
            elif attr in _VERBS:
                found["requests.<verb>"] += 1
            elif attr in _SESSIONS or attr in ("api", "sessions"):
                found["requests.Session"] += 1
    # Une annotation (`session: requests.Session`) nomme un type, elle n'ouvre rien.
    for note in _annotations(tree):
        for n in ast.walk(note):
            if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) \
                    and n.value.id in aliases and n.attr in _SESSIONS:
                found["requests.Session"] -= 1
    return +found


def _annotations(tree: ast.AST):
    for n in ast.walk(tree):
        if isinstance(n, (ast.AnnAssign, ast.arg)) and n.annotation is not None:
            yield n.annotation
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.returns is not None:
            yield n.returns


def _total() -> dict[str, int]:
    total: Counter = Counter()
    for path in ROOT.rglob("*.py"):
        if path.relative_to(ROOT).as_posix() != GUARD:
            total.update(_bare(path.read_text(encoding="utf-8")))
    return dict(sorted(total.items()))


def test_no_new_bare_call():
    total = _total()
    more = {form: n for form, n in total.items() if n > BARE.get(form, 0)}
    assert not more, f"sortie réseau nue ajoutée : passer par `url_guard.pinned_session` ({more}, admis : {BARE})"
    assert total == BARE, f"sortie nue retirée : baisser `BARE` à {total}"


def test_the_detector_sees_every_form():
    source = ("import requests\n"
              "import requests as r\n"
              "import httpx\n"
              "import urllib.request\n"
              "from urllib import request\n"
              "from requests import get, HTTPError\n"
              "from urllib3.util import parse_url\n"
              "from urllib3 import PoolManager\n"
              "requests.get(u)\n"
              "r.request('GET', u)\n"
              "self.s = requests.Session()\n"
              "http = session or requests\n"
              "send = requests.post\n"
              "def f(s: requests.Session) -> requests.Session: ...\n"
              "except_ = requests.RequestException\n"
              "pinned_session().get(u)\n")
    assert _bare(source) == {
        "import httpx": 1, "import urllib.request": 1, "from urllib import request": 1,
        "from requests import get": 1, "from urllib3 import PoolManager": 1,
        "requests.<verb>": 3, "requests.Session": 1, "requests": 1}
