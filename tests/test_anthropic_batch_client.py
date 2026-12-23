"""Client Anthropic Batch : la requête envoyée et la lecture des réponses, sans réseau.

Le SDK est doublé : il est en extra, et la CI ne l'installe pas."""
from __future__ import annotations

import sys
from types import SimpleNamespace as NS

import pytest


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setitem(sys.modules, "anthropic", NS(Anthropic=lambda api_key: NS()))
    for name in ("oto.tools.anthropic_batch", "oto.tools.anthropic_batch.client"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    from oto.tools.anthropic_batch.client import AnthropicBatchClient
    yield AnthropicBatchClient(api_key="k")
    for name in ("oto.tools.anthropic_batch", "oto.tools.anthropic_batch.client"):
        sys.modules.pop(name, None)


def test_la_requete_ne_porte_que_ce_que_5_6_accepte(client):
    """Ni température, ni `tool_choice`, ni tour assistant final : refusés en 400."""
    (req,) = client.prepare_requests([{"id": "1"}], system_prompt="s")
    assert set(req["params"]) == {"model", "max_tokens", "messages", "system"}
    assert req["params"]["model"] == "claude-sonnet-5-6"
    assert req["params"]["max_tokens"] == 4096
    assert [m["role"] for m in req["params"]["messages"]] == ["user"]


def _results(client, stop_reason, *content):
    message = NS(stop_reason=stop_reason, content=list(content))
    result = NS(custom_id="1", result=NS(type="succeeded", message=message))
    client.client = NS(messages=NS(batches=NS(results=lambda _id: [result])))
    return client.download_results("b")[0]


THINKING = NS(type="thinking", thinking="", signature="s")


def test_le_texte_se_lit_par_type_apres_la_pensee(client):
    item = _results(client, "end_turn", THINKING, NS(type="text", text='{"a": 1}'))
    assert item["success"] and item["response"] == '{"a": 1}' and item["parsed"] == {"a": 1}


@pytest.mark.parametrize("stop_reason,content", [
    ("refusal", []), ("max_tokens", [THINKING]),
    ("schema_enforcement_failed", [NS(type="text", text='{"a": ')])])
def test_une_reponse_inutilisable_n_est_pas_un_succes(client, stop_reason, content):
    item = _results(client, stop_reason, *content)
    assert item["success"] is False and stop_reason in item["error"]
