"""Un réglage que l'hôte lit auprès du service avec la clé (`settings[].read_from`, règle 43, cas communs `setting_read.yaml`) :
ce que la fabrique admet, et ce que la lib n'en fait pas."""
import copy

import pytest
import yaml

from engine_fake import answer, play
from fabrique import setting_read_cases
from fabrique.descriptions import CONNECTORS, DescriptionError, check
from fabrique.setting_read import READ_HOSTS, REFUSALS
from fabrique.typescript import connector_module
from fabrique.descriptions import load_all
from oto.connectors import descriptions
from oto.connectors.engine.errors import AccountSettingError

PATH = CONNECTORS / "payfit" / "connector.yaml"
SOURCE = yaml.safe_load(PATH.read_text(encoding="utf-8"))
CREDENTIAL = {"api_key": "test-key-not-real"}


def _twice(connector):
    connector["settings"].append({**copy.deepcopy(connector["settings"][0]), "name": "other_id"})
    connector["headers"] = {"X-Other": "{other_id}"}


@pytest.mark.parametrize("code, mutate", [
    ("setting_read_auth", lambda c: c.update(auth={"kind": "api_key", "in": "query", "name": "key", "key": "api_key"})),
    ("setting_read_auth", lambda c: c["credential"][0].update(holder="host")),
    ("setting_read_host", lambda c: c["settings"][0]["read_from"].update(url="https://partner-api.payfit.com/introspect")),
    ("setting_read_host", lambda c: c["settings"][0]["read_from"].update(url="https://oauth.payfit.com.example.com/introspect")),
    ("setting_read_body", lambda c: c["settings"][0]["read_from"].update(body={"token": "company_id"})),
    ("setting_read_body", lambda c: c["settings"][0]["read_from"].update(method="GET")),
    ("setting_read_twice", _twice),
], ids=["key_in_the_query", "key_of_the_host", "unlisted_host", "longer_host", "body_not_a_credential", "body_in_a_get", "two_settings"])
def test_rule_42_refuses(code, mutate):
    assert code in REFUSALS
    description = copy.deepcopy(SOURCE)
    mutate(description["connector"])
    with pytest.raises(DescriptionError, match=f": {code}: "):
        check(description, PATH)


@pytest.mark.parametrize("url", [
    "http://oauth.payfit.com/introspect", "https://{company_id}.payfit.com/introspect", "https://oauth.payfit.com/introspect?token=x",
    "https://person@oauth.payfit.com/introspect", "https://oauth.payfit.com:8443/introspect", "https://oauth.payfit.com/introspect/"])
def test_the_address_is_fixed_and_https(url):
    description = copy.deepcopy(SOURCE)
    description["connector"]["settings"][0]["read_from"]["url"] = url
    with pytest.raises(DescriptionError):
        check(description, PATH)


@pytest.mark.parametrize("setting", [{"type": "url"}, {"type": "choice", "choices": ["a", "b"]}])
def test_only_a_text_setting_is_read(setting):
    description = copy.deepcopy(SOURCE)
    read = description["connector"]["settings"][0]["read_from"]
    description["connector"]["settings"][0] = {"name": "company_id", "label": "Company ID", "read_from": read, **setting}
    with pytest.raises(DescriptionError):
        check(description, PATH)


def test_every_listed_host_serves_a_description():
    """Un hôte qui ne sert plus sort de la liste : elle dit où des clés partent."""
    reading = {d.data["connector"]["name"] for d in load_all()
               if any("read_from" in s for s in d.data["connector"].get("settings", []))}
    assert reading == set(READ_HOSTS)


def test_the_typescript_output_carries_the_read():
    (payfit,) = [d for d in load_all() if d.data["connector"]["name"] == "payfit"]
    source = connector_module(payfit).source
    assert '"readFrom"' in source and "read_from" not in source


def test_a_case_that_lies_is_refused(tmp_path):
    data = yaml.safe_load(setting_read_cases.CASES.read_text(encoding="utf-8"))
    data["answers"][0]["value"] = "another"
    path = tmp_path / "setting_read.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(DescriptionError, match="'text'"):
        setting_read_cases.load(path)


def test_the_python_engine_carries_the_declaration_and_never_makes_the_read():
    """Écart voulu : le consommateur donne le réglage. Sans lui, l'appel est refusé, et rien ne part."""
    description = descriptions.load("payfit")
    (setting,) = description["connector"]["settings"]
    assert setting["read_from"]["url"] == "https://oauth.payfit.com/introspect"
    _, vendor = play(description, "get_payroll_status", {"date": "202601"}, answer(200, {}),
                     credential=CREDENTIAL, settings={"company_id": "c-1"})
    assert [r.url.split("?")[0] for r in vendor.requests] == ["https://partner-api.payfit.com/companies/c-1/payroll-status"]
    with pytest.raises(AccountSettingError):
        play(description, "get_payroll_status", {"date": "202601"}, credential=CREDENTIAL, settings={})
