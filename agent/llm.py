"""OpenRouter client: structured output with retries, usage and cost records."""
from __future__ import annotations

import contextvars
import json
import threading
import time
from typing import Any, Callable, TypeVar

import openai
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, ValidationError

from .config import Settings
from .pricing import PriceBook

T = TypeVar("T", bound=BaseModel)
MAX_TRIES = 3
CALL_SECONDS = 90  # wall-clock limit for one call
MAX_TOKENS = 8000  # doubled when a model runs out of room


class _TooSlow(Exception):
    pass


def with_deadline(function: Callable[[], Any], seconds: float) -> Any:
    """Run `function` with a real time limit.

    The HTTP timeout only measures silence. A busy server that keeps the connection alive
    can hold a request open for many minutes, so the limit is enforced here.
    """
    box: dict[str, Any] = {}
    context = contextvars.copy_context()  # keeps LangSmith traces nested correctly

    def work() -> None:
        try:
            box["value"] = context.run(function)
        except BaseException as error:  # re-raised in the caller
            box["error"] = error

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    end = time.monotonic() + seconds
    while thread.is_alive():
        if time.monotonic() > end:
            raise _TooSlow
        thread.join(0.2)  # short waits, so that Ctrl+C works on Windows
    if "error" in box:
        raise box["error"]
    return box["value"]


class AgentError(Exception):
    """An expected failure. `key` selects the user-facing text in messages.py."""

    def __init__(self, key: str, detail: str = ""):
        super().__init__(detail or key)
        self.key = key


def strict_schema(model: type[BaseModel]) -> dict:
    """JSON schema in the form strict structured output requires."""
    schema = model.model_json_schema()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("type") == "object" and "properties" in node:
                node["additionalProperties"] = False
                node["required"] = list(node["properties"])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(schema)
    return schema


def parse_json(text: str, schema: type[T]) -> T:
    """Parse model text, tolerating code fences and text around the object."""
    start = text.find("{")
    if start < 0:
        raise ValueError("no JSON object in the reply")
    data, _ = json.JSONDecoder().raw_decode(text[start:])
    return schema.model_validate(data)


def _translate(error: Exception) -> AgentError:
    status = getattr(error, "status_code", None)
    if isinstance(error, openai.APITimeoutError):
        return AgentError("llm_timeout")
    if isinstance(error, openai.APIConnectionError):
        return AgentError("llm_connection")
    key = {401: "llm_auth", 402: "llm_credits", 403: "llm_forbidden", 404: "llm_model", 429: "llm_rate"}.get(status)
    return AgentError(key or "llm_failed", f"HTTP {status}" if status else type(error).__name__)


class LLMClient:
    def __init__(self, settings: Settings, model: str | None = None, prices: PriceBook | None = None,
                 allow_fallback: bool = True):
        if not settings.api_key:
            raise AgentError("no_key")
        self.settings = settings
        self.model = model or settings.model
        self.fallback = settings.fallback_model if allow_fallback else ""
        self.prices = prices or PriceBook(settings.base_url)
        self.records: list[dict] = []
        self.notify: Callable[[str], None] = lambda text: None
        self._no_schema_support: set[str] = set()

    def _chat(self, model: str, schema: type[BaseModel] | None, max_tokens: int) -> Any:
        body: dict[str, Any] = {"max_tokens": max_tokens}
        if schema is not None:
            body["provider"] = {"require_parameters": True}
        llm = ChatOpenAI(
            model=model,
            base_url=self.settings.base_url,
            api_key=self.settings.api_key,
            temperature=0,
            timeout=CALL_SECONDS,
            max_retries=2,  # waits as the server asks when a rate limit is hit
            extra_body=body,
        )
        if schema is None:
            return llm
        return llm.bind(response_format={
            "type": "json_schema",
            "json_schema": {"name": schema.__name__, "strict": True, "schema": strict_schema(schema)},
        })

    def _record(self, node: str, requested: str, used: str | None, raw: dict, seconds: float) -> None:
        tokens_in = int(raw.get("prompt_tokens") or 0)
        tokens_out = int(raw.get("completion_tokens") or 0)
        used = used or requested
        # A free request stays free even if the reply names the model without ":free".
        billing = requested if requested.endswith(":free") else used
        if requested == "openrouter/free" and not billing.endswith(":free"):
            billing += ":free"
        theoretical, priced_by = self.prices.theoretical(billing, tokens_in, tokens_out)
        self.records.append({
            "node": node, "model": used, "tokens_in": tokens_in, "tokens_out": tokens_out,
            "actual_cost": self.prices.actual(billing, tokens_in, tokens_out, raw.get("cost")),
            "theoretical_cost": theoretical, "priced_by": priced_by, "seconds": round(seconds, 2),
        })

    def structured(self, node: str, schema: type[T], system: str, user: str) -> T:
        """Call the model and return a validated `schema` instance."""
        models = [self.model] + ([self.fallback] if self.fallback and self.fallback != self.model else [])
        last: AgentError | None = None
        for position, model in enumerate(models):
            if position:
                self.notify(f"{node}: switching to {model}")
            try:
                return self._attempts(node, model, schema, system, user)
            except AgentError as error:
                last = error
                if error.key in {"llm_auth", "llm_credits", "llm_connection"}:
                    break  # another model would fail the same way
        raise last  # type: ignore[misc]

    def _attempts(self, node: str, model: str, schema: type[T], system: str, user: str) -> T:
        contract = (
            "\n\nReply with one JSON object only, no other text, matching this JSON schema:\n"
            + json.dumps(strict_schema(schema), ensure_ascii=False)
        )
        problem = ""
        max_tokens = MAX_TOKENS
        tries = 0
        while tries < MAX_TRIES:
            native = model not in self._no_schema_support
            messages = [SystemMessage(system + contract), HumanMessage(user)]
            if problem:
                messages.append(HumanMessage(f"Your previous reply was invalid ({problem}). Return only the corrected JSON."))
            started = time.perf_counter()
            try:
                chat = self._chat(model, schema if native else None, max_tokens)
                reply = with_deadline(lambda: chat.invoke(messages, config={"run_name": f"{node}_LLM"}), CALL_SECONDS)
            except (_TooSlow, openai.APITimeoutError) as error:
                tries += 1
                self.notify(f"{node}: no answer within {CALL_SECONDS} seconds, try {tries}/{MAX_TRIES}")
                if tries >= MAX_TRIES:
                    raise AgentError("llm_timeout") from error
                continue
            except openai.LengthFinishReasonError as error:
                # Usually a reasoning model that spent the whole allowance on thinking.
                tries += 1
                done = error.completion
                self._record(node, model, done.model, done.usage.model_dump() if done.usage else {},
                             time.perf_counter() - started)
                self.notify(f"{node}: the answer was cut off, try {tries}/{MAX_TRIES}")
                if tries >= MAX_TRIES:
                    raise AgentError("llm_too_long") from error
                max_tokens *= 2
                continue
            except openai.APIStatusError as error:
                # Some models/providers reject response_format: retry with the prompt contract only.
                if native and error.status_code in {400, 404, 422}:
                    self._no_schema_support.add(model)
                    continue
                raise _translate(error) from error
            except openai.OpenAIError as error:
                raise _translate(error) from error
            tries += 1
            meta = reply.response_metadata or {}
            self._record(node, model, meta.get("model_name"), meta.get("token_usage") or {}, time.perf_counter() - started)
            if meta.get("finish_reason") == "length":
                max_tokens *= 2
            try:
                return parse_json(reply.text if isinstance(reply.text, str) else reply.text(), schema)
            except (ValueError, ValidationError) as error:
                problem = str(error).splitlines()[0][:200]
                self.notify(f"{node}: invalid structured output, retry {tries}/{MAX_TRIES}")
        raise AgentError("llm_bad_output", problem)
