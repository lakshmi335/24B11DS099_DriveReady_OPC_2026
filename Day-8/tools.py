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
