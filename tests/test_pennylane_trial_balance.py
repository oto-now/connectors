"""Balance auxiliaire de `PennylaneClient.get_trial_balance`.

`auxiliary=True` demande à Pennylane les comptes auxiliaires (un compte 401...
par fournisseur, 411... par client) : `is_auxiliary=true` part en query, écrit
comme la description l'écrit. Le défaut ne change rien à la requête d'avant.
"""

from pathlib import Path

import yaml

from oto.tools.pennylane.client import PennylaneClient

DESCRIPTION = yaml.safe_load(
    (Path(__file__).parent.parent / "connectors" / "pennylane" / "connector.yaml").read_text())


def _client():
    c = PennylaneClient(api_key="k", rate_limit_delay=0)
    calls = []

    def fake_fetch(endpoint, params=None, retries=3):
        calls.append({"endpoint": endpoint, "params": dict(params or {})})
        return {"items": [{"number": "401ACME", "label": "ACME"}], "has_more": False}

    c.fetch = fake_fetch
    c._calls = calls
    return c


def test_auxiliary_sends_is_auxiliary_true():
    c = _client()
    out = c.get_trial_balance("2025-01-01", "2025-12-31", auxiliary=True)
    assert c._calls[0]["endpoint"] == "trial_balance"
    assert c._calls[0]["params"]["is_auxiliary"] == "true"
    assert out == [{"number": "401ACME", "label": "ACME"}]


def test_default_request_is_unchanged():
    c = _client()
    c.get_trial_balance("2025-01-01", "2025-12-31")
    assert c._calls[0]["params"] == {
        "period_start": "2025-01-01", "period_end": "2025-12-31", "limit": 100}


def test_description_sends_the_same_flag():
    fn = next(f for f in DESCRIPTION["functions"] if f["name"] == "get_trial_balance")
    assert fn["call"]["query"]["is_auxiliary"] == "auxiliary"
    assert fn["input"]["properties"]["auxiliary"]["const"] is True
