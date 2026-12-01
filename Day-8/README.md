# my-ai-workforce: Day 8 (an AI workforce with a supervisor)
 
**AI Agents Workshop · Level 3 · Day 8 · Case study: Sweet Crumbs Home Bakery**
 
Day 7 built two roles with the owner's approval between them. Today the bakery gets its **full team**:
Marketing, Sales & Support and Operations, coordinated by a **supervisor** who decides who works next.
One customer message now goes all the way: **enquiry → quote → owner approval → order → invoice**.
 
This continues your Day 7 project (`my-ai-workforce`). You update `tools.py`, add `agents.py` and `team.py`,
and replace `app.py`. Day 7's `graph.py` is replaced by `team.py` (its sales, approval and operations steps now live in `agents.py`).
 
```mermaid
flowchart TD
    S([START]) --> V{supervisor<br/>who works next?}
    V -->|sales| T[Sales & Support]
    V -->|marketing| M[Marketing]
    V -->|operations| A{owner_approval<br/>interrupt}
    V -->|FINISH| E([END])
    A -->|yes| O[Operations<br/>save + invoice]
    A -->|no| D[decline]
    T --> V
    M --> V
    O --> V
    D --> V
```
 
Every agent reports back to the supervisor. **The only way to `operations` is through `owner_approval`**: that rule
lives in the graph's wiring, not in the supervisor's judgement.
 
## Project structure
 
```
Agentic-AI/
├── app.py          # runs the team; handles owner approval in the terminal
├── team.py         # TeamState, supervisor, the graph
├── agents.py       # marketing, sales, owner_approval, operations, decline
├── tools.py        # llm, MENU, get_price, is_open, search_faq, save_order
├── requirements.txt · .env · .gitignore
├── data/           # orders.csv (and chroma/ if chromadb is installed)
├── team.log        # what every agent did (created when you run)
└── tests/          # check_team.py, break_on_purpose.py
```
 
Dependencies go one way: `tools.py ← agents.py ← team.py ← app.py`. A lower file never imports a higher one.
 
## Design (do this on paper first)
 
### 1. The owner's problems become roles
 
| Owner's problem | Group | Role |
|---|---|---|
| "I never have time to post the daily menu or festival offers" | Bringing customers in | **Marketing** |
| "I answer the same questions again and again, all day" | Talking to customers | **Sales & Support** |
| "Orders get lost in chat; I write them in a notebook" | Talking to customers | **Sales & Support** |
| "I type invoices late at night" | Recording and delivering | **Operations** |
 
### 2. Role cards
 
| | Marketing | Sales & Support | Operations |
|---|---|---|---|
| **Job** | Draft posts and offers for the owner | Answer customers; collect complete orders | Save approved orders; write invoices |
| **Tools** | None (writing only) | `get_price`, `is_open`, `search_faq` | `save_order` |
| **Reads** | `message` | `message` | `order` |
| **Writes** | `post`, `reply` | `reply`, `order` | `invoice`, `reply` |
| **Needs approval?** | Yes, before posting | Only for discounts | Yes, before saving (owner-approval step) |
| **Never** | Invent prices or offers | Promise delivery times; save orders | Talk to customers about anything except the confirmation |
 
### 3. The shared-state contract (one writer per important key)
 
| Key | Written by | Read by |
|---|---|---|
| `message` | the app | supervisor, sales, marketing |
| `reply` | each agent | the app (sent to the customer) |
| `order` | **sales only** | owner_approval, operations |
| `approved` | owner_approval | supervisor |
| `invoice` | **operations only** | the app |
| `post` | **marketing only** | the owner |
| `done` | each agent adds its name | supervisor |
| `next` | **supervisor only** | the routing edge |
 
---
 
## Step 1. Open your Day 7 project and install what's new
 
1. In VS Code: **File → Open Folder** → your `my-ai-workforce` folder.
2. Open the terminal (**View → Terminal**) and switch the virtual environment on:
```powershell
.\.venv\Scripts\Activate.ps1          # Windows PowerShell
source .venv/bin/activate              # Mac / Linux
```
 
The prompt must start with `(.venv)` and `python --version` must say 3.12 or 3.13. No new libraries are needed
for the core code. **Optional:** the tutorial stores the FAQ in chromadb. If you want that, run `pip install chromadb`;
if it isn't installed, `search_faq` automatically uses simple keyword matching instead.
 
3. Add `team.log` to your `.gitignore` (it can contain customer details):
```
.env
.venv/
__pycache__/
data/chroma/
credentials.json
team.log
```
 
## Step 2. Update `tools.py`
 
Keep `load_dotenv`, `llm`, `MENU` and `save_order` from Day 7, and add `HOURS`, `FAQS` and the three tools.
The hours and the 12 facts are **sample data**: replace them with the ones from your Day 4 and Day 5.
 
```python
import csv, os
from dotenv import load_dotenv
from langchain_groq import ChatGroq
from langchain.tools import tool
 
load_dotenv()                                   # reads GROQ_API_KEY from .env
llm = ChatGroq(model="openai/gpt-oss-20b", temperature=0.2, max_retries=3)
 
MENU = {"plum cake": 500, "chocolate cake": 650, "cupcake": 80}
 
# Sample data. Replace with your own hours (Day 4) and your 12 facts (Day 5).
HOURS = {
    "monday": "Closed", "tuesday": "9 AM - 8 PM", "wednesday": "9 AM - 8 PM",
    "thursday": "9 AM - 8 PM", "friday": "9 AM - 8 PM", "saturday": "9 AM - 9 PM",
    "sunday": "10 AM - 6 PM",
}
FAQS = {
    "faq1":  "Delivery is free within 5 km on orders above Rs 1000. Otherwise there is a Rs 60 delivery charge.",
    "faq2":  "Orders must be placed at least 24 hours before pickup or delivery.",
    "faq3":  "Eggless versions of all cakes and cupcakes are available at no extra cost.",
    "faq4":  "Plum cake contains cashew nuts and almonds, so it is not nut-free.",
    "faq5":  "We accept UPI and cash. Orders above Rs 2000 need a 50 percent advance.",
    "faq6":  "Custom messages on cakes are free, up to 30 characters.",
    "faq7":  "Cakes stay fresh for 2 days at room temperature or 4 days in the fridge.",
    "faq8":  "Orders can be cancelled up to 24 hours before pickup for a full refund.",
    "faq9":  "Pickup is from our home kitchen. The address is shared after the order is confirmed.",
    "faq10": "Cupcakes are sold in boxes of 6 or 12.",
    "faq11": "Bulk orders of 50 or more cupcakes need 3 days' notice.",
    "faq12": "Chocolate cake is made with dark chocolate and contains no nuts.",
}
 
# FAQ memory on disk. Uses chromadb if it is installed; otherwise a simple keyword search.
try:
    import chromadb
    _client = chromadb.PersistentClient(path="data/chroma")
    faq = _client.get_or_create_collection(name="sweet_crumbs_faq")
    faq.upsert(ids=list(FAQS.keys()), documents=list(FAQS.values()))
except Exception as e:                          # not installed, or the model could not download
    faq = None
    print(f"(FAQ search is using keyword matching instead of chromadb: {type(e).__name__})")
 
 
@tool
def get_price(item: str) -> str:
    """Get the price in rupees of one menu item, e.g. 'plum cake', 'chocolate cake' or 'cupcake'."""
    key = item.lower().strip()
    for name, price in MENU.items():
        if name in key or key in name:
            return f"{name}: Rs {price} each"
    return f"No price found for '{item}'. Menu: {', '.join(MENU)}"
 
 
@tool
def is_open(day: str) -> str:
    """Check the opening hours of the bakery on a day of the week, e.g. 'Sunday'."""
    hours = HOURS.get(day.lower().strip())
    return f"{day}: {hours}" if hours else f"I don't know the hours for '{day}'."
 
 
@tool
def search_faq(query: str) -> str:
    """Search the bakery's facts: delivery, payment, allergens, lead time, storage, cancellation."""
    if faq is not None:
        hits = faq.query(query_texts=[query], n_results=2)["documents"][0]
        return "\n".join(hits)
    words = {w for w in query.lower().replace("?", "").split() if len(w) > 3}
    hits = [t for t in FAQS.values() if words & set(t.lower().replace(",", "").replace(".", "").split())]
    return "\n".join(hits[:2]) if hits else "No matching fact found."
 
 
def save_order(order: dict, path: str = "data/orders.csv") -> None:
    """Append one approved order to the orders file."""
    os.makedirs("data", exist_ok=True)
    is_new = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["name", "item", "qty", "date", "eggless", "total"])
        if is_new:
            writer.writeheader()
        writer.writerow(order)
```
 
## Step 3. Create `agents.py`: the three roles and the approval step
 
```python
import logging
from typing import Literal, Optional
from pydantic import BaseModel, Field
from langchain.agents import create_agent
from langgraph.types import interrupt
from tools import llm, MENU, get_price, is_open, search_faq, save_order
 
log = logging.getLogger("team")
 
class Order(BaseModel):
    name: str = Field(description="Customer's first name")
    item: Literal["plum cake", "chocolate cake", "cupcake"] = Field(description="Menu item")
    qty: int = Field(description="How many", ge=1)
    date: str = Field(description="Pickup date as the customer said it")
    eggless: bool = Field(description="True if the customer asked for eggless")
 
class OrderCheck(BaseModel):
    complete: bool = Field(description="True only if name, item, quantity and pickup date are ALL given")
    order: Optional[Order] = Field(default=None, description="Fill only when complete is true")
 
SALES_PROMPT = """You are Sales & Support for Sweet Crumbs Home Bakery.
Use get_price, is_open and search_faq; never guess. If the customer wants to order,
make sure you have name, item, quantity, pickup date and eggless; ask for anything missing.
When an order is complete, tell them the total and that the owner will confirm it. Under 60 words."""
 
sales_agent = create_agent(model=llm, tools=[get_price, is_open, search_faq], system_prompt=SALES_PROMPT)
checker = llm.with_structured_output(OrderCheck)
 
CHECK_PROMPT = """Read the customer's message and fill the OrderCheck tool. ALWAYS call the tool.
If the message is only a question or greeting, or any of name, item, quantity or pickup date is missing,
set complete to false and leave order empty."""
 
def check_order(message: str) -> OrderCheck:
    """Ask the model if the message holds a complete order. Retry once; if it still fails, treat as no order."""
    for attempt in (1, 2):
        try:
            return checker.invoke([("system", CHECK_PROMPT), ("human", message)])
        except Exception as e:                      # e.g. Groq 400 tool_use_failed
            log.warning("sales: order check failed (attempt %s): %s", attempt, type(e).__name__)
    return OrderCheck(complete=False)
 
def sales(state: dict) -> dict:
    result = sales_agent.invoke({"messages": [{"role": "user", "content": state["message"]}]})
    update = {"reply": result["messages"][-1].content, "done": state.get("done", []) + ["sales"]}
    check = check_order(state["message"])
    if check.complete and check.order:
        o = check.order.model_dump()
        o["total"] = MENU[o["item"]] * o["qty"]
        update["order"] = o
    log.info("sales: order=%s", update.get("order"))
    return update
 
def marketing(state: dict) -> dict:
    post = llm.invoke([
        ("system", "You write short, warm Instagram posts for Sweet Crumbs Home Bakery. "
                   "Under 40 words. Never invent prices or offers the owner didn't give."),
        ("human", state["message"])]).content
    log.info("marketing: draft post written")
    return {"post": post, "reply": "Draft post for you to review:\n" + post,
            "done": state.get("done", []) + ["marketing"]}
 
def owner_approval(state: dict) -> dict:
    decision = interrupt({"question": "Approve this order?", "order": state["order"]})
    approved = str(decision).strip().lower() in ("yes", "y")
    log.info("owner_approval: approved=%s", approved)
    return {"approved": approved}
 
def operations(state: dict) -> dict:
    o = state["order"]
    save_order(o)
    invoice = (f"INVOICE · Sweet Crumbs Home Bakery\n{o['name']} · {o['qty']} x {o['item']}"
               f"{' (eggless)' if o['eggless'] else ''} · pickup {o['date']}\nTotal: Rs {o['total']}")
    log.info("operations: saved and invoiced Rs %s", o["total"])
    return {"invoice": invoice, "reply": f"Confirmed, {o['name']}!\n{invoice}",
            "done": state.get("done", []) + ["operations"]}
 
def decline(state: dict) -> dict:
    log.info("decline: owner said no")
    return {"reply": "Sorry, we can't confirm this order right now. The owner will contact you shortly."}
```
 
What to notice:
 
- `sales` returns an `order` only when the checker says **all** of name, item, quantity and pickup date are present.
- `check_order` retries once and, if the model still fails to call its tool (Groq's `tool_use_failed`), treats the message as "no order" and logs a warning, so a plain question never crashes the team.
- `marketing` has no tools and never posts anything; it only drafts.
- `owner_approval` has no side effects before `interrupt()`; saving happens later, in `operations`.
- Each agent adds its name to `done`. The supervisor uses that list as its progress check.
## Step 4. Create `team.py`: state, supervisor and graph
 
```python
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
```
 
What to notice:
 
- **Code rules first, model second.** The three `if` rules are certain, free and instant. The model is asked only when judgement is needed,
  and it must answer from a fixed `Literal` list with a short reason.
- **`"operations": "owner_approval"`** in the routing map is the safety rule in the graph's shape.
- Every worker has an edge back to `supervisor`.
## Step 5. Replace `app.py`
 
```python
import logging, uuid
from langgraph.types import Command
from langgraph.errors import GraphRecursionError
 
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                    handlers=[logging.FileHandler("team.log"), logging.StreamHandler()])
from team import graph
 
print("Type a customer message, or start with 'Owner:' for owner requests. 'quit' to stop.")
while True:
    msg = input("\n> ").strip()
    if msg.lower() == "quit":
        break
    config = {"configurable": {"thread_id": str(uuid.uuid4())}, "recursion_limit": 15}
    try:
        result = graph.invoke({"message": msg, "done": []}, config)
        if "__interrupt__" in result:
            o = result["__interrupt__"][0].value["order"]
            print(f"OWNER, approve? {o['name']} · {o['qty']} x {o['item']} · {o['date']} · Rs {o['total']}")
            result = graph.invoke(Command(resume=input("yes / no: ")), config)
        print("Bot:", result["reply"])
    except GraphRecursionError:
        print("Bot: Sorry, that took longer than expected. The owner will reply personally.")
    except Exception as e:
        logging.getLogger("team").exception("error")
        print("Bot: Sorry, something went wrong. Please try again.")
```
 
- `recursion_limit` is a top-level config key, **not** inside `"configurable"`.
- A normal request takes about 6–8 steps, so 15 leaves room and still catches a runaway loop quickly.
- Logging is set up **before** `from team import graph` so every module's `log.info` lines are captured.
 
## Step 6. Run it
 
```powershell
python app.py
```
 
## Step 7. Test like the owner (multi-agent sign-off)
 
| Type | Owner answers | Expected |
|---|---|---|
| `Do you deliver?` | (not asked) | Sales answers, then FINISH. No approval asked. |
| `I'm Ravi, 2 eggless plum cakes for 24 Dec` | `yes` | sales → owner approval → operations → invoice. A new row appears in `data/orders.csv`. |
| The same order | `no` | decline. `data/orders.csv` does **not** change. |
| `Owner: write a Diwali post for our plum cakes` | (not asked) | marketing → a draft post. |
| (open `team.log`) | | Every step and the supervisor's reasons are there. |
 
Example `team.log`:
 
```
supervisor -> sales (customer wants to order)
sales: order={'name': 'Ravi', 'item': 'plum cake', 'qty': 2, ...'total': 1000}
supervisor -> operations (complete order)
owner_approval: approved=True
operations: saved and invoiced Rs 1000
supervisor -> FINISH (order handled)
```
 
### Offline check (no API key needed)
 
```powershell
python tests/check_team.py
```
 
```
1 question  : sales answers, no approval asked        OK
2 order yes : sales -> owner -> operations -> invoice OK
3 order no  : declined, orders.csv unchanged          OK
4 owner post: marketing drafts a post                 OK
5 bad check  : tool failure -> no order, sales still replies  OK
6 team.log  : every step and reason recorded          OK
all checks passed
```
 
This replaces the model with a fake, so it tests the wiring, rules and logging, not the model's wording.
Run the five tests above with your real key too.
 
```python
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
```
 
## Step 8. Break it on purpose
 
**Your task:** in `team.py`, remove the three code rules from `supervisor` (so it always asks the model) and set
`recursion_limit` to `6` in `app.py`. Run an order. What happens, and what does `team.log` show?
 
**What to expect:** a supervisor with no rules and no `done` check can keep choosing the same worker. Each round is another
model call, and when the step count reaches the limit LangGraph raises `GraphRecursionError`; `app.py` catches it and
replies politely. Your results depend on the model's choices, so write down what *your* `team.log` shows.
 
To see the effect offline, `tests/break_on_purpose.py` simulates a confused model that keeps choosing `sales`:
 
```powershell
python tests/break_on_purpose.py
```
 
```
GraphRecursionError after 3 supervisor calls: the loop was stopped by the limit
```
 
**The fix:** put the certain cases in code rules, keep the `done` list, and let the model decide only the rest.
The recursion limit is the last safety net, not the plan.
 
```python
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
```
 
## Step 9. Push to GitHub
 
```powershell
git add .
git status
git commit -m "Day 8: AI workforce with a supervisor"
git push
```
 
Check that `.env` **and `team.log`** are not in the file list (both are in `.gitignore`).
If a file was already tracked, run `git rm --cached team.log` (or `.env`) and commit again.
 
---
 
## Your 50% (fill in for your own business)
 
| Task | My answer |
|---|---|
| **Role cards:** three cards (job, tools, reads, writes, approval, never) | `<paste your three cards>` |
| **Contract:** your `TypedDict`, with a comment on every key (who writes, who reads) | `<paste>` |
| **Team:** three agents and the supervisor, code rules first | `<repo link>` |
| **Break it on purpose:** rules removed, `recursion_limit=6` | `<what happened and what team.log showed>` |
| **Sign-off:** the five tests for your business, pushed to GitHub (`.env` and `team.log` not uploaded) | `<paste outputs>` |
 
## Before Day 9 (Capstone begins)
 
- Create a **Telegram** account if you don't have one.
- Create a **Gmail account for the project** and switch on **2-Step Verification** (tomorrow you'll make an App Password).
Tomorrow your team gets a real front door: customers message it on Telegram.
 
## Troubleshooting
 
| Problem | Fix |
|---|---|
| `ModuleNotFoundError: agents` or `team` | Run `python app.py` from inside the project folder, with all files in the same folder |
| Loops or `GraphRecursionError` on a normal message | The supervisor rules were changed. Compare with Step 4 |
| `GROQ_API_KEY` error | `.env` is missing or misnamed; see the Day 7 setup |
| "FAQ search is using keyword matching" | Harmless: chromadb isn't installed or couldn't load. `pip install chromadb` if you want it |
| `400 ... tool_use_failed` / "Tool choice is required" | Fixed by `check_order` in `agents.py` (retry, then treat as no order). Make sure you copied the latest `agents.py`; look for `sales: order check failed` in `team.log` |
| First run seems stuck on `onnx.tar.gz` | chromadb is downloading a 79 MB model once. Let it finish; don't press Ctrl+C. After that it starts fast |
| Marketing request goes to sales | Start the message with `Owner:` exactly, as the supervisor prompt expects |
| `.env` or `team.log` shows in `git status` | `git rm --cached .env team.log`, then commit |
 
## Limitations
 
- `InMemorySaver` forgets everything when the program stops; later days make it reliable.
- The approval prompt is in the terminal. Day 9 moves customers to Telegram.
- Orders go to a CSV file for now; Day 9 connects Sheets and Gmail.
- Logs contain order details. Never log API keys or full phone numbers.
 
