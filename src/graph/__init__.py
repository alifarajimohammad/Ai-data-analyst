"""LangGraph state machine for the data analyst pipeline.

``build_graph`` is exported lazily so that importing ``src.graph.state`` (used by
the deterministic engine) never pulls in the agents -> no import cycles.
"""

from src.graph.state import AnalystState

__all__ = ["AnalystState", "build_graph"]


def __getattr__(name):
    if name == "build_graph":
        from src.graph.builder import build_graph

        return build_graph
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
