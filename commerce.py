"""Read-only retrieval over real, historical ESCI product records."""
import hashlib
import html
import json
import math
import re
import uuid
from collections import Counter
from pathlib import Path

DATA = Path(__file__).parent / "data" / "esci"
STOP = set("a an the for with and or of to in on is my i me want need recommend find please".split())


def clean(text):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text or ""))).strip()


def tokens(text):
    return [t for t in re.findall(r"[a-z0-9]+", clean(text).lower()) if t not in STOP]


class Catalog:
    def __init__(self, path=DATA / "products.json"):
        if not path.exists():
            raise RuntimeError("Real catalog missing. Run python3 import_esci.py first.")
        self.products = {p["id"]: p for p in json.loads(path.read_text())}
        self.counts = {pid: Counter(tokens(" ".join(str(p.get(k) or "") for k in
            ("name", "brand", "color", "description", "features")))) for pid, p in self.products.items()}
        self.lengths = {pid: sum(c.values()) for pid, c in self.counts.items()}
        self.avg_length = sum(self.lengths.values()) / max(1, len(self.products))
        self.df = Counter(t for counts in self.counts.values() for t in counts)

    def rank(self, query, method="bm25", candidates=None, limit=5, brand=None, color=None):
        if method not in ("bm25", "overlap"):
            raise ValueError("Unknown ranking method")
        terms = set(tokens(query))
        scores = []
        for pid in self.products if candidates is None else candidates:
            p = self.products[pid]
            if brand and clean(p.get("brand")).casefold() != brand.casefold():
                continue
            if color and clean(p.get("color")).casefold() != color.casefold():
                continue
            counts = self.counts[pid]
            if method == "overlap":
                score = float(len(terms & set(tokens(p["name"]))))
            else:
                score = 0.0
                for term in terms:
                    tf = counts[term]
                    if tf:
                        idf = math.log(1 + (len(self.products) - self.df[term] + 0.5) / (self.df[term] + 0.5))
                        score += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * self.lengths[pid] / self.avg_length))
            if score > 0:
                scores.append((pid, score))
        return sorted(scores, key=lambda x: (-x[1], x[0]))[:limit]

    def view(self, pid):
        if pid not in self.products:
            raise ValueError("Product not found in downloaded catalog")
        p = self.products[pid]
        return {"id": pid, "name": clean(p["name"]), "brand": p["brand"], "color": p["color"],
            "description": clean(p["description"])[:2200] or None,
            "features": clean(p["features"])[:2200] or None,
            "price": None, "stock": None, "currency": None,
            "evidence": {"dataset": p["source_dataset"], "record_id": pid, "locale": p["locale"],
                         "product_url": p["source_url"], "historical_snapshot": True},
            "warning": "Historical product text, not a verified live offer. Price, stock, shipping and returns are not in this dataset."}


_catalog = None


def catalog():
    global _catalog
    if _catalog is None:
        _catalog = Catalog()
    return _catalog


def schema(name, description, properties, required=()):
    return {"type": "function", "function": {"name": name, "description": description,
        "parameters": {"type": "object", "properties": properties,
                       "required": list(required), "additionalProperties": False}}}


NEEDS = {"query": {"type": "string"}, "brand": {"type": "string"}, "color": {"type": "string"},
         "budget_usd": {"type": "integer", "minimum": 0}}
TOOLS = [
    schema("search_products", "Search real historical products with BM25. Brand/color are exact filters. Price and stock are unknown; cannot verify budget fit.",
           dict(NEEDS, limit={"type": "integer", "minimum": 1, "maximum": 8})),
    schema("get_product", "Read source evidence; cite the record ID and link when recommending.",
           {"product_id": {"type": "string"}}, ["product_id"]),
    schema("remember_needs", "Record explicit customer needs. Corrections replace prior values. Budget is remembered but cannot be verified.", NEEDS),
    schema("get_policy", "Report whether a policy is supported by this dataset. Never infer store policy.",
           {"topic": {"type": "string", "enum": ["shipping", "returns", "discounts"]}}, ["topic"]),
    schema("propose_selection", "Prepare a shortlist only when customer selects a product. Not a quote, cart, reservation or purchase.",
           {"product_id": {"type": "string"}}, ["product_id"]),
    schema("handoff", "Request human help for current offers/policies or when customer asks.",
           {"reason": {"type": "string"}}, ["reason"]),
]


def validate(name, args):
    spec = next((t["function"]["parameters"] for t in TOOLS if t["function"]["name"] == name), None)
    if spec is None:
        raise ValueError("Unknown tool")
    if not isinstance(args, dict) or set(args) - set(spec["properties"]):
        raise ValueError("Invalid tool arguments")
    if set(spec["required"]) - set(args):
        raise ValueError("Missing required tool arguments")
    for key, value in args.items():
        field = spec["properties"][key]
        if field["type"] == "integer":
            if type(value) is not int or not field.get("minimum", 0) <= value <= field.get("maximum", 1000000):
                raise ValueError("Invalid integer: " + key)
        elif not isinstance(value, str) or not value.strip() or len(value) > 500:
            raise ValueError("Invalid text: " + key)
        if "enum" in field and value not in field["enum"]:
            raise ValueError("Invalid option: " + key)


def selection_snapshot(product_id):
    p = catalog().view(product_id)
    return {"product_id": product_id, "name": p["name"], "evidence": p["evidence"],
            "record_sha256": hashlib.sha256(json.dumps(catalog().products[product_id], sort_keys=True).encode()).hexdigest(),
            "price": None, "stock": None, "purchasable": False}


def execute(name, args, state):
    validate(name, args)
    if name == "remember_needs":
        state["needs"].update(args)
        return {"needs": state["needs"]}
    if name == "search_products":
        filters = dict(state["needs"], **args)
        query = filters.get("query", "")
        if not query.strip():
            raise ValueError("Ask what product the customer needs, then provide a search query")
        ranked = catalog().rank(query, limit=filters.get("limit", 5),
                                brand=filters.get("brand"), color=filters.get("color"))
        state["stage"] = "recommending"
        return {"products": [dict(catalog().view(pid), score=round(score, 6)) for pid, score in ranked],
                "constraints": filters, "budget_verified": False, "ranking": "bm25",
                "source": "Amazon ESCI historical catalog subset"}
    if name == "get_product":
        return {"product": catalog().view(args["product_id"])}
    if name == "get_policy":
        return {"topic": args["topic"], "status": "not_in_dataset", "policy": None,
                "message": "Current merchant policy is unknown. Verify with the merchant; no policy has been inferred."}
    if name == "propose_selection":
        proposal = selection_snapshot(args["product_id"])
        proposal["proposal_id"] = str(uuid.uuid4())
        state["proposal"] = proposal
        state["stage"] = "awaiting_confirmation"
        return {"proposal": proposal, "requires_confirmation": True}
    state["stage"] = "handoff"
    state["handoff_reason"] = args["reason"]
    return {"handoff_requested": True, "reason": args["reason"], "ticket_created": False}
