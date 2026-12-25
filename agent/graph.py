"""The LangGraph graph: nodes, gates, evaluator loop and human approval."""
from __future__ import annotations

from typing import Callable

from langgraph.checkpoint.memory import MemorySaver
from langgraph.errors import GraphBubbleUp
from langgraph.graph import END, START, StateGraph

from .nodes import Nodes, should_rewrite
from .schemas import AgentState

Log = Callable[[str], None]


def _describe(name: str, out: dict) -> str:
    """One-line decision printed when a node finishes."""
    if name == "Input_Guard":
        return "allowed" if out["allowed"] else out["status"]
    if name == "Scope_Gate":
        return f"in_scope, tickers={','.join(out['tickers']) or '-'}" if out["in_scope"] else out["status"]
    if name == "Resolve":
        if out["needs_clarification"]:
            return "needs clarification"
        return ", ".join(c["ticker"] or f"{c['company']} (no symbol)" for c in out["companies"])
    if name == "Web_Search":
        return out.get("status") or f"{len(out['items'])} items"
    if name == "Relevance_Router":
        return f"{len(out['relevant_items'])} relevant"
    if name == "Severity_Worker":
        levels = [r["severity"] for r in out["ratings"].values()]
        return " ".join(f"{s}={levels.count(s)}" for s in ("high", "medium", "low"))
    if name == "Report_Writer":
        return f"draft {out['attempts']}, {len(out['draft']['findings'])} findings"
    if name == "Evaluator":
        e = out["evaluation"]
        return f"{'passed' if e['passed'] else 'failed'}, score={e['score']}"
    if name == "Output_Guard":
        return "ok" if not out["violations"] else f"blocked: {', '.join(out['violations'])}"
    if name == "Human_Approval":
        return "approved" if out["approved"] else "not approved"
    if name == "Save_Report":
        return "saved" if out["saved_path"] else "failed"
    return "done"


def build_graph(nodes: Nodes, log: Log = lambda text: None, with_save: bool = True):
    """Compile the graph. Evals use with_save=False so that nothing waits for approval."""
    waiting: set[str] = set()  # nodes paused on a question; LangGraph re-enters them on resume

    def wrap(name: str, function: Callable[[AgentState], dict]):
        def run(state: AgentState) -> dict:
            if name in waiting:
                waiting.discard(name)
            else:
                log(f"Entering Node: {name}...")
            first = len(nodes.llm.records)
            try:
                out = function(state)
            except GraphBubbleUp:
                waiting.add(name)
                raise
            log(f"{name}: {_describe(name, out)}")
            return {**out, "usage": nodes.llm.records[first:]}
        return run

    graph = StateGraph(AgentState)
    for name, function in {
        "Input_Guard": nodes.input_guard, "Scope_Gate": nodes.scope_gate, "Resolve": nodes.resolve,
        "Clarify": nodes.clarify, "Web_Search": nodes.web_search, "Relevance_Router": nodes.relevance_router,
        "Severity_Worker": nodes.severity_worker, "Report_Writer": nodes.report_writer,
        "Evaluator": nodes.evaluator, "Output_Guard": nodes.output_guard,
    }.items():
        graph.add_node(name, wrap(name, function))

    graph.add_edge(START, "Input_Guard")
    graph.add_conditional_edges("Input_Guard", lambda s: "Scope_Gate" if s["allowed"] else END, ["Scope_Gate", END])
    graph.add_conditional_edges("Scope_Gate", lambda s: "Resolve" if s["in_scope"] else END, ["Resolve", END])
    graph.add_conditional_edges(
        "Resolve", lambda s: "Clarify" if s["needs_clarification"] else "Web_Search", ["Clarify", "Web_Search"])
    graph.add_conditional_edges(
        "Clarify", lambda s: END if s["status"] == "no_clarification" else "Input_Guard", ["Input_Guard", END])
    graph.add_conditional_edges(
        "Web_Search", lambda s: END if s.get("status") == "source_error" else "Relevance_Router",
        ["Relevance_Router", END])
    graph.add_conditional_edges(
        "Relevance_Router", lambda s: "Severity_Worker" if s["relevant_items"] else END, ["Severity_Worker", END])
    graph.add_edge("Severity_Worker", "Report_Writer")
    graph.add_edge("Report_Writer", "Evaluator")
    graph.add_conditional_edges(
        "Evaluator", lambda s: "Report_Writer" if should_rewrite(s) else "Output_Guard",
        ["Report_Writer", "Output_Guard"])
    if with_save:
        graph.add_node("Human_Approval", wrap("Human_Approval", nodes.human_approval))
        graph.add_node("Save_Report", wrap("Save_Report", nodes.save_report))
        graph.add_conditional_edges(
            "Output_Guard", lambda s: END if s["violations"] else "Human_Approval", ["Human_Approval", END])
        graph.add_conditional_edges(
            "Human_Approval", lambda s: "Save_Report" if s["approved"] else END, ["Save_Report", END])
        graph.add_edge("Save_Report", END)
    else:
        graph.add_edge("Output_Guard", END)
    return graph.compile(checkpointer=MemorySaver())
