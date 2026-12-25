"""Interactive command line. Run: python -m agent.cli  (or agent.exe)"""
from __future__ import annotations

import argparse
import logging
import shutil
import sys
import textwrap
import traceback
import uuid
from datetime import datetime
from pathlib import Path

import httpx
from langgraph.types import Command

from . import __version__
from .config import Settings, get_settings
from .graph import build_graph
from .llm import AgentError, LLMClient
from .messages import HELP, TEXT, detect_language, t
from .nodes import Nodes
from .pricing import PriceBook, money, totals
from .tools import SourceError, WatchlistError, find_path, make_source, read_watchlist, write_new_file

YES = {"y", "yes", "כן", "י"}
NO = {"n", "no", "לא", "ל"}


class CLI:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.language = "he"
        self.rtl = False
        self.last: tuple[str, list[str]] | None = None
        self.history: list[dict] = []
        self.prices = PriceBook(settings.base_url)

    # --- output -----------------------------------------------------------
    def out(self, text: str = "") -> None:
        if self.rtl:
            from bidi import get_display
            width = max(40, shutil.get_terminal_size((100, 30)).columns - 1)
            lines = []
            for line in text.splitlines() or [""]:
                parts = [line] if "://" in line else textwrap.wrap(line, width) or [""]
                lines += [get_display(part) for part in parts]
            text = "\n".join(lines)
        print(text, flush=True)

    def say(self, key: str, **values: object) -> None:
        self.out(t(self.language, key, **values))

    def log(self, text: str) -> None:
        self.out(f"[INFO] {text}")

    def ask(self, prompt: str) -> str:
        self.out(prompt.rstrip())
        return input("> ").strip()

    def error(self, key: str) -> None:
        self.out(f"[ERROR] {t(self.language, key if key in TEXT['he'] else 'unexpected')}")

    # --- one task ---------------------------------------------------------
    def run_task(self, question: str, watchlist: list[str] | None = None) -> None:
        self.last = (question, watchlist or [])
        entry = {"time": datetime.now().strftime("%Y-%m-%d %H:%M"), "question": question, "result": "", "cost": ""}
        self.history.append(entry)
        llm: LLMClient | None = None
        try:
            llm = LLMClient(self.settings, prices=self.prices)
            llm.notify = lambda text: self.out(f"[WARN] {text}")
            nodes = Nodes(llm, make_source(self.settings), self.settings.reports_dir)
            graph = build_graph(nodes, self.log)
            config = {"configurable": {"thread_id": str(uuid.uuid4())}, "run_name": "stock-news-agent",
                      "metadata": {"model": llm.model, "version": __version__}}
            state = graph.invoke({"question": question, "watchlist": watchlist or [], "language": self.language}, config)
            while state.get("__interrupt__"):
                answer = self._answer(state["__interrupt__"][0].value)
                state = graph.invoke(Command(resume=answer), config)
            self._finish(state, entry)
        except AgentError as error:
            self._debug()
            entry["result"] = t(self.language, error.key)
            self.error(error.key)
        except SourceError:
            self._debug()
            entry["result"] = t(self.language, "source_error")
            self.error("source_error")
        except (KeyboardInterrupt, EOFError):
            entry["result"] = t(self.language, "cancelled")
            self.out()
            self.say("cancelled")
        except Exception:  # the user never sees a stack trace
            self._debug()
            entry["result"] = t(self.language, "unexpected")
            self.error("unexpected")
        finally:
            if llm:
                entry["cost"] = self._usage(llm.records)

    def _answer(self, request: dict) -> str | bool:
        if request["type"] == "clarify":
            return self.ask(request["question"])
        self.out("\n" + request["report"])
        reply = self.ask(t(self.language, "save_q", path=request["path"])).lower()
        while reply not in YES | NO:
            reply = self.ask(t(self.language, "yes_no")).lower()
        return reply in YES

    def _finish(self, state: dict, entry: dict) -> None:
        if state.get("report"):
            entry["result"] = state["draft"]["summary"]
        if state.get("message"):
            entry["result"] = entry["result"] or state["message"]
            self.out(state["message"])
        elif state.get("saved_path"):
            entry["result"] += f"\n{t(self.language, 'saved', path=state['saved_path'])}"
            self.say("saved", path=state["saved_path"])
        elif state.get("report"):
            self.say("not_saved")

    def _usage(self, records: list[dict]) -> str:
        total = totals(records)
        line = t(self.language, "usage", tokens_in=total["tokens_in"], tokens_out=total["tokens_out"],
                 calls=total["calls"], actual=money(total["actual_cost"]), theory=money(total["theoretical_cost"]))
        self.out(line)
        return line

    def _debug(self) -> None:
        if self.settings.debug:
            traceback.print_exc()

    # --- commands ---------------------------------------------------------
    def check(self) -> bool:
        ok = True
        s = self.settings
        self.out(f"Model: {s.model}" + (f" (fallback: {s.fallback_model})" if s.fallback_model else ""))
        if not s.api_key:
            ok = False
            self.out("OpenRouter: FAILED")
            self.error("no_key")
        else:
            try:
                headers = {"Authorization": f"Bearer {s.api_key}"}
                code = httpx.get(f"{s.base_url.rstrip('/')}/key", headers=headers, timeout=20).status_code
                ok = code == 200
                self.out(f"OpenRouter: {'OK' if ok else f'FAILED (HTTP {code})'}")
                if code == 401:
                    self.error("llm_auth")
            except httpx.HTTPError:
                ok = False
                self.out("OpenRouter: FAILED")
                self.error("llm_connection")
        try:
            source = make_source(s)
            for one in getattr(source, "sources", [source]):
                try:
                    count = len(one.fetch({"company": "NVIDIA", "ticker": "NVDA"}, 18))
                    self.out(f"{one.name}: OK, {count} items for NVDA")
                except SourceError as error:
                    self.out(f"{one.name}: FAILED ({error})")
        except SourceError as error:
            self.out(f"News source: FAILED ({error})")
        self.out(f"LangSmith tracing: {'on' if s.tracing else 'off (no LANGSMITH_API_KEY)'}")
        return ok

    def export(self, target: str) -> None:
        if not self.history:
            self.say("nothing_export")
            return
        path = Path(target.strip("\"'") or f"conversation_{datetime.now():%Y%m%d_%H%M%S}.txt").expanduser()
        if path.suffix.lower() != ".txt":
            path = path.with_name(path.name + ".txt")
        blocks = [f"[{h['time']}] > {h['question']}\n{h['result']}\n{h['cost']}" for h in self.history]
        try:
            saved = write_new_file(path, "Stock News Monitor Agent\n\n" + "\n\n".join(blocks) + "\n")
            self.say("exported", path=saved)
        except OSError:  # includes a file that already exists
            self.error("save_failed")

    def handle(self, line: str) -> bool:
        """Handle one input line. Returns False to quit."""
        command, _, rest = line.partition(" ")
        command = command.lower()
        if line.lower() in {"exit", "quit", "יציאה"}:
            return False
        if line.lower() in {"help", "?", "עזרה"}:
            self.out(HELP["he" if line == "עזרה" else self.language])
        elif line.lower() == "check":
            self.check()
        elif line.lower() in {"rtl on", "rtl off"}:
            self.rtl = rest.lower() == "on"
        elif command == "export":
            self.export(rest.strip())
        elif line.lower() in {"recheck", "בדוק שוב", "תבדוק שוב"}:
            if self.last:
                self.language = detect_language(self.last[0])
                self.run_task(*self.last)
            else:
                self.say("nothing_recheck")
        else:
            self.question(line)
        return True

    def question(self, line: str) -> None:
        found = find_path(line)
        names: list[str] = []
        rest = line.replace(found[0], "").strip(" \"'") if found else line
        if rest:
            self.language = detect_language(rest)
        previous = self.last
        if found:
            try:
                names, skipped = read_watchlist(found[1])
            except WatchlistError as error:
                self.out(f"[ERROR] {t(self.language, error.key, path=found[1])}")
                return
            self.say("file_loaded", names=", ".join(names))
            if skipped:
                self.say("file_skipped", n=skipped)
            if not rest:
                line = t(self.language, "file_question", names=", ".join(names))
        self.run_task(line, names)
        # A complaint or refusal is not something to run again: keep the last real question.
        if self.history[-1]["result"] in {t(self.language, k) for k in ("complaint", "refuse_other", "refuse_advice")}:
            self.last = previous

    def loop(self) -> None:
        self.out(f"Stock News Monitor Agent {__version__} | {self.settings.model} | "
                 f"LangSmith: {'on' if self.settings.tracing else 'off'}")
        self.out("סוכן ניטור חדשות מניות. כתבו שאלה, או help למדריך.")
        if not self.settings.api_key:
            self.error("no_key")
        while True:
            try:
                line = input("\n> ").strip().strip("\ufeff\u200e\u200f")
            except (EOFError, KeyboardInterrupt):
                self.out()
                break
            if line and not self.handle(line):
                break
        self.say("bye")


def _prepare_console() -> None:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    # Use the operating system's certificates, so that filtered networks (e.g. NetFree) work.
    import truststore
    truststore.inject_into_ssl()
    for name in ("langsmith", "httpx", "openai", "langchain", "langgraph"):
        logging.getLogger(name).setLevel(logging.CRITICAL)


def main() -> int:
    _prepare_console()
    parser = argparse.ArgumentParser(prog="agent", description="Stock News Monitor Agent")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--check", action="store_true", help="test the connections and exit")
    args = parser.parse_args()
    cli = CLI(get_settings())
    if args.check:
        return 0 if cli.check() else 1
    cli.loop()
    if cli.settings.tracing:
        from langchain_core.tracers.langchain import wait_for_all_tracers
        wait_for_all_tracers()
    return 0


if __name__ == "__main__":
    sys.exit(main())
