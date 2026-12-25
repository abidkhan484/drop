import pytest

from dropship.decisions import Rejected, apply_matches, apply_picks, closest

ITEMS = [{"id": "a", "price": 699, "sales_30d": 4000}, {"id": "b", "price": 712, "sales_30d": 9000}]
KEEP = {"id": "a", "keep": True, "name": "Galaxy projector", "search_terms": ["galaxy projector", "star lamp"],
        "solves": "Dull bedroom", "why": "Generic, and two suppliers have the same 21 light modes"}
SKIP = {"id": "b", "keep": False, "reason": "Huggies is a major brand"}


def problems(*decisions, limit=5):
    with pytest.raises(Rejected) as caught:
        apply_picks(ITEMS, list(decisions), limit)
    return str(caught.value)


def test_figures_come_from_the_script_and_words_from_the_agent():
    kept, skipped = apply_picks(ITEMS, [KEEP, SKIP], limit=5)
    assert (kept[0]["price"], kept[0]["sales_30d"], kept[0]["name"]) == (699, 4000, "Galaxy projector")
    assert skipped[0]["reason"] == "Huggies is a major brand"


def test_an_agent_cannot_supply_a_price():
    assert "remove price" in problems({**KEEP, "price": 100}, SKIP)


@pytest.mark.parametrize("text", [
    "Costs ৳160 at ShopBase", "around 250 taka", "Tk. 99", "Rs 450", "Tk500 at Nittoz", "BDT: 500", "₨450", "500/-", "about 1.5k tk", "a 500-taka gadget",
    "৫০০ টাকা", "টাকা ৫০০", "costs 160 there", "priced at 160", "160 at ShopBase BD", "60% margin", "3.1x at Nittoz", "multiple of 3.5",
    "88 sold last month", "sold 4,000", "sold about 400", "1.2K Sold/Month", "500+ sold", "88 pcs sold", "sells 400 a month", "monthly sales of 4,000", "মাসে ৪০০ বিক্রি",
    "see https://x.example", "www.daraz.com.bd/products/x", "nittoz.com/products/lamp",
])
def test_an_agent_cannot_slip_a_figure_or_link_into_its_text(text):
    assert "out of why" in problems({**KEEP, "why": text}, SKIP)


@pytest.mark.parametrize("text", [
    "100 ml, best seller is 200 ml", "19 hooks", "4 heads sold separately", "Prestige 2.5 litre, 900 W", "takes 30 seconds", "Model RS 2000, best seller is RS232",
    "sold 2 to a pack, the best seller is one piece", "Sold 1 piece only", "2 sold as a pair", "Pack of 4 sold together", "৫০০ মিলি, বেস্ট সেলার ১ লিটার", "8.5 inch, best seller is 12",
])
def test_sizes_and_counts_are_welcome(text):
    kept, _ = apply_picks(ITEMS, [{**KEEP, "why": text}, SKIP], limit=5)
    assert kept[0]["why"] == text


def test_twins_are_followed_to_the_one_that_is_kept():
    items = [{"id": i, "price": p, "sales_30d": 10, "currency": c} for i, p, c in (("a", 585, "BDT"), ("b", 960, "BDT"), ("c", 1199, "BDT"), ("d", 900, "PKR"))]
    (kept,), skipped = apply_picks(items, [
        KEEP, {"id": "b", "keep": False, "same_as": "a"}, {"id": "c", "keep": False, "same_as": "b"}, {"id": "d", "keep": False, "same_as": "a"},
    ], limit=5)
    assert [t["price"] for t in kept["twins"]] == [960, 1199]  # the price in another country says nothing about this one
    assert skipped[0]["reason"] == "Same item as a"


def test_twins_that_point_at_each_other_are_refused_because_both_would_vanish():
    found = problems({"id": "a", "keep": False, "same_as": "b"}, {"id": "b", "keep": False, "same_as": "a"})
    assert "a: same_as leads round in a circle" in found and "b: same_as leads round in a circle" in found


def test_an_item_is_kept_or_the_same_as_another_one_but_not_both():
    assert "a: keep it, or name the item it is the same as" in problems({**KEEP, "same_as": "b"}, SKIP)


def test_values_that_are_no_text_are_refused_and_not_a_crash():
    found = problems({**KEEP, "why": 100, "variant": ["red"]}, {"id": "b", "keep": False, "same_as": ["a"]}, {"id": ["b"], "keep": False})
    for part in ("a: why must be text", "a: variant must be text", "b: same_as must be text", "['b'] is not in the list"):
        assert part in found
    with pytest.raises(Rejected, match="x: note must be text"):
        apply_matches("a", [{"id": "x"}], [{"id": "x", "match": "Exact", "note": 100}])


def test_a_twin_must_be_another_item_of_the_list():
    assert "same_as must be" in problems(KEEP, {"id": "b", "keep": False, "same_as": "b"})
    assert "same_as must be" in problems(KEEP, {"id": "b", "keep": False, "same_as": "x"})


def test_every_item_needs_exactly_one_decision():
    assert "b has no decision" in problems(KEEP)
    assert "decided twice" in problems(KEEP, KEEP, SKIP)
    assert "not in the list" in problems(KEEP, SKIP, {"id": "invented", "keep": False, "reason": "x"})


def test_reasons_are_required_and_the_limit_holds():
    assert "say in reason" in problems(KEEP, {"id": "b", "keep": False})
    assert "search_terms" in problems({**KEEP, "search_terms": ["one"]}, SKIP)
    assert "limit is 1" in problems(KEEP, {**KEEP, "id": "b"}, limit=1)


def test_similar_needs_the_difference_spelled_out_and_different_ones_are_dropped():
    listings = [{"id": "x", "price": 54, "note": ""}, {"id": "y", "price": 80}, {"id": "z", "price": 10}]
    with pytest.raises(Rejected, match="what differs"):
        apply_matches("a", listings, [{"id": "x", "match": "Similar"}, {"id": "y", "match": "Exact"}, {"id": "z", "match": "Different"}])
    offers = apply_matches("a", listings, [
        {"id": "x", "match": "Similar", "note": "100 ml, best seller is 200 ml"}, {"id": "y", "match": "Exact"}, {"id": "z", "match": "Different"},
    ])
    assert [(o["listing_id"], o["price"], o["match"]) for o in offers] == [("x", 54, "Similar"), ("y", 80, "Exact")]


def test_the_closest_listings_of_each_vendor_are_kept_in_the_order_of_the_agent():
    listings = [{"id": i, "vendor": i[0], "price_type": "Reseller", "shop_price": 100} for i in ("a1", "a2", "b1", "b2", "b3")]
    verdicts = [{"id": "b3", "match": "Similar", "note": "2.2 litre"}, {"id": "a1", "match": "Similar", "note": "1.5 litre"}, {"id": "a2", "match": "Exact"},
                {"id": "b1", "match": "Similar", "note": "2.8 litre"}, {"id": "b2", "match": "Similar", "note": "3 litre"}]
    assert [o["id"] for o in closest(apply_matches("p", listings, verdicts))] == ["b3", "a2", "b1"]


def test_the_cheapest_lead_behind_a_login_is_never_hidden():
    listings = [{"id": f"c{n}", "vendor": "C", "price_type": "Login needed", "shop_price": price} for n, price in enumerate((900, 800, 700, 200, None))]
    verdicts = [{"id": i["id"], "match": "Similar", "note": "size not stated"} for i in listings]
    assert [o["id"] for o in closest(apply_matches("p", listings, verdicts))] == ["c0", "c1", "c3"]


def test_similar_ones_beside_an_exact_one_wait_for_the_second_check():
    listings = [{"id": i, "vendor": "A", "price_type": "Reseller", "shop_price": 100, "stock": stock} for i, stock in (("a1", "In stock"), ("a2", "In stock"), ("a3", "Out of stock"))]
    offers = apply_matches("p", listings[:2], [{"id": "a1", "match": "Similar", "note": "AA batteries"}, {"id": "a2", "match": "Exact"}])
    assert [o["id"] for o in closest(offers, checked=False)] == ["a1", "a2"]
    assert [o["id"] for o in closest(offers)] == ["a2"]
    sold_out = apply_matches("p", listings[::2], [{"id": "a1", "match": "Similar", "note": "AA batteries"}, {"id": "a3", "match": "Exact"}])
    assert [o["id"] for o in closest(sold_out)] == ["a1", "a3"]  # nobody can order the exact one
