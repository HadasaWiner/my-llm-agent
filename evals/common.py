"""Shared helpers for the three evals."""
from __future__ import annotations

import csv
import json
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from agent.config import Settings, get_settings
from agent.graph import build_graph
from agent.llm import AgentError, LLMClient
from agent.nodes import Nodes
from agent.pricing import PriceBook
from agent.tools import KNOWN_COMPANIES, SnapshotSource, SourceError, make_source

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"
SNAPSHOT = ROOT / "data" / "news_snapshot.json"
SNAPSHOT_TICKERS = ["NVDA", "MSFT", "AAPL"]

# "openrouter/free" picks any free model that is available; the CSV lists which models answered.
# compare_models.py uses fixed ids instead.
FREE_MODEL = "openrouter/free"
PAID_MODEL = "deepseek/deepseek-v4.1-flash-1214"


def setup() -> tuple[Settings, PriceBook]:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    import truststore
    truststore.inject_into_ssl()
    settings = get_settings()
    if not settings.api_key:
        sys.exit("OPENROUTER_API_KEY is missing. Fill it in .env and run again. No results were written.")
    return settings, PriceBook(settings.base_url)


def snapshot(settings: Settings, refresh: bool = False) -> SnapshotSource:
    """Real news saved once, so that every model gets identical input."""
    if refresh or not SNAPSHOT.exists():
        source = make_source(settings)
        items = {}
        for ticker in SNAPSHOT_TICKERS:
            company = {"ticker": ticker, "company": KNOWN_COMPANIES[ticker.lower()][1]}
            try:
                items[ticker] = source.fetch(company, 18)
            except SourceError as error:
                sys.exit(f"Could not fetch news for the snapshot ({ticker}: {error}). No results were written.")
            if not items[ticker]:
                sys.exit(f"The news source returned nothing for {ticker}. No results were written.")
        SNAPSHOT.parent.mkdir(exist_ok=True)
        SNAPSHOT.write_text(json.dumps(
            {"source": source.name, "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "items": items},
            ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"Saved a news snapshot: {SNAPSHOT}")
    return SnapshotSource(SNAPSHOT)


def run_agent(settings: Settings, prices: PriceBook, model: str, question: str, source) -> dict:
    """Run the full graph without the save step. Failures are reported, never hidden."""
    llm = LLMClient(settings, model=model, prices=prices, allow_fallback=False)
    llm.notify = lambda text: print(f"  [WARN] {text}")
    graph = build_graph(Nodes(llm, source, settings.reports_dir), log=lambda text: print(f"    {text}", flush=True), with_save=False)
    state: dict = {}
    status = ""
    started = time.perf_counter()
    try:
        state = graph.invoke({"question": question}, {
            "configurable": {"thread_id": str(uuid.uuid4())}, "run_name": "eval", "tags": ["eval", model]})
        status = "needs_clarification" if state.get("__interrupt__") else state.get("status", "")
    except AgentError as error:
        status = f"error:{error.key} ({error})"
    return {"state": state, "status": status, "seconds": round(time.perf_counter() - started, 2), "usage": llm.records}


def answered_by(usage: list[dict]) -> str:
    return ", ".join(sorted({u["model"] for u in usage}))


def cost(value: float | None) -> str:
    return "" if value is None else f"{value:.8f}"


def write_csv(name: str, rows: list[dict]) -> Path | None:
    if not rows:
        print("Stopped before any result. No file was written.")
        return None
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"{name}_{datetime.now():%Y%m%d_%H%M%S}.csv"
    with path.open("w", newline="", encoding="utf-8-sig") as handle:  # BOM: Excel shows Hebrew correctly
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"\nResults: {path}")
    return path
