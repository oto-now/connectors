"""Les conditions d'utilisation du service (`connector.terms`, règle 38, docs/conception/format-de-description.md) : la
forme et ses refus, l'exigence pour un connecteur partagé, la liste d'attente, et ce que portent les deux sorties."""
import copy
import dataclasses
import datetime
import re

import pytest
from jsonschema import Draft202012Validator

from fabrique import served, terms_cases
from fabrique.descriptions import CONNECTORS, DescriptionError, check, load_all, schema
from fabrique.terms import REFUSALS, check_pending, load_pending, parse_pending, terms_refusal
from fabrique.typescript import connector_module
from oto.connectors.custom_api.profile import CONNECTOR_KEYS

CASES = terms_cases.load()
DESCRIPTIONS = {d.name: d for d in load_all(CONNECTORS)}
PAGE = {"url": "https://www.example.com/legal/terms", "checked_on": "2026-12-29"}
SELLSY = DESCRIPTIONS["sellsy"]


def _with(terms):
    data = copy.deepcopy(SELLSY.data)
    data["connector"].pop("terms", None)
    if terms is not None:
        data["connector"]["terms"] = terms
    return data


def _path(tmp_path, pending=()):
    """Un dossier `connectors/` d'essai, et sa liste d'attente."""
    lines = "".join(f"  {name}: to be read\n" for name in pending)
    (tmp_path / "terms_pending.yaml").write_text("pending:\n" + lines if lines else "pending: {}\n", encoding="utf-8")
    return tmp_path / "sellsy" / "connector.yaml"


def _names(cases):
    return [case["name"] for case in cases]


@pytest.mark.parametrize("case", CASES["accepted"], ids=_names(CASES["accepted"]))
def test_an_accepted_value_passes_the_rule_and_the_schema(case, tmp_path):
    check(_with(case["terms"]), _path(tmp_path, ["sellsy"] if case["name"] == "not_found" else ()))


@pytest.mark.parametrize("case", CASES["refused"], ids=_names(CASES["refused"]))
def test_a_refused_value_is_named_before_the_schema(case, tmp_path):
    with pytest.raises(DescriptionError, match=f"connector.terms: {case['refusal']}: "):
        check(_with(case["terms"]), _path(tmp_path))


def test_the_schema_refuses_the_same_shapes():
    """Le schéma, que lit aussi un éditeur, dit la même forme ; le suivi et la validité d'une date restent à la règle."""
    beyond = {"terms_url_tracking", "terms_date_future"}
    validator = Draft202012Validator({**schema()["$defs"]["terms"], "$defs": schema()["$defs"]})
    assert all(validator.is_valid(case["terms"]) for case in CASES["accepted"])
    passed = {case["name"] for case in CASES["refused"] if validator.is_valid(case["terms"])}
    assert passed == {c["name"] for c in CASES["refused"] if c["refusal"] in beyond} | {"day_that_does_not_exist"}


def test_an_unquoted_date_is_refused_with_what_to_write():
    """YAML lit une date sans guillemets comme une date, pas comme un texte."""
    code, message = terms_refusal({**PAGE, "checked_on": datetime.date(2026, 12, 29)})
    assert code == "terms_date_malformed" and 'a quoted date: "YYYY-MM-DD"' in message


def test_the_day_may_be_the_next_one_elsewhere():
    today = datetime.date(2026, 12, 28)
    assert terms_refusal(PAGE, today) is None
    assert terms_refusal(PAGE, datetime.date(2026, 12, 27))[0] == "terms_date_future"


def test_a_shared_connector_says_its_terms(tmp_path):
    with pytest.raises(DescriptionError, match=re.escape('connector.terms: terms_missing: write terms: { url: "https://…"')):
        check(_with(None), _path(tmp_path))


def test_not_found_and_the_pending_list_go_together(tmp_path):
    check(_with({"none": "not_found"}), _path(tmp_path, ["sellsy"]))
    with pytest.raises(DescriptionError, match="terms_missing: .*as connectors/terms_pending.yaml names it"):
        check(_with(None), _path(tmp_path, ["sellsy"]))
    with pytest.raises(DescriptionError, match="connector.terms is written: drop 'sellsy' from connectors/terms_pending.yaml"):
        check(_with(PAGE), _path(tmp_path, ["sellsy"]))


def test_not_found_is_refused_outside_the_pending_list(tmp_path):
    with pytest.raises(DescriptionError, match="not_found is for the connectors connectors/terms_pending.yaml names"):
        check(_with({"none": "not_found"}), _path(tmp_path))


def test_the_pending_list_names_described_connectors_and_their_reason():
    with pytest.raises(DescriptionError, match="no description named gone"):
        check_pending({"gone": "x"}, {"sellsy"})
    for text in ("pending:\n  sellsy: ''\n", "pending: [sellsy]\n", "sellsy: x\n", "pending: {}\nother: {}\n"):
        with pytest.raises(DescriptionError, match="expects pending alone"):
            parse_pending(text)


def test_every_shared_connector_says_its_terms_and_the_list_names_those_not_found():
    terms = {name: d.data["connector"]["terms"] for name, d in DESCRIPTIONS.items()}
    assert {name for name, said in terms.items() if said.get("none") == "not_found"} == set(load_pending(CONNECTORS))


def test_both_outputs_carry_the_terms():
    described = dataclasses.replace(SELLSY, data=_with(PAGE))
    line = '  terms: {"url": "https://www.example.com/legal/terms", "checkedOn": "2026-12-29"},\n'
    assert line in connector_module(described).source
    assert served.served(described)["connector"]["terms"] == PAGE
    assert '  terms: {"none": "open_data"},\n' in connector_module(
        dataclasses.replace(SELLSY, data=_with({"none": "open_data"}))).source
    without = dataclasses.replace(SELLSY, data=_with(None))
    assert "\n  terms: " not in connector_module(without).source and "terms" not in served.served(without)["connector"]


def test_the_host_cases_leave_out_what_only_the_fabrique_refuses():
    source = terms_cases.typescript_source(CASES)
    assert "terms_date_future" not in source and "checkedOn" in source and "checked_on" not in source
    assert all(f'"{code}"' in source for code in REFUSALS if code != "terms_date_future")


def test_a_custom_api_does_not_admit_terms():
    assert "terms" not in CONNECTOR_KEYS
