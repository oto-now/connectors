"""La description `fod` face aux deux nomenclatures d'activités : les refus d'un code par le stock Sirene, à la forme que
FOD a arrêtée le 22/12/2026, et des exemples qui valent avant comme après le passage à la NAF 2025.
"""
from __future__ import annotations

import re

import pytest

from oto.connectors import serve
from oto.connectors.descriptions.fod import DESCRIPTION
from oto.tools.sirene import load_naf_codes

SEARCH = serve.function(DESCRIPTION, "company_search_establishments")
FORMER = {
    "detail": "naf : 86.90F est un code NAF rév. 2, remplacé par la NAF 2025.", "parametre": "naf",
    "code": "naf_ancienne_nomenclature", "naf_demande": "86.90F", "correspondance": "multiple",
    "successeurs": [{"naf": "86.93Y", "libelle": "…", "part_mesuree": 0.5215}], "part_hors_table": 0.0087,
}


@pytest.mark.parametrize("body, code", [
    (FORMER, "naf_code_replaced"),
    ({"detail": "naf : 99.98X est inconnu.", "parametre": "naf", "code": "naf_inconnu"}, "naf_code_unknown"),
    # Un autre 400 de FOD, sans code : le refus commun.
    ({"detail": "limit : 1000 au plus", "parametre": "limit"}, "invalid_request"),
])
def test_a_refused_activity_code_is_a_named_refusal(body, code):
    refusal = serve.refusal(DESCRIPTION, SEARCH, 400, body)
    assert refusal["code"] == code
    # Le message est fixe : rien du corps n'y passe.
    assert "86.9" not in refusal["message"]


def test_the_texts_quote_real_codes_of_both_lists():
    for name, field in (("company_search_establishments", "naf"), ("company_search", "naf")):
        text = serve.function(DESCRIPTION, name)["input"]["properties"][field]["description"]
        quoted = re.findall(r"\b[0-9]{2}\.[0-9]{2}[A-Z]\b", text)
        assert set(quoted) & set(load_naf_codes("NAFRev2")) and set(quoted) & set(load_naf_codes("NAF25")), name
        assert set(quoted) <= set(load_naf_codes()), name


def test_no_example_depends_on_the_list_in_force():
    for fn in DESCRIPTION["functions"]:
        for example in fn.get("examples", []):
            assert not re.search(r"[0-9]{2}\.?[0-9]{2}[A-Z]\b", str(example["input"].get("naf", ""))), (fn["name"], example)
