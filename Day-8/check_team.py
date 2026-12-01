"""Offline sign-off check (no API key, no internet): the five tests with a fake model.
Run from the project folder:  python tests/check_team.py
It checks the graph's wiring, rules and logging, not the model's wording.
"""
import csv, json, logging, os, sys, tempfile

os.environ.setdefault("GROQ_API_KEY", "offline-test")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(tempfile.mkdtemp())
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                    handlers=[logging.FileHandler("team.log")])

from langgraph.types import Command
import agents, team


class Msg:
    def __init__(self, content): self.content = content

class FakeSalesAgent:
    def invoke(self, payload): return {"messages": [Msg("Sales reply")]}

class FakeChecker:
    def invoke(self, message):
        if isinstance(message, list):                # (system, human) pairs from check_order
            message = message[-1][1]
        if "plum cake" in message:
            return agents.OrderCheck(complete=True, order=agents.Order(
                name="Ravi", item="plum cake", qty=2, date="24 Dec", eggless=True))
        return agents.OrderCheck(complete=False)

class FakeLLM:
    def invoke(self, messages): return Msg("Diwali post text")

class FakeDecider:                                   # stands in for the supervisor's judgement
    def invoke(self, messages):
        s = json.loads(messages[1][1])
        nxt = "marketing" if s["message"].startswith("Owner:") else "operations" if s["has_order"] else "sales"
        return team.Decision(next=nxt, reason="fake judgement")

agents.sales_agent, agents.checker, agents.llm = FakeSalesAgent(), FakeChecker(), FakeLLM()
team.decider = FakeDecider()

ORDERS = "data/orders.csv"
rows = lambda: len(list(csv.DictReader(open(ORDERS)))) if os.path.exists(ORDERS) else 0

def run(msg, answer=None, tid="t"):
    cfg = {"configurable": {"thread_id": tid}, "recursion_limit": 15}
    r = team.graph.invoke({"message": msg, "done": []}, cfg)
    asked = "__interrupt__" in r
    if asked and answer:
        r = team.graph.invoke(Command(resume=answer), cfg)
    return r, asked

r, asked = run("Do you deliver?", tid="1")
assert not asked and r["reply"] == "Sales reply" and rows() == 0
print("1 question  : sales answers, no approval asked        OK")

r, asked = run("I'm Ravi, 2 eggless plum cakes for 24 Dec", "yes", tid="2")
assert asked and "INVOICE" in r["invoice"] and "Rs 1000" in r["invoice"] and rows() == 1
print("2 order yes : sales -> owner -> operations -> invoice OK")

r, asked = run("I'm Ravi, 2 eggless plum cakes for 24 Dec", "no", tid="3")
assert asked and r["reply"].startswith("Sorry, we can't confirm") and rows() == 1
print("3 order no  : declined, orders.csv unchanged          OK")

r, asked = run("Owner: write a Diwali post for our plum cakes", tid="4")
assert not asked and r["post"] == "Diwali post text" and rows() == 1
print("4 owner post: marketing drafts a post                 OK")

class FailingChecker:                                # simulates Groq's 400 tool_use_failed
    def invoke(self, message): raise RuntimeError("tool_use_failed")

good_checker, agents.checker = agents.checker, FailingChecker()
r, asked = run("Do you deliver?", tid="5")
assert not asked and r["reply"] == "Sales reply" and "order" not in r
agents.checker = good_checker
print("5 bad check  : tool failure -> no order, sales still replies  OK")

log = open("team.log").read()
assert "supervisor -> sales" in log and "supervisor -> FINISH (order handled)" in log
assert "operations: saved and invoiced Rs 1000" in log and "decline: owner said no" in log
print("6 team.log  : every step and reason recorded          OK")
print("all checks passed")