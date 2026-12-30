"""Build the LangGraph state machine: a ReAct telecom analyst with self-critique.

    agent ⇄ tools          the LLM searches the KPI catalog, resolves places and runs read-only SQL
    agent -> critic        on final_answer / no_data / ask_clarification
    critic -> agent        when the self-check finds problems (max ANALYST_MAX_CRITIQUES rounds)
    critic -> finalize     report, insight, chart and evidence are built in code
    finalize -> [excel_exporter] -> END

The same tools are served to other MCP clients by ``python -m src.mcp_server``.
"""

from __future__ import annotations

from langgraph.graph import END, StateGraph
from loguru import logger

from src.agents.excel_exporter import create_excel_exporter_node
from src.agents.react_analyst import (
    create_react_nodes,
    route_after_agent,
    route_after_critic,
    route_after_finalize,
    route_after_tools,
)
from src.config.settings import Settings
from src.db.connection import DatabasePool
from src.graph.state import AnalystState
from src.observability import ObservabilityManager, create_llm
from src.observability.tracing import trace_node
from src.semantic.telecom import load_telecom_catalog
from src.semantic.verified import shared_library
from src.tools.telecom_toolkit import TelecomToolkit

RECURSION_LIMIT = 80


def build_graph(
    settings: Settings,
    pool: DatabasePool,
    obs_manager: ObservabilityManager | None = None,
):
    """Build and compile the ReAct analyst graph.

    Args:
        settings: Application settings.
        pool: Database connection pool.
        obs_manager: Observability manager (optional).

    Returns:
        Compiled LangGraph graph (with a recursion limit that fits the step budget).
    """
    if obs_manager is None:
        obs_manager = ObservabilityManager()
    analyst = settings.analyst

    catalog = load_telecom_catalog(analyst.catalog_path or None)
    logger.info("Telecom catalog loaded: {}", catalog.summary())
    toolkit = TelecomToolkit(pool, catalog, max_rows=analyst.max_rows, query_timeout=analyst.query_timeout)
    _ = toolkit.retriever  # build the KPI search index now, not on the first question

    agent_llm = create_llm(
        settings, obs_manager, node_name="react_agent",
        model=analyst.model or None, max_tokens=analyst.max_tokens, reasoning=analyst.reasoning,
        temperature=analyst.temperature,
    )
    critic_llm = None
    if analyst.critic != "off":  # deep mode reviews with the LLM even when the default critic is "rules"
        critic_llm = create_llm(
            settings, obs_manager, node_name="critic",
            model=analyst.critic_model or settings.llm.fast_model or analyst.model or None,
            max_tokens=600,  # the verdict is a short JSON object
            reasoning="off",
            temperature=0.0,
        )
    quick_llm = None
    if analyst.quick_model:
        quick_llm = create_llm(
            settings, obs_manager, node_name="react_agent_quick",
            model=analyst.quick_model, max_tokens=analyst.max_tokens, reasoning="off",
            temperature=analyst.temperature,
        )
    nodes = create_react_nodes(
        toolkit,
        agent_llm,
        critic_llm,
        output_dir=settings.output_dir,
        max_steps=analyst.max_steps,
        critic_mode=analyst.critic,
        max_critiques=analyst.max_critiques,
        quick_llm=quick_llm,
        library=shared_library(demo=catalog.header.get("data_mode") == "demo"),
    )

    graph = StateGraph(AnalystState)
    for name in ("agent", "tools", "critic", "finalize"):
        graph.add_node(name, trace_node(name)(nodes[name]))
    graph.add_node("excel_exporter", trace_node("excel_exporter")(create_excel_exporter_node(settings.output_dir)))

    graph.set_entry_point("agent")
    graph.add_conditional_edges("agent", route_after_agent, {"tools": "tools", "critic": "critic"})
    graph.add_conditional_edges("tools", route_after_tools, {"agent": "agent", "critic": "critic"})
    graph.add_conditional_edges("critic", route_after_critic, {"agent": "agent", "finalize": "finalize"})
    graph.add_conditional_edges(
        "finalize", route_after_finalize, {"excel_exporter": "excel_exporter", "end": END}
    )
    graph.add_edge("excel_exporter", END)

    logger.info("ReAct graph built (max_steps={}, critic={})", analyst.max_steps, analyst.critic)
    return graph.compile().with_config(recursion_limit=RECURSION_LIMIT)
