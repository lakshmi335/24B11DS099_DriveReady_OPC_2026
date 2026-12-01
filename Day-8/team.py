import json, logging
from typing import Literal
from typing_extensions import TypedDict
from pydantic import BaseModel, Field
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import InMemorySaver
from tools import llm
from agents import sales, marketing, owner_approval, operations, decline

log = logging.getLogger("team")

class TeamState(TypedDict, total=False):
    message: str      # written by: the app          read by: supervisor, sales, marketing
    reply: str        # written by: each agent        read by: the app (sent to the customer)
    order: dict       # written by: sales ONLY        read by: owner_approval, operations
    approved: bool    # written by: owner_approval    read by: supervisor
    invoice: str      # written by: operations ONLY   read by: the app
    post: str         # written by: marketing ONLY    read by: the owner
    done: list        # each agent adds its name      read by: supervisor
    next: str         # written by: supervisor ONLY   read by: the routing edge

class Decision(BaseModel):
    next: Literal["marketing", "sales", "operations", "FINISH"]
    reason: str = Field(description="One short reason")

SUPERVISOR_PROMPT = """You manage the Sweet Crumbs team. Choose who works next.
- marketing: the OWNER asks for a post, offer or promotion text (messages starting "Owner:").
- sales: a CUSTOMER asks a question or wants to order.
- operations: a complete order exists (has_order is true) and hasn't been processed.
- FINISH: the request has been fully handled.
Each worker acts at most once per request."""

decider = llm.with_structured_output(Decision)

def supervisor(state: TeamState) -> dict:
    done = state.get("done", [])
    # 1. Hard rules in code: always right, free, instant
    if "approved" in state:                          nxt, why = "FINISH", "order handled"
    elif "marketing" in done:                        nxt, why = "FINISH", "post drafted"
    elif "sales" in done and not state.get("order"): nxt, why = "FINISH", "customer answered"
    # 2. Judgement from the model: which job is this?
    else:
        summary = {"message": state["message"], "done": done, "has_order": "order" in state}
        d = decider.invoke([("system", SUPERVISOR_PROMPT), ("human", json.dumps(summary))])
        nxt, why = d.next, d.reason
    log.info("supervisor -> %s (%s)", nxt, why)
    return {"next": nxt}

def route(state: TeamState) -> str:
    return state["next"]

def after_approval(state: TeamState) -> str:
    return "operations" if state["approved"] else "decline"

builder = StateGraph(TeamState)
for name, fn in [("supervisor", supervisor), ("sales", sales), ("marketing", marketing),
                 ("owner_approval", owner_approval), ("operations", operations), ("decline", decline)]:
    builder.add_node(name, fn)
builder.add_edge(START, "supervisor")
builder.add_conditional_edges("supervisor", route, {
    "sales": "sales", "marketing": "marketing",
    "operations": "owner_approval",               # operations ALWAYS goes through the owner
    "FINISH": END})
builder.add_conditional_edges("owner_approval", after_approval,
                              {"operations": "operations", "decline": "decline"})
for name in ["sales", "marketing", "operations", "decline"]:
    builder.add_edge(name, "supervisor")         # everyone reports back
graph = builder.compile(checkpointer=InMemorySaver())
