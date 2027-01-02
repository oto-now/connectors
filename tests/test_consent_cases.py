"""Les cas communs d'un consentement (`connectors/_cases/consent.yaml`) côté Python : la fabrique juge les formes et leurs
refus (règle 44), et le moteur de la lib, qui n'exécute pas de consentement, joue l'accès par lequel un compte s'ouvre. Le
paquet de l'hôte joue le reste (`ts/src/consent-cases.ts`)."""
from __future__ import annotations

import pytest
import yaml

from fabrique import consent_cases
from fabrique.consent_forms import REFUSALS
from fabrique.descriptions import DescriptionError, check_rules
from oto.connectors.engine.accesses import UnknownAccess, view

LOADED = consent_cases.load()
KEY = {"auth": {"kind": "bearer", "token": "api_key"}, "credential": [{"name": "api_key", "label": "API key", "secret": True}],
       "modes": ["byo_user"]}


def described(declared: list[dict]) -> dict:
    """Une description à plusieurs accès, tous à clé : seuls leur nom et leur marque comptent ici."""
    description = consent_cases.description(KEY["auth"])
    connector = {k: v for k, v in description["connector"].items() if k not in ("auth", "credential", "modes")}
    return {**description, "connector": {**connector, "accesses": [{"label": a["name"], **a, **KEY} for a in declared]}}


@pytest.mark.parametrize("case", LOADED.accesses, ids=[case["name"] for case in LOADED.accesses])
def test_an_account_opens_by_the_access_it_retained_or_the_original_one(case):
    description = described(case["declared"])
    if case["opens"] is None:
        with pytest.raises(UnknownAccess):
            view(description, case["retained"])
    else:
        assert view(description, case["retained"]) == view(description, case["opens"])


def test_two_original_accesses_are_refused():
    with pytest.raises(DescriptionError, match="one at most"):
        check_rules(described([{"name": "key", "original": True}, {"name": "other", "original": True}]), "test")


def test_a_sign_in_is_never_the_original_access():
    description = described([{"name": "key"}, {"name": "oauth"}])
    key, oauth = description["connector"]["accesses"]
    del oauth["credential"]
    oauth.update(original=True, auth=LOADED.cases[0]["auth"])
    with pytest.raises(DescriptionError, match="access oauth cannot be original: only an access by a typed key can"):
        check_rules(description, "test")
    with pytest.raises(UnknownAccess):  # the engine neither, should such a description reach it
        view(description, None)


def test_an_unknown_recorded_access_is_refused_whatever_the_mark():
    description = described([{"name": "key", "original": True}, {"name": "other"}])
    with pytest.raises(UnknownAccess, match="access 'former' is not declared"):
        view(description, "former")
    with pytest.raises(UnknownAccess):
        view(description, "")


def test_an_introspection_with_a_setting_is_refused():
    description = consent_cases.description(next(c["auth"] for c in LOADED.cases if "introspect" in c))
    description["connector"]["settings"] = [{"name": "zone", "label": "Zone", "type": "choice", "choices": ["eu"]}]
    description["connector"]["base_url"] = "https://{zone}.example.test"
    with pytest.raises(DescriptionError, match="consent_introspect_settings"):
        check_rules(description, "test")


def test_every_other_refusal_has_a_case():
    assert {r["code"] for r in LOADED.refused} | {"consent_introspect_settings"} == set(REFUSALS)


@pytest.mark.parametrize("mutate, message", [
    (lambda d: d["refused"][0].update(code="consent_introspect_host"), "rule 44 says"),
    (lambda d: d["cases"][1].pop("revoke"), "revoke is given exactly when"),
    (lambda d: d["cases"][1]["auth"]["token_headers"].update({"X-Api-Version": "{version}"}), "does not match the description schema"),
    (lambda d: d["cases"][1]["auth"].update(scopes=["read"]), "does not match the description schema"),
    (lambda d: d["cases"].append(d["cases"][0]), "declared twice"),
], ids=["another_code", "request_missing", "template_in_a_header", "scopes_with_no_scopes", "twice"])
def test_a_case_is_checked_like_a_description(tmp_path, mutate, message):
    data = yaml.safe_load(consent_cases.CASES.read_text(encoding="utf-8"))
    mutate(data)
    path = tmp_path / "consent.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(DescriptionError, match=message):
        consent_cases.load(path)
