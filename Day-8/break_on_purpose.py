"""Break it on purpose (offline): a supervisor with NO code rules and a confused model, recursion_limit 6.
Run:  python tests/break_on_purpose.py
"""
import logging, os, sys, tempfile

os.environ.setdefault("GROQ_API_KEY", "offline-test")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(tempfile.mkdtemp())
logging.basicConfig(level=logging.INFO, format="%(message)s", handlers=[logging.FileHandler("team.log")])

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.errors import GraphRecursionError
from langgraph.graph import StateGraph, START, END
import agents, team


class Msg:
    def __init__(self, content): self.content = content

class FakeSalesAgent:
    def invoke(self, payload): return {"messages": [Msg("Sales reply")]}

class NoOrderChecker:
    def invoke(self, message): return agents.OrderCheck(complete=False)

class ConfusedDecider:                               # a model that keeps choosing sales
    def invoke(self, messages): return team.Decision(next="sales", reason="not sure, ask sales again")

agents.sales_agent, agents.checker = FakeSalesAgent(), NoOrderChecker()
team.decider = ConfusedDecider()

def supervisor_no_rules(state):                      # the code rules are removed
    d = team.decider.invoke([("system", "..."), ("human", "...")])
    logging.getLogger("team").info("supervisor -> %s (%s)", d.next, d.reason)
    return {"next": d.next}

b = StateGraph(team.TeamState)
for name, fn in [("supervisor", supervisor_no_rules), ("sales", agents.sales)]:
    b.add_node(name, fn)
b.add_edge(START, "supervisor")
b.add_conditional_edges("supervisor", team.route, {"sales": "sales", "FINISH": END})
b.add_edge("sales", "supervisor")
broken = b.compile(checkpointer=InMemorySaver())

try:
    broken.invoke({"message": "Do you deliver?", "done": []},
                  {"configurable": {"thread_id": "x"}, "recursion_limit": 6})
except GraphRecursionError:
    n = open("team.log").read().count("supervisor ->")
    print(f"GraphRecursionError after {n} supervisor calls: the loop was stopped by the limit")
