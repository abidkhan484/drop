"""Checks the judgements agents hand in and joins them to the figures the scripts read.

Agents decide, scripts carry the numbers: a decision may name an item and say what to do with it, and
any price, sales figure or link in it is refused. Every item needs a decision, so nothing is dropped quietly.
"""

import json
import re
from collections import defaultdict
from pathlib import Path

MATCHES = ("Exact", "Similar", "Different")
SIMILAR_PER_VENDOR = 2
PICK_KEYS = {"id", "keep", "name", "variant", "search_terms", "solves", "why", "reason", "same_as"}
MATCH_KEYS = {"id", "match", "note"}
NOT_TEXT = {"keep", "search_terms"}
MONEY = r"tk|bdt|inr|pkr|lkr|npr|usd|taka|rupees?|dollars?|(?-i:Rs|rs)"  # RS 2000 is a model
SHOPS = r"shopbase|nittoz|mohasagor|bbazar|daraz|amazon"
FIGURE = re.compile("|".join((
    rf"[৳₹₨$]\s*\d|(?:\b(?:{MONEY})[.:]?|টাকা)\s*\d",  # ৳160, Tk. 160
    rf"\d[\d,.]*\s*(?:k|হাজার)?[\s-]*(?:৳|টাকা|/-|(?:{MONEY})\b)",  # 160 taka, 1.5k tk, 160/-
    rf"\b(?:price|priced|costs?|profit|multiple)\s*(?:is|of|at|about|only|:)?\s*\d|\d[\d,.]*\s+(?:at|on|from)\s+(?:{SHOPS})",  # costs 160, 160 at Nittoz
    r"\d\s*%\s*(?:off|discount|margin|profit|cheaper)|\d\.\d+\s?x\b",  # 60% margin, 3.1x
    r"\d[\d,.]*\s*k?\+?\s*(?:(?:pcs|pieces|units)\s+)?sold\b(?!\s+(?:sep|as|in|together))",  # 1.2K sold, but not: 2 sold as a pair
    r"\bsold\s+(?:over\s+|about\s+|more than\s+)?\d[\d,.]*(?!\d|\s*(?:to|in|per|pcs|pieces?)\b)",  # sold 4,000, but not: sold 2 to a pack
    r"\d[\d,.]*\s*k?\+?\s*(?:(?:sales|orders|units|pcs|pieces)\s+)?(?:a|per|/|last|this|in the last)\s*month|\b(?:sales|orders)\s+of\s+\d",  # 400 a month
    r"\d[^.,;]{0,12}বিক্রি|বিক্রি[^.,;]{0,12}\d",
    r"https?://|\bwww\.|\b[\w-]+\.(?:com|net|org|shop|store|bd|pk|lk|np)\b|\bamazon\.\w",
)), re.IGNORECASE)


class Rejected(Exception):
    def __init__(self, problems: list[str]):
        super().__init__("\n".join(f"- {p}" for p in problems))
        self.problems = problems


def read(path: Path):
    """What an agent wrote to a file."""
    try:
        return json.loads(path.read_text())
    except OSError as error:
        raise Rejected([f"{path} cannot be read: {error.strerror}. Write it first."]) from None
    except ValueError as error:
        raise Rejected([f"{path} is not valid JSON: {error}"]) from None


def figure_in(item_id, key: str, value) -> list[str]:
    """The problem, if a text holds a price, a sales figure or a link."""
    found = FIGURE.search(str(value))
    return [f"{item_id}: take {found[0]!r} out of {key}. The workbook adds prices, sales and links itself."] if found else []


def _by_id(items: list[dict], decisions, allowed: set[str]) -> tuple[dict[str, dict], list[str]]:
    if not isinstance(decisions, list) or not all(isinstance(d, dict) for d in decisions):
        raise Rejected(["The file must hold a JSON list of objects, one per item."])
    known, problems, chosen = {item["id"] for item in items}, [], {}
    for d in decisions:
        item_id = d.get("id")
        usable = {key: value for key, value in d.items() if key in NOT_TEXT or isinstance(value, str)}
        if not isinstance(item_id, str) or item_id not in known:
            problems.append(f"{item_id!r} is not in the list you were given. Copy ids exactly.")
        elif item_id in chosen:
            problems.append(f"{item_id} is decided twice.")
        else:
            chosen[item_id] = usable
        if extra := set(d) - allowed:
            problems.append(f"{item_id}: remove {', '.join(sorted(extra))}. Only {', '.join(sorted(allowed))} are accepted.")
        for key, value in d.items():
            if key not in usable and value is not None:
                problems.append(f"{item_id}: {key} must be text.")
            if key != "id":
                problems += figure_in(item_id, key, value)
    problems += [f"{missing} has no decision." for missing in (i["id"] for i in items) if missing not in chosen]
    return chosen, problems


def apply_picks(candidates: list[dict], decisions, limit: int) -> tuple[list[dict], list[dict]]:
    """Returns (kept products, skipped items)."""
    chosen, problems = _by_id(candidates, decisions, PICK_KEYS)
    kept, skipped = [], []
    for item in candidates:
        d = chosen.get(item["id"])
        if d is None:
            continue
        if d.get("keep") is True:
            if d.get("same_as"):
                problems.append(f"{item['id']}: keep it, or name the item it is the same as. It cannot be both.")
            for key, need in (("name", "a short generic name"), ("solves", "the problem it solves"), ("why", "why it was picked")):
                if not str(d.get(key) or "").strip():
                    problems.append(f"{item['id']}: add {key} ({need}).")
            terms = d.get("search_terms")
            if not isinstance(terms, list) or not 2 <= len(terms) <= 5 or not all(isinstance(t, str) and t.strip() for t in terms):
                problems.append(f"{item['id']}: search_terms must be 2 to 5 short phrases a Bangladeshi shop would use.")
            kept.append({**item, **{k: d[k] for k in ("name", "search_terms", "solves", "why") if k in d},
                         "variant": d.get("variant") or item.get("variant") or "Standard"})
        elif d.get("keep") is False:
            twin_of = d.get("same_as")
            if twin_of and (twin_of not in chosen or twin_of == item["id"]):
                problems.append(f"{item['id']}: same_as must be the id of another item in your list.")
            if not twin_of and not str(d.get("reason") or "").strip():
                problems.append(f"{item['id']}: say in reason why it is skipped.")
            skipped.append({**item, "reason": d.get("reason") or f"Same item as {twin_of}", "same_as": twin_of})
        else:
            problems.append(f"{item['id']}: keep must be true or false.")
    if len(kept) > limit:
        problems.append(f"{len(kept)} kept, but the limit is {limit}. Keep the strongest.")
    twins = {item["id"]: item["same_as"] for item in skipped if item["same_as"]}
    problems += [f"{t}: same_as leads round in a circle. Keep one of these items." for t in twins if _original(t, twins) in twins]
    if problems:
        raise Rejected(problems)
    for item in kept:
        item["twins"] = [t for t in skipped if _original(t["id"], twins) == item["id"] and t["currency"] == item["currency"]]
    return kept, skipped


def _original(item_id: str, twins: dict[str, str]) -> str:
    """Follows 'same as' from item to item until one that is not a twin itself."""
    seen = set()
    while item_id in twins and item_id not in seen:
        seen.add(item_id)
        item_id = twins[item_id]
    return item_id


def closest(offers: list[dict], checked: bool = True) -> list[dict]:
    """Of each vendor its Exact listings, or else its first few Similar ones. More of them only hide the ones that count.

    A vendor whose prices are behind a login also keeps its cheapest one: that is the best reason to log in there.
    Before the second check the Similar ones stay beside an Exact one, because the check may still strike that one out."""
    similar = defaultdict(list)
    for offer in offers:
        similar[offer["vendor"]] += [offer] if offer["match"] == "Similar" else []
    kept = {o["listing_id"] for o in offers if o["match"] == "Exact"}
    settled = {o["vendor"] for o in offers if checked and o["match"] == "Exact" and o.get("stock") != "Out of stock"}
    for vendor in similar.keys() - settled:
        behind_login = [o for o in similar[vendor] if o["price_type"] == "Login needed" and o["shop_price"]]
        cheapest = sorted(behind_login, key=lambda o: o["shop_price"])[:1]
        kept |= {o["listing_id"] for o in similar[vendor][:SIMILAR_PER_VENDOR] + cheapest}
    return [o for o in offers if o["listing_id"] in kept]


def apply_matches(product_id: str, listings: list[dict], decisions) -> list[dict]:
    """Returns the listings as vendor offers, in the order of the decisions. Different ones are left out."""
    chosen, problems = _by_id(listings, decisions, MATCH_KEYS)
    offers, by_id = [], {item["id"]: item for item in listings}
    for item_id, d in chosen.items():
        item = by_id[item_id]
        if d.get("match") not in MATCHES:
            problems.append(f"{item['id']}: match must be one of {', '.join(MATCHES)}.")
        elif d["match"] == "Similar" and not str(d.get("note") or "").strip():
            problems.append(f"{item['id']}: for Similar, say in note what differs (size, material, power, pieces).")
        elif d["match"] != "Different":
            note = " ".join(n for n in (d.get("note"), item.get("note")) if n)
            offers.append({**item, "listing_id": item["id"], "product_id": product_id, "match": d["match"], "note": note})
    if problems:
        raise Rejected(problems)
    return offers
