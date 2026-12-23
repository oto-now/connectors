"""Les deux nomenclatures d'activités (`load_naf_codes`) et le suggéreur, qui ne connaît que la NAF 2025.

Effectifs et libellés : tables de l'Insee (https://www.insee.fr/fr/information/8181066), lues le 22/12/2026.
"""
from __future__ import annotations

import re
from unittest.mock import MagicMock

import pytest

from oto.tools.naf import NAFSuggester
from oto.tools.sirene import load_naf_codes


def test_each_nomenclature_has_its_official_codes_and_none_in_common():
    former, current = load_naf_codes("NAFRev2"), load_naf_codes("NAF25")
    assert (len(former), len(current)) == (732, 747)
    assert not set(former) & set(current)
    assert load_naf_codes() == {**former, **current}


def test_a_code_is_labelled_whatever_its_nomenclature():
    codes = load_naf_codes()
    assert codes["62.01Z"] == "Programmation informatique"
    assert codes["62.10Y"] == "Activités de programmation informatique"


def test_every_code_and_label_is_well_formed():
    for code, label in load_naf_codes().items():
        assert re.fullmatch(r"[0-9]{2}\.[0-9]{2}[A-Z]", code), code
        assert label == label.strip() and label and not label.startswith('"'), code
    # Quatre libellés étaient coupés à leur point-virgule.
    assert load_naf_codes()["15.11Z"] == "Apprêt et tannage des cuirs ; préparation et teinture des fourrures"


def test_an_unknown_nomenclature_is_refused():
    with pytest.raises(ValueError, match="NAFRev2 or NAF25"):
        load_naf_codes("NAF2025")


def test_the_suggester_drops_a_former_code_and_shows_none_to_the_model():
    groq = MagicMock()
    groq.complete_json.return_value = {"suggestions": [
        {"code": "62.01Z", "confidence": 0.9, "reason": "former"},
        {"code": "62.10Y", "confidence": 0.8, "reason": "current"},
    ]}
    suggester = NAFSuggester(groq)
    assert [(s.code, s.label) for s in suggester.suggest("développement de logiciels")] == [
        ("62.10Y", "Activités de programmation informatique")]
    listed = groq.complete_json.call_args.kwargs["user_prompt"]
    assert "62.10Y:" in listed and not any(f"{code}:" in listed for code in load_naf_codes("NAFRev2"))
    assert suggester.validate_code("62.01Z") is None
