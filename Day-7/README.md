# my-ai-workforce: Day 7 (VS Code, hand-offs and owner approval)

**AI Agents Workshop · Level 3 · Day 7 · Case study: Sweet Crumbs Home Bakery**

Day 6's router sent orders straight to an agent that saved them. The owner now wants control:
**"Nothing is saved or confirmed until I say yes."** This project moves the work from Colab into VS Code and
builds a two-part system with an owner approval step.

```
START -> sales -> owner_approval --yes--> operations -> END
                                  \--no---> decline    -> END
```

| Node | Job |
|---|---|
| `sales` | Sales & Support: reads the customer's message and prepares a checked draft order with a total |
| `owner_approval` | Pauses the graph with `interrupt()` and waits for the owner's yes or no |
| `operations` | Saves the order to `data/orders.csv` and confirms (only after a yes) |
| `decline` | Sends a polite reply; nothing is saved |

```mermaid
flowchart TD
    S([START]) --> A[sales<br/>draft order + total]
    A --> O{owner_approval<br/>interrupt}
    O -->|yes| P[operations<br/>save + confirm]
    O -->|no| D[decline<br/>polite reply]
    P --> E([END])
    D --> E
```

## Project structure

```
Agentic-AI/
├── app.py              # run this: python app.py
├── graph.py            # state, nodes, edges (LangGraph)
├── tools.py            # llm, MENU, saving orders
├── requirements.txt    # the libraries this project needs
├── .env                # GROQ_API_KEY=...   (secret, never uploaded)
├── .gitignore          # tells Git what NOT to upload
└── data/               # orders.csv is created here
```

---

## Step 1. Create the project folder

1. Create an empty folder named `my-ai-workforce`.
2. In VS Code choose **File → Open Folder** and select it.
3. Open the terminal with **View → Terminal**. Run every command below from inside this folder.

## Step 2. Create `.gitignore`, `requirements.txt` and `.env` first

Do this **before** the first commit so secrets never reach GitHub.

**`.gitignore`**
```
.env
.venv/
__pycache__/
data/chroma/
credentials.json
```

**`requirements.txt`**
```
langchain
langchain-groq
langgraph
chromadb
python-dotenv
pydantic
```

**`.env`** (your real key; never uploaded)

```
GROQ_API_KEY=your-real-key
```

(`.env.example` in this folder is a safe template you can copy.) Also create an empty folder named `data`.

## Step 3. Create and switch on the virtual environment

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows
source .venv/bin/activate         # Mac / Linux
pip install -r requirements.txt
```

When it is switched on, the terminal line starts with `(.venv)`.

## Step 4. `tools.py`: the model, the menu and saving

```python
import csv, os
from dotenv import load_dotenv
from langchain_groq import ChatGroq

load_dotenv()                                   # reads GROQ_API_KEY from .env
llm = ChatGroq(model="openai/gpt-oss-20b", temperature=0.2, max_retries=3)

MENU = {"plum cake": 500, "chocolate cake": 650, "cupcake": 80}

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

Approved orders go into `data/orders.csv`. On Day 9 they move to Google Sheets.

## Step 5. `graph.py`: state, nodes and the approval step

```python
from typing import Literal
from typing_extensions import TypedDict
from pydantic import BaseModel, Field
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import interrupt
from tools import llm, MENU, save_order

class Order(BaseModel):
    """A cake order taken from a customer's message."""
    name: str = Field(description="Customer's first name")
    item: Literal["plum cake", "chocolate cake", "cupcake"] = Field(description="Menu item")
    qty: int = Field(description="How many", ge=1)
    date: str = Field(description="Pickup date as the customer said it")
    eggless: bool = Field(description="True if the customer asked for eggless")

class BakeryState(TypedDict, total=False):
    message: str
    order: dict
    approved: bool
    reply: str

extractor = llm.with_structured_output(Order)

def sales(state: BakeryState) -> dict:                 # Sales & Support: prepare a draft
    order = extractor.invoke(state["message"])
    return {"order": {**order.model_dump(), "total": MENU[order.item] * order.qty}}

def owner_approval(state: BakeryState) -> dict:        # pause and ask the owner
    decision = interrupt({"question": "Approve this order?", "order": state["order"]})
    return {"approved": str(decision).strip().lower() in ("yes", "y")}

def operations(state: BakeryState) -> dict:            # Operations: save only after a yes
    o = state["order"]
    save_order(o)
    return {"reply": f"Confirmed, {o['name']}! {o['qty']} x {o['item']} for {o['date']}, Rs {o['total']}."}

def decline(state: BakeryState) -> dict:
    return {"reply": "Sorry, we can't confirm this order right now. The owner will contact you shortly."}

def after_approval(state: BakeryState) -> str:
    return "operations" if state["approved"] else "decline"

builder = StateGraph(BakeryState)
builder.add_node("sales", sales)
builder.add_node("owner_approval", owner_approval)
builder.add_node("operations", operations)
builder.add_node("decline", decline)
builder.add_edge(START, "sales")
builder.add_edge("sales", "owner_approval")
builder.add_conditional_edges("owner_approval", after_approval,
                              {"operations": "operations", "decline": "decline"})
builder.add_edge("operations", END)
builder.add_edge("decline", END)
graph = builder.compile(checkpointer=InMemorySaver())
```

What to notice:

- **Hand-off:** `sales` writes the `order` key (checked by Pydantic); `operations` reads it and trusts its shape.
- **Checkpointer:** `InMemorySaver()` saves the state after every step, which lets the graph pause and resume.
- **`interrupt()`:** pauses the graph inside `owner_approval` and hands the question to your program.
- **Safety in the graph's shape:** the only edge to `operations` comes from `owner_approval`.
- **Saving is its own node,** after the interrupt, never inside the approval node.

## Step 6. `app.py`: run it from the terminal

```python
import uuid
from langgraph.types import Command
from graph import graph

while True:
    msg = input("\nCustomer (or 'quit'): ").strip()
    if msg.lower() == "quit":
        break
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}   # one thread per order
    try:
        result = graph.invoke({"message": msg}, config)
        if "__interrupt__" in result:
            order = result["__interrupt__"][0].value["order"]
            print(f"OWNER, approve? {order['name']} · {order['qty']} x {order['item']} · "
                  f"{order['date']} · eggless={order['eggless']} · Rs {order['total']}")
            answer = input("yes / no: ")
            result = graph.invoke(Command(resume=answer), config)
        print("Bot:", result["reply"])
    except Exception as e:
        print("Bot: Sorry, I couldn't read that order. Please send name, item, quantity and date.")
        print("   (error:", e, ")")
```

- One new `thread_id` per order.
- The result contains `"__interrupt__"` when the graph is waiting for the owner.
- `Command(resume=answer)` with the **same config** continues the paused run.

## Step 7. Run and test it like the owner

```bash
python app.py
```

| Send | Owner answers | Expected |
|---|---|---|
| `I'm Ravi, 2 eggless plum cakes for 24 Dec` | `yes` | "Confirmed, Ravi! 2 x plum cake for 24 Dec, Rs 1000." and a new row in `data/orders.csv` |
| Another order | `no` | The polite decline, and `data/orders.csv` does **not** change |
| `3 donuts for Friday` | (not asked) | Pydantic stops it before the owner is asked: "Sorry, I couldn't read that order..." |

Example owner prompt:

```
OWNER, approve? Ravi · 2 x plum cake · 24 Dec · eggless=True · Rs 1000
yes / no:
```

> Sales & Support here is a simple extraction step, so a message with missing details goes to the error message.
> On Day 8 it becomes a full agent that asks for missing details and works under a supervisor.

## Step 8. Push to GitHub and check the secret stayed home

```bash
git init
git add .
git status                       # .env and .venv must NOT be listed
git commit -m "Day 7: owner approval graph"
git branch -M main
git remote add origin https://github.com/<your-username>/my-ai-workforce.git
git push -u origin main
```

On GitHub, check that `.env` is **not** in the file list.

---

## Your 50% (fill in for your own business)

| Task | My answer |
|---|---|
| **Project:** folder, `.gitignore`, `.env`, `.venv`, pushed to GitHub | `<repo link>` |
| **Split:** one sentence for each role | Role 1 (talks to the customer): `<...>` · Role 2 (records or acts): `<...>` |
| **Hand-off:** the Pydantic model that crosses between them | `<paste your model>` |
| **Approval:** four-node graph, yes and no paths tested | `<paste output>` |
| **Break it on purpose** | see below |

### Break it on purpose

1. In `graph.py`, move `save_order(...)` **above** `interrupt(...)` inside `owner_approval`.
2. Run `python app.py`, send one order and approve it.
3. Count the rows in `data/orders.csv`.
4. Explain what happened, then move it back.

**What to expect:** the node runs again from its first line when the graph resumes, so the order is saved twice
(and it is saved before the owner has decided, so even a "no" leaves a record).

## Before Day 8: three roles

Task: write a one-line job for three roles: one that brings customers in (marketing), one that talks to them
(sales and support) and one that records and delivers (operations). Tomorrow they become three agents under one supervisor.

### Sweet Crumbs Home Bakery (case study)

| Role | One-line job | Tools it will need | Needs the owner's yes? |
|---|---|---|---|
| **Marketing** | Brings customers in: drafts festival offers and social posts (e.g. Christmas plum cake) for the owner to see before anything is posted. | `get_price`, menu, draft-post | Yes, before posting |
| **Sales & Support** | Talks to customers: answers menu, price, hours and FAQ questions, and takes orders as a checked draft (Day 7's `sales` step, now a full agent that asks for missing details). | `get_price`, `is_open`, `search_faq` | Yes, before an order is confirmed |
| **Operations** | Records and delivers: saves approved orders, confirms them to the customer and keeps track of pickup dates. | `save_order` | Only acts after approval |

### Your own business

Copy this table into your README and fill in one line per role.

| Role | One-line job | Tools it will need | Needs the owner's yes? |
|---|---|---|---|
| **Marketing** | `<how it brings customers in>` | `<...>` | `<...>` |
| **Sales & Support** | `<how it talks to customers>` | `<...>` | `<...>` |
| **Operations** | `<how it records and delivers>` | `<...>` | `<...>` |

### How they fit tomorrow

```mermaid
flowchart TD
    S([START]) --> V{supervisor}
    V -->|bring customers in| M[Marketing]
    V -->|talk to a customer| T[Sales & Support]
    V -->|record or deliver| O[Operations]
    M --> A{owner_approval}
    T --> A
    A -->|yes| O
    A -->|no| D[decline]
    O --> E([END])
    D --> E
```

Rule to keep from today: the only path to anything that saves, sends or posts goes through the owner's approval.

## Troubleshooting

| Problem | Fix |
|---|---|
| `ModuleNotFoundError` | Switch on `.venv` and run `pip install -r requirements.txt` |
| API key error | `.env` is missing, misnamed (not `.env.txt`), or not in the project folder |
| `.env` shows in `git status` | Run `git rm --cached .env`, then commit again |
| Pause doesn't resume | Use the same `config` (same `thread_id`) for both `invoke` calls |

## Limitations

- `InMemorySaver` forgets everything when the program stops; real deployments use a database-backed checkpointer.
- Orders are saved to a CSV file for now.
# my-ai-workforce: Day 7 (VS Code, hand-offs and owner approval)

**AI Agents Workshop · Level 3 · Day 7 · Case study: Sweet Crumbs Home Bakery**

Day 6's router sent orders straight to an agent that saved them. The owner now wants control:
**"Nothing is saved or confirmed until I say yes."** This project moves the work from Colab into VS Code and
builds a two-part system with an owner approval step.

```
START -> sales -> owner_approval --yes--> operations -> END
                                  \--no---> decline    -> END
```

| Node | Job |
|---|---|
| `sales` | Sales & Support: reads the customer's message and prepares a checked draft order with a total |
| `owner_approval` | Pauses the graph with `interrupt()` and waits for the owner's yes or no |
| `operations` | Saves the order to `data/orders.csv` and confirms (only after a yes) |
| `decline` | Sends a polite reply; nothing is saved |

```mermaid
flowchart TD
    S([START]) --> A[sales<br/>draft order + total]
    A --> O{owner_approval<br/>interrupt}
    O -->|yes| P[operations<br/>save + confirm]
    O -->|no| D[decline<br/>polite reply]
    P --> E([END])
    D --> E
```

## Project structure

```
my-ai-workforce/
├── app.py              # run this: python app.py
├── graph.py            # state, nodes, edges (LangGraph)
├── tools.py            # llm, MENU, saving orders
├── requirements.txt    # the libraries this project needs
├── .env                # GROQ_API_KEY=...   (secret, never uploaded)
├── .gitignore          # tells Git what NOT to upload
└── data/               # orders.csv is created here
```

---

## Step 1. Create the project folder

1. Create an empty folder named `my-ai-workforce`.
2. In VS Code choose **File → Open Folder** and select it.
3. Open the terminal with **View → Terminal**. Run every command below from inside this folder.

## Step 2. Create `.gitignore`, `requirements.txt` and `.env` first

Do this **before** the first commit so secrets never reach GitHub.

**`.gitignore`**
```
.env
.venv/
__pycache__/
data/chroma/
credentials.json
```

**`requirements.txt`**
```
langchain
langchain-groq
langgraph
chromadb
python-dotenv
pydantic
```

**`.env`** (your real key; never uploaded)

```
GROQ_API_KEY=your-real-key
```

(`.env.example` in this folder is a safe template you can copy.) Also create an empty folder named `data`.

## Step 3. Create and switch on the virtual environment

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows
source .venv/bin/activate         # Mac / Linux
pip install -r requirements.txt
```

When it is switched on, the terminal line starts with `(.venv)`.

## Step 4. `tools.py`: the model, the menu and saving

```python
import csv, os
from dotenv import load_dotenv
from langchain_groq import ChatGroq

load_dotenv()                                   # reads GROQ_API_KEY from .env
llm = ChatGroq(model="openai/gpt-oss-20b", temperature=0.2, max_retries=3)

MENU = {"plum cake": 500, "chocolate cake": 650, "cupcake": 80}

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

Approved orders go into `data/orders.csv`. On Day 9 they move to Google Sheets.

## Step 5. `graph.py`: state, nodes and the approval step

```python
from typing import Literal
from typing_extensions import TypedDict
from pydantic import BaseModel, Field
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import interrupt
from tools import llm, MENU, save_order

class Order(BaseModel):
    """A cake order taken from a customer's message."""
    name: str = Field(description="Customer's first name")
    item: Literal["plum cake", "chocolate cake", "cupcake"] = Field(description="Menu item")
    qty: int = Field(description="How many", ge=1)
    date: str = Field(description="Pickup date as the customer said it")
    eggless: bool = Field(description="True if the customer asked for eggless")

class BakeryState(TypedDict, total=False):
    message: str
    order: dict
    approved: bool
    reply: str

extractor = llm.with_structured_output(Order)

def sales(state: BakeryState) -> dict:                 # Sales & Support: prepare a draft
    order = extractor.invoke(state["message"])
    return {"order": {**order.model_dump(), "total": MENU[order.item] * order.qty}}

def owner_approval(state: BakeryState) -> dict:        # pause and ask the owner
    decision = interrupt({"question": "Approve this order?", "order": state["order"]})
    return {"approved": str(decision).strip().lower() in ("yes", "y")}

def operations(state: BakeryState) -> dict:            # Operations: save only after a yes
    o = state["order"]
    save_order(o)
    return {"reply": f"Confirmed, {o['name']}! {o['qty']} x {o['item']} for {o['date']}, Rs {o['total']}."}

def decline(state: BakeryState) -> dict:
    return {"reply": "Sorry, we can't confirm this order right now. The owner will contact you shortly."}

def after_approval(state: BakeryState) -> str:
    return "operations" if state["approved"] else "decline"

builder = StateGraph(BakeryState)
builder.add_node("sales", sales)
builder.add_node("owner_approval", owner_approval)
builder.add_node("operations", operations)
builder.add_node("decline", decline)
builder.add_edge(START, "sales")
builder.add_edge("sales", "owner_approval")
builder.add_conditional_edges("owner_approval", after_approval,
                              {"operations": "operations", "decline": "decline"})
builder.add_edge("operations", END)
builder.add_edge("decline", END)
graph = builder.compile(checkpointer=InMemorySaver())
```

What to notice:

- **Hand-off:** `sales` writes the `order` key (checked by Pydantic); `operations` reads it and trusts its shape.
- **Checkpointer:** `InMemorySaver()` saves the state after every step, which lets the graph pause and resume.
- **`interrupt()`:** pauses the graph inside `owner_approval` and hands the question to your program.
- **Safety in the graph's shape:** the only edge to `operations` comes from `owner_approval`.
- **Saving is its own node,** after the interrupt, never inside the approval node.

## Step 6. `app.py`: run it from the terminal

```python
import uuid
from langgraph.types import Command
from graph import graph

while True:
    msg = input("\nCustomer (or 'quit'): ").strip()
    if msg.lower() == "quit":
        break
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}   # one thread per order
    try:
        result = graph.invoke({"message": msg}, config)
        if "__interrupt__" in result:
            order = result["__interrupt__"][0].value["order"]
            print(f"OWNER, approve? {order['name']} · {order['qty']} x {order['item']} · "
                  f"{order['date']} · eggless={order['eggless']} · Rs {order['total']}")
            answer = input("yes / no: ")
            result = graph.invoke(Command(resume=answer), config)
        print("Bot:", result["reply"])
    except Exception as e:
        print("Bot: Sorry, I couldn't read that order. Please send name, item, quantity and date.")
        print("   (error:", e, ")")
```

- One new `thread_id` per order.
- The result contains `"__interrupt__"` when the graph is waiting for the owner.
- `Command(resume=answer)` with the **same config** continues the paused run.

## Step 7. Run and test it like the owner

```bash
python app.py
```

| Send | Owner answers | Expected |
|---|---|---|
| `I'm Ravi, 2 eggless plum cakes for 24 Dec` | `yes` | "Confirmed, Ravi! 2 x plum cake for 24 Dec, Rs 1000." and a new row in `data/orders.csv` |
| Another order | `no` | The polite decline, and `data/orders.csv` does **not** change |
| `3 donuts for Friday` | (not asked) | Pydantic stops it before the owner is asked: "Sorry, I couldn't read that order..." |

Example owner prompt:

```
OWNER, approve? Ravi · 2 x plum cake · 24 Dec · eggless=True · Rs 1000
yes / no:
```

> Sales & Support here is a simple extraction step, so a message with missing details goes to the error message.
> On Day 8 it becomes a full agent that asks for missing details and works under a supervisor.

## Step 8. Push to GitHub and check the secret stayed home

```bash
git init
git add .
git status                       # .env and .venv must NOT be listed
git commit -m "Day 7: owner approval graph"
git branch -M main
git remote add origin https://github.com/<your-username>/my-ai-workforce.git
git push -u origin main
```

On GitHub, check that `.env` is **not** in the file list.

---

## Your 50% (fill in for your own business)

| Task | My answer |
|---|---|
| **Project:** folder, `.gitignore`, `.env`, `.venv`, pushed to GitHub | `<repo link>` |
| **Split:** one sentence for each role | Role 1 (talks to the customer): `<...>` · Role 2 (records or acts): `<...>` |
| **Hand-off:** the Pydantic model that crosses between them | `<paste your model>` |
| **Approval:** four-node graph, yes and no paths tested | `<paste output>` |
| **Break it on purpose** | see below |

### Break it on purpose

1. In `graph.py`, move `save_order(...)` **above** `interrupt(...)` inside `owner_approval`.
2. Run `python app.py`, send one order and approve it.
3. Count the rows in `data/orders.csv`.
4. Explain what happened, then move it back.

**What to expect:** the node runs again from its first line when the graph resumes, so the order is saved twice
(and it is saved before the owner has decided, so even a "no" leaves a record).

## Before Day 8: three roles

Task: write a one-line job for three roles: one that brings customers in (marketing), one that talks to them
(sales and support) and one that records and delivers (operations). Tomorrow they become three agents under one supervisor.

### Sweet Crumbs Home Bakery (case study)

| Role | One-line job | Tools it will need | Needs the owner's yes? |
|---|---|---|---|
| **Marketing** | Brings customers in: drafts festival offers and social posts (e.g. Christmas plum cake) for the owner to see before anything is posted. | `get_price`, menu, draft-post | Yes, before posting |
| **Sales & Support** | Talks to customers: answers menu, price, hours and FAQ questions, and takes orders as a checked draft (Day 7's `sales` step, now a full agent that asks for missing details). | `get_price`, `is_open`, `search_faq` | Yes, before an order is confirmed |
| **Operations** | Records and delivers: saves approved orders, confirms them to the customer and keeps track of pickup dates. | `save_order` | Only acts after approval |

### Your own business

Copy this table into your README and fill in one line per role.

| Role | One-line job | Tools it will need | Needs the owner's yes? |
|---|---|---|---|
| **Marketing** | `<how it brings customers in>` | `<...>` | `<...>` |
| **Sales & Support** | `<how it talks to customers>` | `<...>` | `<...>` |
| **Operations** | `<how it records and delivers>` | `<...>` | `<...>` |

### How they fit tomorrow

```mermaid
flowchart TD
    S([START]) --> V{supervisor}
    V -->|bring customers in| M[Marketing]
    V -->|talk to a customer| T[Sales & Support]
    V -->|record or deliver| O[Operations]
    M --> A{owner_approval}
    T --> A
    A -->|yes| O
    A -->|no| D[decline]
    O --> E([END])
    D --> E
```

Rule to keep from today: the only path to anything that saves, sends or posts goes through the owner's approval.

## Troubleshooting

| Problem | Fix |
|---|---|
| `ModuleNotFoundError` | Switch on `.venv` and run `pip install -r requirements.txt` |
| API key error | `.env` is missing, misnamed (not `.env.txt`), or not in the project folder |
| `.env` shows in `git status` | Run `git rm --cached .env`, then commit again |
| Pause doesn't resume | Use the same `config` (same `thread_id`) for both `invoke` calls |

## Limitations

- `InMemorySaver` forgets everything when the program stops; real deployments use a database-backed checkpointer.
- Orders are saved to a CSV file for now.
