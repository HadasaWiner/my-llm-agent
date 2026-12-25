"""Local stand-in for the OpenRouter HTTP API. It proves wiring, not model quality.

Run alone: python tests/fake_openrouter.py 8765
"""
from __future__ import annotations

import json
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODELS = {"data": [
    {"id": "fake/paid", "pricing": {"prompt": "0.000001", "completion": "0.000002"}},
    {"id": "fake/paid:free", "pricing": {"prompt": "0", "completion": "0"}},
]}


def answer(system: str, user: str) -> dict:
    ids = list(dict.fromkeys(re.findall(r'"id": "(N\d+)"', user)))
    if "scope gate" in system:
        names = re.findall(r"\b(NVDA|MSFT|AAPL|Apple)\b", user)
        ok = bool(re.search("חדש|חדשות|news|new with|קרה", user))
        category = "news" if ok else "complaint" if "שגוי" in user else "advice_only" if "לקנות" in user else "other"
        return {"in_scope": ok, "category": category, "asks_for_advice": "לקנות" in user, "reason": "r", "tickers": names}
    if "filter news" in system:
        return {"decisions": [{"item_id": i, "relevant": i != "N3", "reason": "r"} for i in ids]}
    if "how material" in system:
        return {"ratings": [{"item_id": i, "severity": "high" if i == "N1" else "low", "category": "c", "rationale": "נימוק"} for i in ids]}
    if "write a short stock news report" in system:
        return {"summary": "תקציר בדיקה.", "summary_source_ids": ids[:1],
                "findings": [{"text": f"ממצא {n}", "source_ids": [i]} for n, i in enumerate(ids, 1)]}
    if "check a stock news report" in system:
        return {"passed": True, "score": 5, "feedback": ""}
    if "impartial judge" in system:
        return {"role_relevance": 5, "factual_accuracy": 4, "completeness": 4, "format_compliance": 5, "rationale": "fake"}
    return {"companies": []}


class Handler(BaseHTTPRequestHandler):
    mode = "ok"  # ok | cut_once | cut | slow | no_schema | bad_once | http_<code>
    seen: list[dict] = []

    def log_message(self, *args):
        pass

    def _send(self, code: int, body: dict) -> None:
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._send(200, MODELS if self.path.endswith("/models") else {"data": {}})

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        cls = type(self)
        cls.seen.append(request)
        if cls.mode.startswith("http_"):
            return self._send(int(cls.mode[5:]), {"error": {"message": "fake failure"}})
        if cls.mode == "no_schema" and "response_format" in request:
            return self._send(400, {"error": {"message": "response_format is not supported"}})
        messages = request["messages"]
        text = json.dumps(answer(messages[0]["content"], messages[1]["content"]), ensure_ascii=False)
        if cls.mode == "bad_once":
            cls.mode = "ok"
            text = "sorry, no JSON"
        elif cls.mode == "no_schema":
            text = f"Here you go:\n```json\n{text}\n```"
        usage = {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150,
                 "cost": 0 if request["model"].endswith(":free") else 0.0002}
        reason = "stop"
        if cls.mode in ("cut_once", "cut"):
            reason, text = "length", text[:5]
            cls.mode = "ok" if cls.mode == "cut_once" else "cut"
        if cls.mode == "slow":  # keeps the connection alive without ever answering
            self.send_response(200)
            self.end_headers()
            for _ in range(20):
                self.wfile.write(b" ")
                self.wfile.flush()
                time.sleep(0.2)
            return None
        self._send(200, {"id": "x", "object": "chat.completion", "created": 0, "model": request["model"], "usage": usage,
                         "choices": [{"index": 0, "finish_reason": reason, "message": {"role": "assistant", "content": text}}]})


def start(port: int = 0) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
