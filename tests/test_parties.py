"""Le découpage de la suite (`parties.py`) et le contrôle obligatoire `test` de `ci.yml`."""
import pathlib

import pytest
import yaml

from parties import ecarts, lire_collecte, lire_partie, retenus

IDS = [f"tests/test_x.py::test_{n}" for n in range(11)]
CI = yaml.safe_load((pathlib.Path(__file__).resolve().parents[1] / ".github/workflows/ci.yml").read_text())["jobs"]


def _releves(total=3):
    return [{"rang": r, "total": total, "collectes": list(IDS), "retenus": sorted(retenus(IDS, r, total))}
            for r in range(1, total + 1)]


def test_parts_rebuild_the_whole_suite_whatever_the_collection_order():
    assert ecarts(_releves(), IDS) == []
    assert retenus(IDS[::-1], 2, 3) == retenus(IDS, 2, 3)


@pytest.mark.parametrize("abime", [
    lambda r: r.pop(),
    lambda r: r[0]["retenus"].pop(),
    lambda r: r[0]["retenus"].append(r[1]["retenus"][0]),
    lambda r: r[2]["collectes"].pop(),
    lambda r: r.clear(),
], ids=["part_missing", "test_lost", "test_twice", "other_collection", "nothing"])
def test_a_hole_or_a_duplicate_is_refused(abime):
    releves = _releves()
    abime(releves)
    assert ecarts(releves, IDS)


@pytest.mark.parametrize("valeur", ["0/3", "4/3", "1", "a/b"])
def test_an_impossible_part_is_refused(valeur):
    with pytest.raises(ValueError):
        lire_partie(valeur)


def test_a_truncated_collection_is_refused():
    assert lire_collecte("a::b\n\n1 test collected in 0.1s\n") == ["a::b"]
    with pytest.raises(ValueError):
        lire_collecte("a::b\n\n2 tests collected in 0.1s\n")


def test_the_required_check_runs_always_and_accepts_only_success():
    """`test` est le contrôle exigé par la protection de `main` : un job sauté y compterait comme réussi."""
    assert CI["test"]["if"] == "always()"
    assert set(CI["test"]["needs"]) == {"suite", "collecte"}
    verdict = CI["test"]["steps"][-1]
    assert verdict["if"] == "always()"
    assert verdict["env"] == {"SUITE": "${{ needs.suite.result }}", "COLLECTE": "${{ needs.collecte.result }}"}
    assert '"$SUITE" != success' in verdict["run"] and '"$COLLECTE" != success' in verdict["run"]
    assert "continue-on-error" not in str(CI)
