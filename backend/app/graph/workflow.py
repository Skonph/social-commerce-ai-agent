"""Compiled LangGraph StateGraph with SqliteSaver checkpointer & HITL resume helpers."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, Dict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from .nodes import AgentNodes
from .state import CustomerSessionState


def build_commerce_workflow(nodes: AgentNodes, checkpoint_db_path: str):
    Path(checkpoint_db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(checkpoint_db_path, check_same_thread=False)
    checkpointer = SqliteSaver(conn)

    builder = StateGraph(CustomerSessionState)
    builder.add_node("normalize_identity", nodes.normalize_identity)
    builder.add_node("pdpa_ingest_screen", nodes.pdpa_ingest_screen)
    builder.add_node("budget_check", nodes.budget_check)
    builder.add_node("budget_degraded_template", nodes.budget_degraded_template)
    builder.add_node("intent_router", nodes.intent_router)
    builder.add_node("presale_value_math", nodes.presale_value_math)
    builder.add_node("presale_rag_fit", nodes.presale_rag_fit)
    builder.add_node("presale_social_proof", nodes.presale_social_proof)
    builder.add_node("payment_slip_verify", nodes.payment_slip_verify)
    builder.add_node("postsale_wismo", nodes.postsale_wismo)
    builder.add_node("postsale_return_triage", nodes.postsale_return_triage)
    builder.add_node("hitl_owner_approval", nodes.hitl_owner_approval)
    builder.add_node("review_collector", nodes.review_collector)
    builder.add_node("response_composer", nodes.response_composer)

    builder.add_edge(START, "normalize_identity")
    builder.add_edge("normalize_identity", "pdpa_ingest_screen")
    builder.add_edge("pdpa_ingest_screen", "budget_check")
    builder.add_conditional_edges(
        "budget_check",
        nodes.route_after_budget,
        {
            "budget_degraded_template": "budget_degraded_template",
            "intent_router": "intent_router",
        },
    )
    builder.add_conditional_edges(
        "intent_router",
        nodes.route_by_intent,
        {
            "presale_value_math": "presale_value_math",
            "presale_rag_fit": "presale_rag_fit",
            "presale_social_proof": "presale_social_proof",
            "payment_slip_verify": "payment_slip_verify",
            "postsale_wismo": "postsale_wismo",
            "postsale_return_triage": "postsale_return_triage",
            "review_collector": "review_collector",
        },
    )
    builder.add_edge("presale_value_math", "response_composer")
    builder.add_edge("presale_rag_fit", "response_composer")
    builder.add_edge("presale_social_proof", "response_composer")
    builder.add_edge("payment_slip_verify", "response_composer")
    builder.add_edge("postsale_wismo", "response_composer")
    builder.add_edge("review_collector", "response_composer")
    builder.add_conditional_edges(
        "postsale_return_triage",
        nodes.route_after_return_triage,
        {
            "hitl_owner_approval": "hitl_owner_approval",
            "response_composer": "response_composer",
        },
    )
    builder.add_edge("hitl_owner_approval", "response_composer")
    builder.add_edge("budget_degraded_template", END)
    builder.add_edge("response_composer", END)

    return builder.compile(checkpointer=checkpointer)


def invoke_turn(graph: Any, session_id: str, turn_input: Dict[str, Any]) -> Dict[str, Any]:
    config = {"configurable": {"thread_id": session_id}}
    return graph.invoke(turn_input, config=config)


def resume_hitl_turn(graph: Any, session_id: str, decision_payload: Dict[str, Any]) -> Dict[str, Any]:
    config = {"configurable": {"thread_id": session_id}}
    return graph.invoke(Command(resume=decision_payload), config=config)
