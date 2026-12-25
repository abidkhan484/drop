from dropship.vendors import Weights, best_offers, score_offers

WEIGHTS = Weights(price=0.5, reliability=0.5, min_reliability=40)
RELIABILITY = {"Trusted": 90, "Average": 60, "Shady": 20, "Unknown": None}


def offer(vendor, price, **changes):
    return {
        "product_id": "p1", "vendor": vendor, "price": price, "match": "Exact",
        "price_type": "Reseller", "stock": "In stock", "min_qty": 1, **changes,
    }


def winner(*offers):
    best = best_offers(score_offers(list(offers), RELIABILITY, WEIGHTS)).get("p1")
    return best and best["vendor"]


def test_a_slightly_dearer_but_more_reliable_vendor_wins():
    assert winner(offer("Average", 100), offer("Trusted", 110)) == "Trusted"


def test_a_much_cheaper_vendor_beats_a_more_reliable_one():
    assert winner(offer("Average", 100), offer("Trusted", 200)) == "Average"


def test_vendors_below_the_reliability_line_never_win_however_cheap():
    assert winner(offer("Shady", 10), offer("Unknown", 5), offer("Average", 100)) == "Average"
    assert winner(offer("Shady", 10)) is None


def test_unusable_offers_neither_win_nor_set_the_cheapest_price():
    scored = score_offers(
        [
            offer("Trusted", 1, match="Different"),
            offer("Trusted", 2, stock="Out of stock"),
            offer("Trusted", 3, price_type="Retail"),
            offer("Trusted", 4, min_qty=12),
            offer("Trusted", None),
            offer("Average", 100),
        ],
        RELIABILITY,
        WEIGHTS,
    )
    assert [o["usable"] for o in scored] == [False] * 5 + [True]
    assert scored[5]["price_score"] == 100


def test_a_lookalike_counts_only_when_nobody_sells_the_same_product():
    exact, lookalike = offer("Average", 200), offer("Trusted", 90, match="Similar")
    assert winner(exact, lookalike) == "Average"
    assert winner(lookalike) == "Trusted"
    assert winner(offer("Shady", 10), lookalike) == "Trusted"
    assert winner(offer("Trusted", 200, stock="Out of stock"), lookalike) == "Trusted"


def test_each_product_is_ranked_on_its_own_and_ties_keep_sheet_order():
    scored = score_offers(
        [offer("Average", 100), offer("Average", 100), offer("Trusted", 50, product_id="p2")], RELIABILITY, WEIGHTS
    )
    assert [o["rank"] for o in scored] == [1, 2, 1]
