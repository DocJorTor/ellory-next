from langgraph.graph import END, START, StateGraph

from app.graph.nodes.ceo import ceo_node
from app.graph.state import ElloryState


def build_graph(checkpointer=None):
    graph = StateGraph(ElloryState)
    graph.add_node("ceo", ceo_node)
    graph.add_edge(START, "ceo")
    graph.add_edge("ceo", END)
    return graph.compile(checkpointer=checkpointer)
