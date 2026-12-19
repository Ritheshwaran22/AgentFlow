from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph

from app.agent.nodes import (
    WorkflowDependencies,
    make_nodes,
    route_after_approval,
    route_after_context,
    route_after_policy,
    route_after_triage,
)
from app.agent.state import AgentState


def build_agent_graph(
    deps: WorkflowDependencies,
    checkpointer: BaseCheckpointSaver | None = None,
):
    """Build and compile the stateful LangGraph customer-operations workflow."""
    nodes = make_nodes(deps)
    builder = StateGraph(AgentState)

    for node_name, node_fn in nodes.items():
        builder.add_node(node_name, node_fn)

    builder.add_edge(START, "triage")
    builder.add_conditional_edges(
        "triage",
        route_after_triage,
        {"fetch_context": "fetch_context", "respond": "respond"},
    )
    builder.add_conditional_edges(
        "fetch_context",
        route_after_context,
        {"evaluate_policy": "evaluate_policy", "respond": "respond"},
    )
    builder.add_conditional_edges(
        "evaluate_policy",
        route_after_policy,
        {
            "execute_action": "execute_action",
            "human_approval": "human_approval",
            "respond": "respond",
        },
    )
    builder.add_conditional_edges(
        "human_approval",
        route_after_approval,
        {"execute_action": "execute_action", "respond": "respond"},
    )
    builder.add_edge("execute_action", "respond")
    builder.add_edge("respond", END)

    return builder.compile(checkpointer=checkpointer)
