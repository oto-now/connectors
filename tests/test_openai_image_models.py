"""Les modèles d'image d'OpenAI : aucun alias « latest » servi, un nom daté par défaut et dans les exemples."""
from __future__ import annotations

import pathlib
import re

import yaml

from oto.tools.openai import OpenAIImageClient

DESCRIPTION = pathlib.Path(__file__).resolve().parent.parent / "connectors" / "openai" / "connector.yaml"
ARRETES = {"gpt-image-1", "gpt-image-1.5", "gpt-image-1-mini", "gpt-image-2", "gpt-image-2-2026-04-21"}
DATED = re.compile(r"-\d{4}-\d{2}-\d{2}$")


def _functions() -> list[dict]:
    functions = yaml.safe_load(DESCRIPTION.read_text(encoding="utf-8"))["functions"]
    with_model = [f for f in functions if "model" in f["input"]["properties"]]
    assert {f["name"] for f in with_model} == {"generate_image", "edit_image"}
    return with_model


def test_aucun_alias_latest_n_est_servi():
    for function in _functions():
        assert [m for m in function["input"]["properties"]["model"]["enum"] if m.endswith("-latest")] == []


def test_aucun_modele_arrete_n_est_servi():
    for function in _functions():
        assert ARRETES & set(function["input"]["properties"]["model"]["enum"]) == set()


def test_les_exemples_nomment_un_modele_date_de_la_liste():
    for function in _functions():
        served = function["input"]["properties"]["model"]["enum"]
        for example in function["examples"]:
            assert example["input"]["model"] in served
            assert DATED.search(example["input"]["model"]), example["title"]


def test_le_client_a_pour_defaut_un_modele_date_de_la_liste():
    model = OpenAIImageClient(api_key="k").model
    assert DATED.search(model)
    assert all(model in f["input"]["properties"]["model"]["enum"] for f in _functions())


def test_une_image_se_fait_en_tache_de_fond_sous_son_propre_delai():
    assert {(f["background"], f["timeout_s"]) for f in _functions()} == {(True, 180)}
