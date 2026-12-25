"""Chooses the most reliable and cost effective vendor for each product.

score = price weight x (cheapest usable cost / this cost x 100) + reliability weight x reliability

An offer is usable only when it is the same or a similar product, in stock, sold to resellers one
piece at a time, and its vendor reaches the minimum reliability. A cheap offer from a vendor below
that line therefore never wins.

A "Similar" offer counts only when no usable "Exact" one exists. The reference video compares a
200 ml spray with a 100 ml one and reads a multiple of 7.0; like for like it is 3.5.
"""

from dataclasses import dataclass

MATCHES = ("Exact", "Similar")
RESELLER_PRICES = ("Reseller", "Wholesale", "Login needed")  # the last has no price until you type it in


@dataclass(frozen=True)
class Weights:
    price: float
    reliability: float
    min_reliability: float


def is_eligible(offer: dict, reliability: float | None, weights: Weights) -> bool:
    return (
        bool(offer.get("price"))
        and offer.get("match") in MATCHES
        and offer.get("price_type") in RESELLER_PRICES
        and offer.get("stock") != "Out of stock"
        and (offer.get("min_qty") or 1) <= 1
        and reliability is not None
        and reliability >= weights.min_reliability
    )


def login_cost(offer: dict, reliability: float | None, weights: Weights) -> float | None:
    """The most a vendor whose price is still behind a login should ask: its own public shop price."""
    waiting = offer.get("price_type") == "Login needed" and not offer.get("price")
    as_if_typed = {**offer, "price": offer.get("shop_price")}
    return as_if_typed["price"] if waiting and is_eligible(as_if_typed, reliability, weights) else None


def score_offers(offers: list[dict], reliability: dict[str, float | None], weights: Weights) -> list[dict]:
    """Returns the offers in the same order with eligible, usable, price_score, score and rank filled in."""
    eligible = [is_eligible(offer, reliability.get(offer["vendor"]), weights) for offer in offers]
    has_exact = {o["product_id"] for o, ok in zip(offers, eligible, strict=True) if ok and o["match"] == "Exact"}
    scored = [
        {
            **offer,
            "reliability": reliability.get(offer["vendor"]),
            "eligible": ok,
            "usable": ok and (offer["match"] == "Exact" or offer["product_id"] not in has_exact),
            "price_score": None,
            "score": None,
            "rank": None,
        }
        for offer, ok in zip(offers, eligible, strict=True)
    ]
    by_product: dict[str, list[dict]] = {}
    for offer in scored:
        if offer["usable"]:
            by_product.setdefault(offer["product_id"], []).append(offer)
    for group in by_product.values():
        cheapest = min(offer["price"] for offer in group)
        for offer in group:
            offer["price_score"] = cheapest / offer["price"] * 100
            offer["score"] = weights.price * offer["price_score"] + weights.reliability * offer["reliability"]
        for rank, offer in enumerate(sorted(group, key=lambda o: -o["score"]), start=1):
            offer["rank"] = rank
    return scored


def score_logins(offers: list[dict], reliability: dict[str, float | None], weights: Weights) -> list[dict]:
    """Returns the offers with login_cost, login_score and login_key filled in. The key marks the vendor to log in to
    first: the one that would win if every price behind a login were that vendor's own shop price. This is only a lead,
    so a Similar item may beat an Exact one here."""
    costs = [login_cost(offer, reliability.get(offer["vendor"]), weights) for offer in offers]
    as_if_typed = [{**offer, "price": cost, "match": "Exact"} for offer, cost in zip(offers, costs, strict=True) if cost]
    guesses = iter(score_offers(as_if_typed, reliability, weights))
    scores = [next(guesses)["score"] if cost else None for cost in costs]
    highest: dict[str, float] = {}
    for offer, score in zip(offers, scores, strict=True):
        highest[offer["product_id"]] = max(highest.get(offer["product_id"], 0), score or 0)
    return [
        {**offer, "login_cost": cost, "login_score": score, "login_key": login_key(offer["product_id"]) if score and score == highest[offer["product_id"]] else None}
        for offer, cost, score in zip(offers, costs, scores, strict=True)
    ]


def login_key(product_id: str) -> str:
    return f"{product_id}|login"


def best_offers(scored: list[dict]) -> dict[str, dict]:
    return {offer["product_id"]: offer for offer in scored if offer["rank"] == 1}
