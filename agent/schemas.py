"""Structured outputs (one Pydantic class per LLM call) and the graph state."""
from __future__ import annotations

import operator
from typing import Annotated, Any, Literal, TypedDict

from pydantic import BaseModel, Field, field_validator


class ScopeDecision(BaseModel):
    """Scope_Gate"""

    in_scope: bool = Field(description="True if any part of the message asks for stock/company news")
    category: Literal["news", "complaint", "advice_only", "spam", "code", "other"]
    asks_for_advice: bool = Field(description="True if the message also asks whether to buy/sell/hold or for a price forecast")
    reason: str = Field(description="One short sentence")
    tickers: list[str] = Field(description="Companies or symbols the user named, exactly as named. Empty if none")


class ResolvedCompany(BaseModel):
    mention: str = Field(description="The name exactly as given in the input")
    company: str = Field(description="Official company name, or the mention itself when unknown")
    ticker: str = Field(description="Main listing symbol, or an empty string when unknown")
    needs_clarification: bool = Field(description="True only when several well-known listed companies fit the name")


class ResolvedCompanies(BaseModel):
    """Resolve"""

    companies: list[ResolvedCompany]


class RelevanceItem(BaseModel):
    item_id: str
    relevant: bool
    reason: str


class RelevanceDecision(BaseModel):
    """Relevance_Router"""

    decisions: list[RelevanceItem]


class SeverityItem(BaseModel):
    item_id: str
    severity: Literal["high", "medium", "low"]
    category: str = Field(description="e.g. earnings, regulation, product, M&A, management, legal, analyst, market")
    rationale: str

    @field_validator("severity", mode="before")
    @classmethod
    def _lower(cls, value: Any) -> Any:
        return value.strip().lower() if isinstance(value, str) else value


class SeverityDecision(BaseModel):
    """Severity_Worker"""

    ratings: list[SeverityItem]


class Finding(BaseModel):
    text: str = Field(description="One factual claim supported by the cited items")
    source_ids: list[str] = Field(description="Item ids that support the claim, e.g. ['N1']")


class ReportDraft(BaseModel):
    """Report_Writer"""

    summary: str = Field(description="2-3 sentences")
    summary_source_ids: list[str]
    findings: list[Finding]


class Evaluation(BaseModel):
    """Evaluator"""

    passed: bool
    score: int = Field(description="1 (bad) to 5 (excellent)")
    feedback: str = Field(description="Concrete corrections, or an empty string when passed")

    @field_validator("score")
    @classmethod
    def _range(cls, value: int) -> int:
        if not 1 <= value <= 5:
            raise ValueError("score must be between 1 and 5")
        return value


class JudgeScore(BaseModel):
    """Judge used by evals/compare_models.py. Criteria are defined in evals/rubric.md."""

    role_relevance: int
    factual_accuracy: int
    completeness: int
    format_compliance: int
    rationale: str

    @field_validator("role_relevance", "factual_accuracy", "completeness", "format_compliance")
    @classmethod
    def _range(cls, value: int) -> int:
        if not 1 <= value <= 5:
            raise ValueError("scores must be between 1 and 5")
        return value


class NewsItem(TypedDict):
    id: str
    ticker: str
    title: str
    source: str
    published: str
    link: str
    summary: str


class Company(TypedDict):
    company: str
    ticker: str  # "" when the symbol is unknown


class AgentState(TypedDict, total=False):
    question: str
    language: str
    watchlist: list[str]
    allowed: bool
    in_scope: bool
    asks_for_advice: bool
    tickers: list[str]
    companies: list[Company]
    needs_clarification: bool
    clarifications: int
    items: list[NewsItem]
    relevant_items: list[NewsItem]
    ratings: dict[str, dict]
    draft: dict
    feedback: str
    attempts: int
    evaluation: dict
    report: str
    violations: list[str]
    save_path: str
    approved: bool
    saved_path: str
    warnings: Annotated[list[str], operator.add]
    usage: Annotated[list[dict], operator.add]
    message: str  # text for the user when the run ends without a report
    status: str
