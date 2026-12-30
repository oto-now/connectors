"""Pennylane: recording a purchase in two calls, the file then the invoice, as the description declares them.

- the request of each example is the one the Python client sends;
- the summary shown before the import names the supplier, the date and the amount;
- a refused import says what is done, and not to upload the file again; a 5xx, whose outcome is
  unknown, is left to the connector table;
- every text of the two inputs that is free is marked `personal`.
"""
import re
from pathlib import Path

import pytest
import yaml

from oto.tools.pennylane import PennylaneClient
from tests.test_personal_fields import _undeclared

DESCRIPTION = yaml.safe_load(
    (Path(__file__).parent.parent / "connectors" / "pennylane" / "connector.yaml").read_text(encoding="utf-8"))
FUNCTIONS = {f["name"]: f for f in DESCRIPTION["functions"]}
UPLOAD, IMPORT = FUNCTIONS["upload_file"], FUNCTIONS["import_supplier_invoice"]
EXAMPLE = IMPORT["examples"][0]["input"]


class _Answer:
    status_code = 201
    content = b"{}"
    text = "{}"
    ok = True

    def json(self):
        return {"id": 7001}


def _client():
    client = PennylaneClient(api_key="k", rate_limit_delay=0)
    client.requests = []

    def request(method, url, params=None, json=None, timeout=None):
        client.requests.append((method, url, json))
        return _Answer()

    def post(url, files=None, timeout=None):
        client.requests.append(("POST", url, files))
        return _Answer()
    client.session.request, client.session.post = request, post
    return client


def test_the_import_sends_the_body_of_its_example():
    client = _client()
    client.import_supplier_invoice(**EXAMPLE)
    [(method, url, body)] = client.requests
    assert (method, url) == ("POST", DESCRIPTION["connector"]["base_url"] + IMPORT["call"]["path"])
    declared = {api: EXAMPLE[arg] for api, arg in IMPORT["call"]["body"].items() if arg in EXAMPLE}
    assert body == {**declared, "import_as_incomplete": False}  # the API's own default, which the client writes


def test_the_upload_sends_one_file_part_under_the_same_name():
    client = _client()
    client.upload_file_bytes(b"%PDF-1.4", "FA-2026-118.pdf")
    [(method, url, files)] = client.requests
    assert (method, url) == ("POST", DESCRIPTION["connector"]["base_url"] + UPLOAD["call"]["path"])
    assert set(files) == set(UPLOAD["call"]["files"]) == {"file"}


def test_the_summary_names_the_supplier_the_date_and_the_amount():
    cited = set(re.findall(r"\{(\w+)\}", IMPORT["confirm"]["summary"]))
    assert {"label", "supplier_id", "date", "currency_amount", "currency"} <= cited
    assert {"label", "supplier_id", "date", "currency_amount", "currency"} <= set(IMPORT["input"]["required"])
    assert IMPORT["class"] == "sensitive"


def test_the_supplier_is_read_before_the_person_accepts():
    [read] = IMPORT["confirm"]["reads"]
    assert read["function"] == "get_supplier"
    assert read["arguments"] == {"supplier_id": {"argument": "supplier_id"}}
    assert read["show"]["supplier"]["path"] == "name"


@pytest.mark.parametrize("refusal", IMPORT["refusals"], ids=lambda r: str(r["when"]))
def test_a_refused_import_says_what_is_done(refusal):
    assert "no invoice was recorded" in refusal["message"].lower()
    assert re.search(r"do not upload (the file|it) again", refusal["message"], re.I)


def test_every_4xx_of_the_connector_is_reworded_and_no_5xx():
    statuses = {s for e in DESCRIPTION["connector"]["errors"]
                for s in (e["status"] if isinstance(e["status"], list) else [e["status"]])}
    assert {r["when"] for r in IMPORT["refusals"]} == {s for s in statuses if s < 500}


def test_free_texts_are_personal():
    assert _undeclared(UPLOAD["input"]) == set()
    # A VAT code, whose pattern is shared by the whole connector.
    assert _undeclared(IMPORT["input"]) == {"invoice_lines[].vat_rate"}
