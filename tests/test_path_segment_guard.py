"""Garde : une valeur entre dans le chemin d'une requête par `path_segment` (`oto.tools.common.path_segment`), jamais nue.

Le contrôle lit le code sans l'exécuter : dans `oto/tools` et `oto/connectors`, toute valeur posée après un `/` d'un texte
sans espace (`f"/lists/{x}"`, `"/lists/" + x`, `"/lists/{}".format(x)`, `"/lists/%s" % x`), et tout argument de fonction
suivi d'un `/` en tête de texte (`f"{x}/items"`), doit être un appel de `path_segment` ou d'`integer_id`, une fonction ou une
variable qui n'en vient que de là, ou une constante du module. Il ne voit pas une valeur qui est le chemin entier
(`request(x)`), ni un chemin assemblé autrement (`"/".join`).

Les chemins écrits avant cette règle sont comptés, par fichier et par fonction, dans `path_segment_baseline.json`. Le compte ne
monte jamais, et baisse avec chaque fonction corrigée : `python tests/test_path_segment_guard.py` réécrit le fichier,
et refuse une hausse.
"""
import ast
import collections
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
BASELINE = pathlib.Path(__file__).resolve().parent / "path_segment_baseline.json"
FOLDERS = ("oto/tools", "oto/connectors")
MODULE = "path_segment"
# Les fonctions qui écrivent une valeur dans un chemin, chacune dans le module de son nom. `int` n'en est pas : il arrondit.
WRITERS = {MODULE, "integer_id"}
# Le texte qui précède la valeur : sans espace (une adresse, pas une phrase), hors de la query, un `/` quelque part.
_IN_PATH = re.compile(r"[^\s?#]*/[^\s?#]*")
_CONSTANT = re.compile(r"_*[A-Z][A-Z0-9_]*")


def _names(tree: ast.Module, near: pathlib.Path | None = None) -> set[str]:
    """Les noms que `path_segment` porte dans ce module, alias compris, et ceux des fonctions qui ne rendent que lui, celles
    d'un module voisin (`from ._common import own`, `from . import checks`) comprises quand `near` donne le fichier."""
    names = {alias.asname or alias.name for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
             and (node.module or "").split(".")[-1] in WRITERS for alias in node.names if alias.name in WRITERS}
    for node in ast.walk(tree) if near else ():
        if isinstance(node, ast.ImportFrom) and node.level and node.module:
            other = near.parents[node.level - 1].joinpath(*node.module.split(".")).with_suffix(".py")
            if other.is_file():
                own = _names(ast.parse(other.read_text(encoding="utf-8")))
                names |= {alias.asname or alias.name for alias in node.names if alias.name in own}
        elif isinstance(node, ast.ImportFrom) and node.level:  # `from . import checks as c`, puis `c.object_id(…)`
            for alias in node.names:
                other = near.parents[node.level - 1] / f"{alias.name}.py"
                if other.is_file():
                    names |= _names(ast.parse(other.read_text(encoding="utf-8")))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            returned = [each.value for each in ast.walk(node) if isinstance(each, ast.Return)]
            if returned and all(_calls(value, names) for value in returned):
                names.add(node.name)
    return names


def _calls(value: ast.AST | None, names: set[str]) -> bool:
    if not isinstance(value, ast.Call):
        return False
    called = value.func
    return (called.id if isinstance(called, ast.Name) else getattr(called, "attr", None)) in names


def _safe(value: ast.AST, names: set[str]) -> bool:
    if isinstance(value, ast.Constant) or _calls(value, names):
        return True
    name = value.id if isinstance(value, ast.Name) else getattr(value, "attr", "")
    return bool(_CONSTANT.fullmatch(name))


def _arguments(node: ast.AST) -> set[str]:
    given = node.args
    return {each.arg for each in (*given.posonlyargs, *given.args, *given.kwonlyargs)} - {"self", "cls"}


def _checked(node: ast.AST, names: set[str]) -> set[str]:
    """Les variables de cette fonction qui ne reçoivent que `path_segment`."""
    values = collections.defaultdict(list)
    for each in ast.walk(node):
        if isinstance(each, ast.Assign):
            for target in each.targets:
                for name in ast.walk(target):
                    if isinstance(name, ast.Name):
                        values[name.id].append(each.value if name is target else None)
        elif isinstance(each, (ast.AugAssign, ast.AnnAssign, ast.For, ast.comprehension, ast.NamedExpr)):
            values.update({name.id: [None] for name in ast.walk(each.target) if isinstance(name, ast.Name)})
    return {name for name, given in values.items() if all(_calls(value, names) for value in given)}


def _text(node: ast.AST) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _placed(node: ast.AST, arguments: set[str]) -> list[ast.AST]:
    """Les valeurs que ce nœud pose dans un chemin."""
    if isinstance(node, ast.JoinedStr):
        before, out = "", []
        first = node.values[0].value if node.values and isinstance(node.values[0], ast.FormattedValue) else None
        if isinstance(first, ast.Name) and first.id in arguments and len(node.values) > 1 \
                and re.match(r"/[^\s]", _text(node.values[1]) or ""):
            out.append(first)
        for part in node.values:
            if isinstance(part, ast.FormattedValue):
                if _IN_PATH.fullmatch(before):
                    out.append(part.value)
                before += "x"
            else:
                before += _text(part) or ""
        return out
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = node.left.right if isinstance(node.left, ast.BinOp) and isinstance(node.left.op, ast.Add) else node.left
        if isinstance(left, ast.JoinedStr):
            left = left.values[-1] if left.values else left
        return [node.right] if _IN_PATH.fullmatch(_text(left) or "") else []
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
        given = node.right.elts if isinstance(node.right, ast.Tuple) else [node.right]
        return _filled(_text(node.left), r"%[sdr]", given)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "format":
        return _filled(_text(node.func.value), r"\{[^{}]*\}", [*node.args, *(each.value for each in node.keywords)])
    return []


def _filled(text: str | None, mark: str, given: list[ast.AST]) -> list[ast.AST]:
    if text is None or not any(_IN_PATH.fullmatch(text[:found.start()]) for found in re.finditer(mark, text)):
        return []
    return given


def bare(source: str, near: pathlib.Path | None = None) -> dict[str, int]:
    """Le nombre de valeurs nues dans un chemin, par fonction (`Classe.methode`, `<module>`)."""
    tree = ast.parse(source)
    names = _names(tree, near)
    found: collections.Counter = collections.Counter()

    def visit(node: ast.AST, inside: tuple, arguments: frozenset, checked: frozenset) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            inside = (*inside, node.name)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            own, safe = _arguments(node), _checked(node, names)
            arguments, checked = arguments | own, (checked - own) | safe
        count = sum(not (_safe(value, names) or isinstance(value, ast.Name) and value.id in checked)
                    for value in _placed(node, arguments))
        if count:
            found[".".join(inside) or "<module>"] += count
        for child in ast.iter_child_nodes(node):
            visit(child, inside, arguments, checked)

    visit(tree, (), frozenset(), frozenset())
    return dict(sorted(found.items()))


def measured() -> dict[str, dict[str, int]]:
    out = {}
    for folder in FOLDERS:
        for path in sorted((ROOT / folder).rglob("*.py")):
            relative = path.relative_to(ROOT).as_posix()
            if relative.startswith("oto/connectors/descriptions/"):
                continue  # des données générées
            count = bare(path.read_text(encoding="utf-8"), path)
            if count:
                out[relative] = count
    return out


def test_no_new_value_enters_a_path_bare():
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    more = [f"{path}: {name}: {count} (accepted: {baseline.get(path, {}).get(name, 0)})"
            for path, functions in measured().items() for name, count in functions.items()
            if count > baseline.get(path, {}).get(name, 0)]
    assert not more, ("A value enters the path of a request without oto.tools.common.path_segment: write "
                      "f\"/lists/{path_segment(list_id, 'list_id')}\".\n" + "\n".join(more))


def test_the_baseline_follows_what_was_fixed():
    baseline, now = json.loads(BASELINE.read_text(encoding="utf-8")), measured()
    less = [f"{path}: {name}: {now.get(path, {}).get(name, 0)}, not {count}"
            for path, functions in baseline.items() for name, count in functions.items()
            if now.get(path, {}).get(name, 0) < count]
    assert not less, "Fixed since: run `python tests/test_path_segment_guard.py`.\n" + "\n".join(less)


def test_the_guard_sees_each_way_to_write_a_path():
    head = "from oto.tools.common.path_segment import path_segment as seg\nfrom oto.tools.common.integer_id import integer_id\nBASE = 'a'\n"
    for line in ('f"/lists/{x}"', 'f"{BASE}/lists/{x}/items"', 'f"lists/{quote(x)}"', '"/lists/" + x', 'f"{BASE}/lists/" + x',
                 '"/lists/" + x + "/items/" + y', '"/lists/{}".format(x)', '"/lists/{a}".format(a=x)', '"/lists/%s" % x',
                 'f"{x}/items"', 'f"/compare/a...{x}"', 'f"/users/id-{x}"', 'f"/lists/{int(x)}"'):
        assert bare(f"{head}def f(x, y):\n    return {line}\n").get("f"), line
    for line in ("f\"/lists/{seg(x, 'x')}\"", 'f"/lists/{BASE}"', 'f"/lists?after={x}"', 'f"no slash / {x}"', '"/lists/" + BASE',
                 "f\"/lists/{own(x)}\"", '"/lists"', 'f"/lists/{integer_id(x)}"', 'f"/lists/{z}"'):
        assert not bare(f"{head}def own(x):\n    return seg(x, 'x')\ndef f(x, y):\n    z = seg(x, 'x')\n    return {line}\n").get("f"), line


def test_a_helper_of_a_neighbour_module_is_known(tmp_path):
    (tmp_path / "_common.py").write_text("from oto.tools.common.path_segment import path_segment\n"
                                         "def own(x):\n    return path_segment(x, 'x')\ndef raw(x):\n    return x\n")
    source = "from ._common import own, raw\ndef f(x):\n    return f\"/lists/{own(x)}\"\ndef g(x):\n    return f\"/lists/{raw(x)}\"\n"
    assert bare(source, tmp_path / "client.py") == {"g": 1}


if __name__ == "__main__":
    try:
        test_no_new_value_enters_a_path_bare()
    except AssertionError as error:
        sys.exit(str(error))
    BASELINE.write_text(json.dumps(measured(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
