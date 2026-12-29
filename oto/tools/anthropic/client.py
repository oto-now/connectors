"""
Anthropic Admin API client for usage and cost tracking.

Requires: requests

Authentication:
    ANTHROPIC_ADMIN_API_KEY: Admin API key (sk-ant-admin-...) from
    https://console.anthropic.com/settings/admin-keys
"""

import re
from datetime import datetime, timedelta, timezone
from typing import Optional, List, Dict, Any

import requests

from ..common.credentials import require
from ..common.errors import raise_for_upstream
from ..http.client import refuse_redirect

# Tarif par million de jetons (USD), relevé le 22/12/2026 sur
# https://platform.claude.com/docs/en/about-claude/pricing. Clé = identifiant SANS date
# (`_get_model_pricing` la retire). Les modèles retirés restent : ils chiffrent l'usage passé ;
# ceux que la page ne porte plus (3.x, Mythos Preview) ont le tarif de leur annonce sur
# https://www.anthropic.com. Un modèle sans tarif publié n'entre pas : il lève `UnpricedModel`.
# `cache_read` : multiplicateur propre au modèle (défaut `CACHE_READ_MULTIPLIER`).
# `long_prompt` : tarif d'UNE requête dont le prompt, cache compris, dépasse 100 000 jetons.
MODEL_PRICING = {
    "claude-fable-5-2":   {"input": 8.0,   "output": 40.0, "cache_read": 0.025},
    "claude-fable-5-1":   {"input": 10.0,  "output": 50.0, "cache_read": 0.025},
    "claude-fable-5":     {"input": 10.0,  "output": 50.0},
    "claude-mythos-5-2":  {"input": 8.0,   "output": 40.0, "cache_read": 0.025},
    "claude-mythos-5-1":  {"input": 10.0,  "output": 50.0, "cache_read": 0.025},
    "claude-mythos-5":    {"input": 10.0,  "output": 50.0},
    "claude-mythos-preview": {"input": 25.0, "output": 125.0},
    "claude-opus-5-6":    {"input": 4.0,   "output": 20.0, "cache_read": 0.05},
    "claude-opus-5-5":    {"input": 4.0,   "output": 20.0, "cache_read": 0.05},
    "claude-opus-5":      {"input": 5.0,   "output": 25.0},
    "claude-opus-4-8":    {"input": 5.0,   "output": 25.0},
    "claude-opus-4-7":    {"input": 5.0,   "output": 25.0},
    "claude-opus-4-6":    {"input": 5.0,   "output": 25.0},
    "claude-opus-4-5":    {"input": 5.0,   "output": 25.0},
    "claude-opus-4-1":    {"input": 15.0,  "output": 75.0},
    "claude-opus-4":      {"input": 15.0,  "output": 75.0},
    "claude-3-opus":      {"input": 15.0,  "output": 75.0},
    "claude-sonnet-5-6":  {"input": 2.0,   "output": 10.0, "cache_read": 0.05},
    "claude-sonnet-5-5":  {"input": 2.0,   "output": 10.0, "cache_read": 0.05},
    "claude-sonnet-5":    {"input": 2.0,   "output": 10.0},
    "claude-sonnet-4-6":  {"input": 3.0,   "output": 15.0},
    "claude-sonnet-4-5":  {"input": 3.0,   "output": 15.0},
    "claude-sonnet-4":    {"input": 3.0,   "output": 15.0},
    "claude-3-7-sonnet":  {"input": 3.0,   "output": 15.0},
    "claude-3-5-sonnet":  {"input": 3.0,   "output": 15.0},
    "claude-3-sonnet":    {"input": 3.0,   "output": 15.0},
    "claude-haiku-5-5":   {"input": 0.10,  "output": 0.50,
                           "long_prompt": {"input": 0.50, "output": 2.50}},
    "claude-haiku-4-5":   {"input": 1.0,   "output": 5.0},
    "claude-3-5-haiku":   {"input": 0.80,  "output": 4.0},
    "claude-3-haiku":     {"input": 0.25,  "output": 1.25},
}

# Alias d'API sans date → clé de la table. Liste fermée : un `-latest` inconnu n'est pas deviné.
# Les deux versions datées de Sonnet 3.5 ont le même tarif, l'alias n'a donc pas à en choisir une.
MODEL_ALIASES = {
    "claude-3-7-sonnet-latest": "claude-3-7-sonnet",
    "claude-3-5-sonnet-latest": "claude-3-5-sonnet",
    "claude-3-5-haiku-latest":  "claude-3-5-haiku",
    "claude-3-opus-latest":     "claude-3-opus",
    "claude-opus-4-0":          "claude-opus-4",
    "claude-sonnet-4-0":        "claude-sonnet-4",
}

# Cache : écriture = 1,25x l'entrée (5 min) ou 2x (1 h) ; lecture = 0,1x, sauf `cache_read` du modèle.
CACHE_WRITE_MULTIPLIER = 1.25
CACHE_WRITE_1H_MULTIPLIER = 2.0
CACHE_READ_MULTIPLIER = 0.10

# Une recherche web, en plus des jetons qu'elle apporte ; la lecture d'une page n'a pas de prix propre.
WEB_SEARCH_PRICE = 0.01


#: `context_window` d'un relevé : requêtes au-dessus du seuil de prompt long de leur modèle.
LONG_CONTEXT = "200k-1M"


class UnpricedModel(ValueError):
    """No known price for this model: its cost cannot be estimated. `model` is the id as given."""

    def __init__(self, model: str):
        self.model = model
        super().__init__(f"no known price for model {model!r}: its cost cannot be estimated")


def _get_model_pricing(model: str) -> dict:
    """Le tarif d'un modèle, par identifiant (daté ou non) ou alias. Lève `UnpricedModel` sinon :
    le tarif d'un modèle voisin serait faux sans que rien ne le dise."""
    name = model.lower()
    name = MODEL_ALIASES.get(name) or re.sub(r"-\d{8}$", "", name)
    if name not in MODEL_PRICING:
        raise UnpricedModel(model)
    return MODEL_PRICING[name]


def _estimate_cost(model: str, input_tokens: int, output_tokens: int,
                   cache_read_tokens: int = 0, cache_create_tokens: int = 0,
                   long_prompt: bool = False, cache_create_1h_tokens: int = 0) -> float:
    """Coût estimé en USD. `long_prompt` se DÉCLARE, il ne se déduit pas des jetons : le
    seuil porte sur une requête, et ces comptes en agrègent souvent beaucoup."""
    p = _get_model_pricing(model)
    rates = p.get("long_prompt", p) if long_prompt else p
    input_price = rates["input"]
    output_price = rates["output"]

    cost = (
        input_tokens * input_price
        + output_tokens * output_price
        + cache_read_tokens * input_price * p.get("cache_read", CACHE_READ_MULTIPLIER)
        + cache_create_tokens * input_price * CACHE_WRITE_MULTIPLIER
        + cache_create_1h_tokens * input_price * CACHE_WRITE_1H_MULTIPLIER
    ) / 1_000_000
    return cost


def _usage_rows(buckets: list) -> List[Dict[str, Any]]:
    """Une ligne par tranche et par modèle d'un relevé groupé par `model` et `context_window`.

    Les jetons sont dans `results[]` de chaque tranche ; une tranche sans usage a une liste vide.
    `context_window` « 200k-1M » veut dire : au-dessus du seuil de prompt long du modèle, quel
    qu'il soit. `cost` est `None` si le modèle n'a pas de tarif : un seul modèle inconnu ne rend
    pas illisible l'usage des autres. Un champ de jetons absent lève, il ne vaut pas zéro."""
    rows: Dict[tuple, Dict[str, Any]] = {}
    for bucket in buckets:
        for result in bucket["results"]:
            model = result["model"]
            row = rows.setdefault((bucket["starting_at"], model), {
                "date": bucket["starting_at"], "model": model, "input_tokens": 0,
                "output_tokens": 0, "cache_read_tokens": 0, "cache_create_tokens": 0,
                "web_searches": 0, "cost": 0.0})
            inp, out = result["uncached_input_tokens"], result["output_tokens"]
            read, created = result["cache_read_input_tokens"], result["cache_creation"]
            write_5m = created["ephemeral_5m_input_tokens"]
            write_1h = created["ephemeral_1h_input_tokens"]
            row["input_tokens"] += inp
            row["output_tokens"] += out
            row["cache_read_tokens"] += read
            row["cache_create_tokens"] += write_5m + write_1h
            searches = result["server_tool_use"]["web_search_requests"]
            row["web_searches"] += searches
            try:
                row["cost"] += searches * WEB_SEARCH_PRICE + _estimate_cost(
                    model, inp, out, read, write_5m, cache_create_1h_tokens=write_1h,
                    long_prompt=result["context_window"] == LONG_CONTEXT)
            except UnpricedModel:
                row["cost"] = None
    return list(rows.values())


class AnthropicAdminClient:
    """
    Anthropic Admin API client for usage and cost tracking.

    Provides access to:
    - Token usage reports (by model, workspace, API key)
    - Cost reports (daily, by workspace)
    - Local cost estimation from token counts
    """

    BASE_URL = "https://api.anthropic.com/v1/organizations"

    def __init__(self, api_key: str = None):
        """
        Initialize client.

        Args:
            api_key: Admin API key (sk-ant-admin-...).
        """
        self.api_key = require(api_key, "ANTHROPIC_ADMIN_API_KEY")

    def _headers(self) -> dict:
        return {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }

    def _get(self, path: str, params: dict = None) -> dict:
        """Make a GET request with pagination support."""
        resp = requests.get(
            f"{self.BASE_URL}{path}",
            headers=self._headers(),
            params=params,
            timeout=30,
            allow_redirects=False,
        )
        refuse_redirect(resp)
        raise_for_upstream(resp, service="anthropic")
        return resp.json()

    def _get_all(self, path: str, params: dict = None) -> list:
        """Paginate through all results, merging data arrays."""
        params = dict(params or {})
        all_data = []
        while True:
            result = self._get(path, params)
            all_data.extend(result["data"])  # une autre forme lève, elle ne vaut pas zéro
            if not result.get("has_more"):
                break
            params["page"] = result["next_page"]
        return all_data

    # ── Usage API ──────────────────────────────────────────────

    def get_usage(
        self,
        starting_at: str = None,
        ending_at: str = None,
        bucket_width: str = "1d",
        group_by: List[str] = None,
        models: List[str] = None,
        api_key_ids: List[str] = None,
        workspace_ids: List[str] = None,
        limit: int = None,
    ) -> list:
        """
        Get token usage report.

        Args:
            starting_at: Start time ISO8601 (default: 7 days ago)
            ending_at: End time ISO8601 (default: now)
            bucket_width: Aggregation: '1m', '1h', or '1d'
            group_by: Dimensions to group by: 'model', 'api_key_id',
                      'workspace_id', 'service_tier', 'context_window', 'inference_geo'
            models: Filter to specific models
            api_key_ids: Filter to specific API keys
            workspace_ids: Filter to specific workspaces
            limit: Max buckets to return

        Returns:
            List of usage data buckets
        """
        now = datetime.now(timezone.utc)
        if not starting_at:
            starting_at = (now - timedelta(days=7)).strftime("%Y-%m-%dT00:00:00Z")
        if not ending_at:
            ending_at = now.strftime("%Y-%m-%dT%H:%M:%SZ")

        params = {
            "starting_at": starting_at,
            "ending_at": ending_at,
            "bucket_width": bucket_width,
        }
        if group_by:
            for g in group_by:
                params.setdefault("group_by[]", []).append(g)
        if models:
            for m in models:
                params.setdefault("models[]", []).append(m)
        if api_key_ids:
            for k in api_key_ids:
                params.setdefault("api_key_ids[]", []).append(k)
        if workspace_ids:
            for w in workspace_ids:
                params.setdefault("workspace_ids[]", []).append(w)
        if limit:
            params["limit"] = limit

        return self._get_all("/usage_report/messages", params)

    # ── Cost API ───────────────────────────────────────────────

    def get_costs(
        self,
        starting_at: str = None,
        ending_at: str = None,
        group_by: List[str] = None,
        workspace_ids: List[str] = None,
    ) -> list:
        """
        Get cost report (daily granularity, USD).

        Args:
            starting_at: Start time ISO8601 (default: 30 days ago)
            ending_at: End time ISO8601 (default: now)
            group_by: Dimensions: 'workspace_id', 'description'
            workspace_ids: Filter to specific workspaces

        Returns:
            List of cost data buckets
        """
        now = datetime.now(timezone.utc)
        if not starting_at:
            starting_at = (now - timedelta(days=30)).strftime("%Y-%m-%dT00:00:00Z")
        if not ending_at:
            ending_at = now.strftime("%Y-%m-%dT%H:%M:%SZ")

        params = {
            "starting_at": starting_at,
            "ending_at": ending_at,
        }
        if group_by:
            for g in group_by:
                params.setdefault("group_by[]", []).append(g)
        if workspace_ids:
            for w in workspace_ids:
                params.setdefault("workspace_ids[]", []).append(w)

        return self._get_all("/cost_report", params)

    # ── Convenience methods ────────────────────────────────────

    def get_daily_summary(self, days: int = 7) -> Dict[str, Any]:
        """
        Get a daily summary with usage and estimated costs by model.

        Costs use the list prices, long prompts of Claude Haiku 5.5, one-hour cache writes and
        web searches included; batch, priority, fast mode and regional rates are not applied.
        The API returns a day once it is over (UTC): today is not in it.

        A model without a known price keeps its tokens, has a cost of None, is left out of
        the total cost and is named in 'unpriced_models'; 'cost_is_partial', beside the total,
        is then true.

        Args:
            days: Number of days to look back

        Returns:
            Dict with daily breakdown and totals
        """
        now = datetime.now(timezone.utc)
        starting_at = (now - timedelta(days=days)).strftime("%Y-%m-%dT00:00:00Z")
        ending_at = now.strftime("%Y-%m-%dT%H:%M:%SZ")

        data = self.get_usage(
            starting_at=starting_at,
            ending_at=ending_at,
            bucket_width="1d",
            group_by=["model", "context_window"],
        )

        totals = {
            "input_tokens": 0,
            "output_tokens": 0,
            "cache_read_tokens": 0,
            "cache_create_tokens": 0,
            "web_searches": 0,
            "estimated_cost_usd": 0.0,
        }
        by_model = {}
        daily = []

        for row in _usage_rows(data):
            model, inp, out, cost = row["model"], row["input_tokens"], row["output_tokens"], row["cost"]
            cache_read, cache_create = row["cache_read_tokens"], row["cache_create_tokens"]

            totals["input_tokens"] += inp
            totals["output_tokens"] += out
            totals["cache_read_tokens"] += cache_read
            totals["cache_create_tokens"] += cache_create
            totals["web_searches"] += row["web_searches"]
            totals["estimated_cost_usd"] += cost or 0.0

            by_model.setdefault(model, {
                "input_tokens": 0, "output_tokens": 0,
                "estimated_cost_usd": None if cost is None else 0.0,
            })
            by_model[model]["input_tokens"] += inp
            by_model[model]["output_tokens"] += out
            if cost is not None:
                by_model[model]["estimated_cost_usd"] += cost

            daily.append({
                "date": row["date"],
                "model": model,
                "input_tokens": inp,
                "output_tokens": out,
                "cache_read_tokens": cache_read,
                "cache_create_tokens": cache_create,
                "web_searches": row["web_searches"],
                "estimated_cost_usd": None if cost is None else round(cost, 6),
            })

        unpriced = sorted(k for k, m in by_model.items() if m["estimated_cost_usd"] is None)
        totals["estimated_cost_usd"] = round(totals["estimated_cost_usd"], 4)
        totals["cost_is_partial"] = bool(unpriced)
        for m in by_model.values():
            if m["estimated_cost_usd"] is not None:
                m["estimated_cost_usd"] = round(m["estimated_cost_usd"], 4)

        return {
            "period": {"start": starting_at, "end": ending_at, "days": days},
            "totals": totals,
            "by_model": by_model,
            "unpriced_models": unpriced,
            "daily": daily,
        }

    def get_today_cost(self) -> Dict[str, Any]:
        """Get today's usage and estimated cost. A model without a known price has a cost of
        None, is left out of the total cost and is named in 'unpriced_models'; 'cost_is_partial'
        is then true. The API returns an hour once it is over: the current one is not in it."""
        now = datetime.now(timezone.utc)
        starting_at = now.strftime("%Y-%m-%dT00:00:00Z")
        ending_at = now.strftime("%Y-%m-%dT%H:%M:%SZ")

        data = self.get_usage(
            starting_at=starting_at,
            ending_at=ending_at,
            bucket_width="1h",
            group_by=["model", "context_window"],
        )

        total_cost = 0.0
        total_input = 0
        total_output = 0
        by_model = {}

        for row in _usage_rows(data):
            model, inp, out, cost = row["model"], row["input_tokens"], row["output_tokens"], row["cost"]

            total_cost += cost or 0.0
            total_input += inp
            total_output += out

            by_model.setdefault(model, {"input_tokens": 0, "output_tokens": 0,
                                        "cost": None if cost is None else 0.0})
            by_model[model]["input_tokens"] += inp
            by_model[model]["output_tokens"] += out
            if cost is not None:
                by_model[model]["cost"] += cost

        for m in by_model.values():
            if m["cost"] is not None:
                m["cost"] = round(m["cost"], 4)

        unpriced = sorted(k for k, m in by_model.items() if m["cost"] is None)
        return {
            "date": now.strftime("%Y-%m-%d"),
            "input_tokens": total_input,
            "output_tokens": total_output,
            "estimated_cost_usd": round(total_cost, 4),
            "cost_is_partial": bool(unpriced),
            "by_model": by_model,
            "unpriced_models": unpriced,
        }

    @staticmethod
    def estimate_cost(model: str, input_tokens: int, output_tokens: int,
                      cache_read_tokens: int = 0, cache_create_tokens: int = 0,
                      long_prompt: bool = False, cache_create_1h_tokens: int = 0,
                      web_searches: int = 0) -> float:
        """
        Estimate cost in USD for given token counts (no API call needed).

        Args:
            model: Model name (e.g. 'claude-sonnet-5-6')
            input_tokens: Number of input tokens
            output_tokens: Number of output tokens
            cache_read_tokens: Cached input tokens read
            cache_create_tokens: Tokens written to the five-minute cache
            long_prompt: True if these are the tokens of requests whose prompt exceeded
                100,000 tokens each (Claude Haiku 5.5 costs more above that)
            cache_create_1h_tokens: Tokens written to the one-hour cache, which costs more
            web_searches: Number of web searches

        Returns:
            Estimated cost in USD

        Raises:
            UnpricedModel: no known price for this model
        """
        return _estimate_cost(model, input_tokens, output_tokens,
                              cache_read_tokens, cache_create_tokens, long_prompt,
                              cache_create_1h_tokens) + web_searches * WEB_SEARCH_PRICE
