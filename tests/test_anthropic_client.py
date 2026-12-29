"""Client Anthropic Admin : la clé `x-api-key` ne suit jamais une redirection.

Aucun réseau : le transport est doublé."""
from __future__ import annotations

import pytest

from oto.tools.anthropic import client as mod

class _Redirige:
    """Une 3xx vers un autre hôte, dont le `Location` garde la clé en query."""
    status_code = 302
    headers = {"Location": "https://ailleurs.test/v1/x?api_key=SECRET#f"}
    content = b""
    text = ""
    ok = False

    def json(self):
        return {}

    def raise_for_status(self):
        return None


def test_une_redirection_est_refusee_jamais_suivie(monkeypatch):
    """La clé part dans un en-tête maison que `requests` ne retire pas sur un changement
    d'hôte : une 3xx est refusée (`RedirectRefused`), jamais suivie ni retentée, et
    sa cible est réduite à schéma, hôte et chemin — jamais sa query."""
    from oto.tools.http.client import RedirectRefused
    vus = []

    def fake(url, **kw):
        vus.append(kw)
        return _Redirige()

    c = mod.AnthropicAdminClient(api_key="k")
    monkeypatch.setattr(mod.requests, "get", fake)
    with pytest.raises(RedirectRefused) as e:
        c._get("/v1/organizations/usage_report/messages")
    assert vus[0]["allow_redirects"] is False
    assert e.value.location == "https://ailleurs.test/v1/x"
    assert "SECRET" not in str(e.value)
    assert len(vus) == 1


@pytest.mark.parametrize("model,cost", [
    ("claude-opus-5-6", 24.0), ("claude-sonnet-5-6", 12.0), ("claude-haiku-5-5", 0.60),
    ("claude-sonnet-5", 12.0), ("claude-opus-4-6", 30.0), ("claude-haiku-4-5-20251001", 6.0),
    ("claude-sonnet-4-20250514", 18.0), ("claude-3-opus-20240229", 90.0),
    ("claude-mythos-5-2", 48.0), ("claude-mythos-5-1", 60.0), ("claude-mythos-5", 60.0),
    ("claude-mythos-preview", 150.0), ("claude-3-7-sonnet-20250219", 18.0),
    ("claude-3-7-sonnet-latest", 18.0), ("claude-3-5-sonnet-latest", 18.0),
    ("claude-3-5-haiku-latest", 4.80), ("claude-3-opus-latest", 90.0),
    ("claude-opus-4-0", 90.0), ("claude-sonnet-4-0", 18.0)])
def test_tarif_d_un_million_de_jetons_dans_chaque_sens(model, cost):
    """Dernier modèle, ancien, daté ou alias."""
    assert mod._estimate_cost(model, 1_000_000, 1_000_000) == pytest.approx(cost)


@pytest.mark.parametrize("model", [
    "claude-opus-9", "claude-haiku-9-20270101", "claude-sonnet-latest", "inconnu"])
def test_un_modele_sans_tarif_leve_et_se_nomme_sans_rien_envoyer(monkeypatch, model):
    """Jamais le tarif d'un voisin : l'erreur porte l'identifiant tel que reçu."""
    monkeypatch.setattr(mod.requests, "get", lambda *a, **k: pytest.fail("requête envoyée"))
    with pytest.raises(mod.UnpricedModel, match=model) as e:
        mod.AnthropicAdminClient.estimate_cost(model, 1, 1)
    assert e.value.model == model


def _resultat(model, fenetre="0-200k", **jetons):
    """Une entrée de `results[]`, à la forme documentée du relevé d'usage."""
    return {"model": model, "context_window": fenetre, "service_tier": None,
            "uncached_input_tokens": jetons.get("entree", 0), "output_tokens": jetons.get("sortie", 0),
            "cache_read_input_tokens": jetons.get("lus", 0),
            "cache_creation": {"ephemeral_5m_input_tokens": jetons.get("ecrits_5m", 0),
                               "ephemeral_1h_input_tokens": jetons.get("ecrits_1h", 0)},
            "server_tool_use": {"web_search_requests": jetons.get("recherches", 0)}}


def _releve(monkeypatch, *jours):
    """Le client, le transport doublé : une tranche par liste de résultats."""
    c, vus = mod.AnthropicAdminClient(api_key="k"), []
    tranches = [{"starting_at": f"2026-12-0{n}T00:00:00Z", "ending_at": f"2026-12-0{n + 1}T00:00:00Z",
                 "results": r} for n, r in enumerate(jours, 1)]

    def get(path, params=None):
        vus.append((path, params))
        return {"data": tranches, "has_more": False, "next_page": None}

    monkeypatch.setattr(c, "_get", get)
    return c, vus


def test_un_releve_garde_l_usage_d_un_modele_sans_tarif_et_le_nomme(monkeypatch):
    """Son coût est `None`, jamais 0 ni celui d'un voisin ; le total ne compte que les autres."""
    c, _ = _releve(monkeypatch, [_resultat("claude-opus-5-6", entree=1_000_000),
                                 _resultat("claude-opus-9", entree=1_000_000)])
    jours, jour = c.get_daily_summary(), c.get_today_cost()
    assert jours["unpriced_models"] == jour["unpriced_models"] == ["claude-opus-9"]
    assert jours["totals"]["cost_is_partial"] is jour["cost_is_partial"] is True
    assert jours["totals"]["input_tokens"] == jour["input_tokens"] == 2_000_000
    assert jours["totals"]["estimated_cost_usd"] == jour["estimated_cost_usd"] == pytest.approx(4.0)
    assert jours["by_model"]["claude-opus-9"]["estimated_cost_usd"] is None
    assert jour["by_model"]["claude-opus-9"]["cost"] is None
    assert [d["estimated_cost_usd"] for d in jours["daily"]] == [4.0, None]


def test_un_releve_lit_les_jetons_de_chaque_tranche(monkeypatch):
    """Cache compris, une tranche sans usage ne compte pas, et une ligne par jour et par modèle."""
    c, vus = _releve(monkeypatch,
                     [_resultat("claude-opus-5-6", entree=1_000_000, sortie=1_000_000, lus=1_000_000,
                                ecrits_5m=1_000_000, ecrits_1h=1_000_000)],
                     [], [_resultat("claude-opus-5-6", sortie=1_000_000)])
    jours, jour = c.get_daily_summary(), c.get_today_cost()
    assert [p["group_by[]"] for _, p in vus] == [["model", "context_window"]] * 2
    totaux = dict(jours["totals"])
    assert totaux.pop("cost_is_partial") is jour["cost_is_partial"] is False
    assert totaux.pop("estimated_cost_usd") == jour["estimated_cost_usd"] == pytest.approx(57.2)
    assert totaux == {"input_tokens": 1_000_000, "output_tokens": 2_000_000,
                      "cache_read_tokens": 1_000_000, "cache_create_tokens": 2_000_000,
                      "web_searches": 0}
    assert [(d["date"], d["model"]) for d in jours["daily"]] == [
        ("2026-12-01T00:00:00Z", "claude-opus-5-6"), ("2026-12-03T00:00:00Z", "claude-opus-5-6")]


def test_un_releve_facture_les_prompts_longs_a_leur_tarif(monkeypatch):
    c, _ = _releve(monkeypatch, [_resultat("claude-haiku-5-5", entree=1_000_000),
                                 _resultat("claude-haiku-5-5", "200k-1M", entree=1_000_000)])
    jours = c.get_daily_summary()
    assert jours["totals"]["estimated_cost_usd"] == pytest.approx(0.60)
    assert len(jours["daily"]) == 1 and jours["daily"][0]["input_tokens"] == 2_000_000


def test_un_releve_compte_les_recherches_web(monkeypatch):
    c, _ = _releve(monkeypatch, [_resultat("claude-opus-5-6", entree=1_000_000, recherches=250),
                                 _resultat("claude-opus-9", recherches=100)])
    jours = c.get_daily_summary()
    assert jours["totals"]["web_searches"] == 350
    assert jours["totals"]["estimated_cost_usd"] == pytest.approx(4.0 + 2.5)
    assert jours["by_model"]["claude-opus-9"]["estimated_cost_usd"] is None
    assert c.get_today_cost()["estimated_cost_usd"] == pytest.approx(6.5)


def test_une_reponse_sans_data_leve_au_lieu_de_valoir_zero(monkeypatch):
    c = mod.AnthropicAdminClient(api_key="k")
    monkeypatch.setattr(c, "_get", lambda path, params=None: {"has_more": False})
    with pytest.raises(KeyError):
        c.get_daily_summary()


def test_l_estimation_distingue_le_cache_d_une_heure_et_compte_les_recherches():
    cost = mod.AnthropicAdminClient.estimate_cost
    assert cost("claude-opus-5-6", 0, 0, 0, 1_000_000) == pytest.approx(5.0)
    assert cost("claude-opus-5-6", 0, 0, cache_create_1h_tokens=1_000_000) == pytest.approx(8.0)
    assert cost("claude-opus-5-6", 0, 0, web_searches=1000) == pytest.approx(10.0)


def test_un_releve_a_une_autre_forme_leve_au_lieu_de_compter_zero(monkeypatch):
    c, _ = _releve(monkeypatch, [{"model": "claude-opus-5-6", "context_window": None, "input_tokens": 5}])
    with pytest.raises(KeyError):
        c.get_daily_summary()


def test_lecture_de_cache_au_tarif_du_modele():
    assert mod._estimate_cost("claude-opus-5-6", 0, 0, 1_000_000) == pytest.approx(0.20)
    assert mod._estimate_cost("claude-sonnet-5-6", 0, 0, 1_000_000) == pytest.approx(0.10)
    assert mod._estimate_cost("claude-opus-5", 0, 0, 1_000_000) == pytest.approx(0.50)
    assert mod._estimate_cost("claude-mythos-5-2", 0, 0, 1_000_000) == pytest.approx(0.20)
    assert mod._estimate_cost("claude-mythos-5", 0, 0, 1_000_000) == pytest.approx(1.0)


def test_prompt_long_se_declare_et_ne_touche_que_haiku_5_5():
    cost = mod.AnthropicAdminClient.estimate_cost
    assert cost("claude-haiku-5-5", 1_000_000, 1_000_000, long_prompt=True) == pytest.approx(3.0)
    assert cost("claude-haiku-5-5", 0, 0, 1_000_000, long_prompt=True) == pytest.approx(0.05)
    assert cost("claude-opus-5-6", 1_000_000, 0, long_prompt=True) == pytest.approx(4.0)
