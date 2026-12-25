"""Cost of common tasks, per step and in total, for a free and a paid model.

Run: python -m evals.cost_eval [--models free paid] [--refresh-news]
"""
from __future__ import annotations

import argparse

from agent.pricing import is_free, totals

from .common import FREE_MODEL, PAID_MODEL, answered_by, cost, run_agent, setup, snapshot, write_csv

TASKS = {
    "single_stock_he": "מה חדש ב-NVDA?",
    "two_stocks_he": "מה חדש ב-NVDA וב-MSFT?",
    "single_stock_en": "Any news on Apple?",
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", nargs="+", default=[FREE_MODEL, PAID_MODEL])
    parser.add_argument("--refresh-news", action="store_true")
    args = parser.parse_args()
    if all(is_free(m) for m in args.models):
        parser.error("at least one paid model is required")
    settings, prices = setup()
    source = snapshot(settings, args.refresh_news)

    rows = []
    name = "cost_eval"
    try:
        for model in args.models:
            for task, question in TASKS.items():
                print(f"Running {task} on {model} ...")
                result = run_agent(settings, prices, model, question, source)
                steps = list(dict.fromkeys(u["node"] for u in result["usage"]))
                for step in [*steps, "TOTAL"]:
                    records = [u for u in result["usage"] if step in ("TOTAL", u["node"])]
                    total = totals(records)
                    rows.append({
                        "model": model, "tier": "free" if is_free(model) else "paid", "task": task, "step": step,
                        "answered_by": answered_by(records),
                        "calls": total["calls"], "tokens_in": total["tokens_in"], "tokens_out": total["tokens_out"],
                        "seconds": round(sum(u["seconds"] for u in records), 2),
                        "actual_cost_usd": cost(total["actual_cost"]),
                        "theoretical_cost_usd": cost(total["theoretical_cost"]),
                        "priced_by": ", ".join(sorted({u["priced_by"] for u in records})),
                        "price_source": prices.source, "status": result["status"],
                    })
                last = rows[-1]
                print(f"  {last['status']} | actual ${last['actual_cost_usd']} | theoretical ${last['theoretical_cost_usd']}")
    except KeyboardInterrupt:
        print("\nStopped. Keeping the finished results in a file marked partial.")
        name += "_PARTIAL"
    write_csv(name, rows)


if __name__ == "__main__":
    main()
