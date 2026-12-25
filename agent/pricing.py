"""Token prices and cost calculation.

actual cost      = what OpenRouter reports it charged (usage.cost); 0 for free models
theoretical cost = tokens x the price of the equivalent paid model
"""
from __future__ import annotations

import httpx

# Backup used only when the live price list is unreachable. USD per token,
# read from the OpenRouter models API in Oct-Dec 2026. Live prices always win.
BACKUP_PRICES: dict[str, tuple[float, float]] = {
    "openai/gpt-4o-mini": (0.15e-6, 0.60e-6),
    "z-ai/glm-5.3": (1.40e-6, 4.40e-6),
    "deepseek/deepseek-v4.1-flash-1214": (0.15e-6, 0.60e-6),
}
# Used when a free model has no paid twin on OpenRouter.
REFERENCE_MODEL = "openai/gpt-4o-mini"


def is_free(model: str) -> bool:
    return model.endswith(":free") or model == "openrouter/free"


class PriceBook:
    def __init__(self, base_url: str, live: bool = True):
        self._url = base_url.rstrip("/") + "/models"
        self._live = live
        self._prices: dict[str, tuple[float, float]] | None = None
        self.source = "backup table"

    def _load(self) -> dict[str, tuple[float, float]]:
        if self._prices is None:
            self._prices = dict(BACKUP_PRICES)
            if self._live:
                try:
                    response = httpx.get(self._url, timeout=10)
                    response.raise_for_status()
                    for row in response.json()["data"]:
                        price = row.get("pricing") or {}
                        try:
                            pair = float(price["prompt"]), float(price["completion"])
                        except (KeyError, TypeError, ValueError):
                            continue
                        if min(pair) >= 0:  # routers are listed with -1
                            self._prices[row["id"]] = pair
                    self.source = "OpenRouter models API"
                except (httpx.HTTPError, KeyError, ValueError, TypeError):
                    pass
        return self._prices

    def theoretical(self, model: str, tokens_in: int, tokens_out: int) -> tuple[float | None, str]:
        """Return (cost, model whose price was used)."""
        prices = self._load()
        priced_by = model.removesuffix(":free")
        if is_free(model) and not any(prices.get(priced_by, (0, 0))):
            priced_by = REFERENCE_MODEL
        pair = prices.get(priced_by)
        if pair is None:
            return None, "unknown"
        return tokens_in * pair[0] + tokens_out * pair[1], priced_by

    def actual(self, model: str, tokens_in: int, tokens_out: int, reported: float | None) -> float | None:
        if reported is not None:
            return float(reported)
        if is_free(model):
            return 0.0
        return self.theoretical(model, tokens_in, tokens_out)[0]


def money(value: float | None) -> str:
    return "n/a" if value is None else f"${value:.6f}"


def add(values: list[float | None]) -> float | None:
    """Sum that stays unknown when any part is unknown, instead of under-reporting."""
    return None if any(v is None for v in values) else sum(values)  # type: ignore[arg-type]


def totals(usage: list[dict]) -> dict:
    return {
        "calls": len(usage),
        "tokens_in": sum(u["tokens_in"] for u in usage),
        "tokens_out": sum(u["tokens_out"] for u in usage),
        "actual_cost": add([u["actual_cost"] for u in usage]),
        "theoretical_cost": add([u["theoretical_cost"] for u in usage]),
    }
