"""Turns collected data into the values shown in each workbook tab."""

from dataclasses import dataclass, field, replace

from dropship.pricing import average_multiple, est_revenue, own_price_range, rank_for_launch, selling_multiple
from dropship.vendors import Weights, best_offers, login_key, score_logins, score_offers

MONEY_COMPLAINTS = "money complaints"
SIMILAR_ITEM = " (similar item)"


@dataclass(frozen=True)
class Settings:
    fx_to_bdt: dict[str, float]
    fx_note: str
    own_low: float
    own_high: float
    band_low: float
    band_high: float
    weights: Weights


@dataclass
class Research:
    """Everything one run collected."""

    run_id: str
    settings: Settings
    products: list[dict]
    offers: list[dict]
    platforms: list[dict]
    skipped: list[dict] = field(default_factory=list)
    log: list[dict] = field(default_factory=list)


def offer_rows(research: Research) -> list[dict]:
    names = {p["id"]: p for p in research.products}
    reliability = {p["name"]: p.get("reliability") for p in research.platforms}
    delivery = {p["name"]: p.get("delivery") for p in research.platforms}
    warned = {p["name"] for p in research.platforms if p.get("money_complaints")}
    kept = [o for o in research.offers if o["product_id"] in names]
    order = {pid: i for i, pid in enumerate(names)}
    kept.sort(key=lambda o: (order[o["product_id"]], o.get("price") is None, o.get("price") or 0))
    rows = score_logins(score_offers(kept, reliability, research.settings.weights), reliability, research.settings.weights)
    for row in rows:
        product = names[row["product_id"]]
        row["product"] = product["name"]
        row["delivery"] = row.get("delivery") or delivery.get(row["vendor"])
        row["eligible"] = "Yes" if row["eligible"] else "No"
        row["usable"] = "Yes" if row["usable"] else "No"
        row["rank_key"] = f"{row['product_id']}|{row['rank'] or ''}"
        row["cheapness"] = 1 / row["price"] if row["usable"] == "Yes" else 0
        row["login_score"] = row["login_score"] or 0
        row["login_cheapness"] = 1 / row["login_cost"] if row["login_score"] else 0
        row["vendor_label"] = f"{row['vendor']} ({MONEY_COMPLAINTS})" if row["vendor"] in warned else row["vendor"]
        row["login_label"] = row["vendor_label"] + ("" if row["match"] == "Exact" else SIMILAR_ITEM)
    return rows


def product_rows(research: Research, offers: list[dict]) -> list[dict]:
    settings = research.settings
    best = best_offers(offers)
    rows = []
    for product in research.products:
        offer = best.get(product["id"])
        price_bdt = None
        if product.get("price") is not None:
            price_bdt = product["price"] * settings.fx_to_bdt[product["currency"]]
        cost = offer["price"] if offer else None
        login_row = next((i for i, o in enumerate(offers, 1) if o["login_key"] == login_key(product["id"])), None)
        login = offers[login_row - 1] if login_row else None
        sellers = [product, *product.get("twins", [])]
        top_price = max((s["price"] for s in sellers if s.get("price")), default=None)
        top_bdt = top_price * settings.fx_to_bdt[product["currency"]] if top_price else None
        own_low, own_high = own_price_range(cost, settings.own_low, settings.own_high) if cost else (None, None)
        in_band = None
        if cost:
            # The video sells a 54-rupee spray for up to 499 because rival shops do, so the market price stretches the range.
            top = max(own_high, product.get("market_price") or 0)
            in_band = "Yes" if top >= settings.band_low and own_low <= settings.band_high else "No"
        rows.append(
            {
                **product,
                "price_bdt": price_bdt,
                "revenue": est_revenue(product.get("sales_30d"), price_bdt),
                "vendor_row": offers.index(offer) + 1 if offer else None,
                "vendor": offer["vendor_label"] if offer else None,
                "vendor_shop_price": offer.get("shop_price") if offer else None,
                "supplier_url": offer["url"] if offer else None,
                "match": offer["match"] if offer else None,
                "match_note": offer.get("note") if offer else None,
                "cost": cost,
                "reliability": offer["reliability"] if offer else None,
                "second_check": offer.get("second_check") if offer else None,
                "compared": sum(1 for o in offers if o["product_id"] == product["id"] and o["usable"] == "Yes"),
                "waiting": sum(
                    1 for o in offers if o["product_id"] == product["id"] and o["price_type"] == "Login needed" and o["match"] != "Different" and not o.get("price")),
                "login_row": login_row,
                "login_vendor": login["login_label"] if login else None,
                "login_cost": login["login_cost"] if login else None,
                "login_note": login.get("note") if login and login["match"] == "Similar" else None,
                "login_multiple": selling_multiple(price_bdt, login["login_cost"]) if login else None,
                "multiple": selling_multiple(price_bdt, cost),
                "market_multiple": selling_multiple(product.get("market_price"), cost),
                "sellers": len(sellers),
                "all_sales": sum(s.get("sales_30d") or 0 for s in sellers) or None,
                "top_price": top_price,
                "top_bdt": top_bdt,
                "top_multiple": selling_multiple(top_bdt, cost),
                "own_low": own_low,
                "own_high": own_high,
                "in_band": in_band,
            }
        )
    launch = rank_for_launch({row["id"]: row["multiple"] for row in rows})
    for row in rows:
        row["launch_order"] = launch.index(row["id"]) + 1 if row["id"] in launch else None
        row["above_average"] = None if row["multiple"] is None else ("Yes" if row["id"] in launch else "No")
        # Below your own lowest markup you would have to charge more than the best seller, or than the cheapest shop in
        # Bangladesh that sells the same item. A vendor's item that differs can be a cheaper one, which makes the
        # multiple look better than it is.
        thin = min((m for m in (row["multiple"], row["market_multiple"]) if m), default=0) < settings.own_low
        beats_average = "Thin margin" if thin else "Launch" if row["match"] == "Exact" else "Check the item"
        priced = {"Yes": beats_average, "No": "Below average"}.get(row["above_average"])
        row["status"] = priced or ("Price behind a login" if row["waiting"] else "No vendor found")
    return rows


def best_first(research: Research) -> Research:
    """The same research with the best products on top: by multiple, then by the multiple after a login, then by sales."""

    def order(row: dict) -> tuple:
        return -(row["multiple"] or 0), -(row["login_multiple"] or 0), -(row["sales_30d"] or 0)

    products = {p["id"]: p for p in research.products}
    return replace(research, products=[products[row["id"]] for row in sorted(product_rows(research, offer_rows(research)), key=order)])


def average_of(rows: list[dict]) -> float | None:
    return average_multiple(row["multiple"] for row in rows)
