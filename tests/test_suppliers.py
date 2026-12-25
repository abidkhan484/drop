import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import pytest

from dropship import robots, suppliers
from dropship.files import save_json
from dropship.suppliers import Catalogue, bbazar_listings, matches, mohasagor_listings, nittoz_listings, shopbase_listings


@pytest.mark.parametrize(
    "term,title,expected",
    [
        ("neck pillow", "Intex Comfortable Car Air Neck Pillow For Travel", True),
        ("neck pillows", "Neck pillow", True),
        ("pushup board", "Multifunction Foldable Push Up Board", True),
        ("writing tablet", "8.5 Inch LCD Drawing Tablet Portable Writing Board", True),
        ("neck pillow", "Neck massage cushion", False),
        ("fan", "Fantastic lamp", False),
        ("power bank", "Mobile holder", False),
        ("premium set", "Anything at all", False),
        ("নেক পিলো", "ট্রাভেল নেক পিলো", True),
    ],
)
def test_a_title_must_hold_every_word_of_the_search_term(term, title, expected):
    assert matches(term, title) is expected


CATALOGUE = Catalogue(
    {"id": str(i), "vendor": vendor, "title": title}
    for i, (vendor, title) in enumerate([
        ("A", "Trimmer"), ("A", "Nose hair trimmer"), ("B", "Rechargeable nose hair trimmer"), ("A", "Digital kitchen weight scale"),
        ("A", "LED Light"), ("B", "Waterproof travel shoe bag"), ("A", "Rechargeable LED light"), ("A", "Rechargeable fan"),
    ])
)


def test_search_puts_the_listings_closest_to_the_best_seller_first():
    found, more = CATALOGUE.search(["trimmer", "nose hair trimmer"], "Stainless steel nose trimmer for men")
    assert found[0]["id"] == "1" and sorted(i["id"] for i in found) == ["0", "1", "2"] and more == {}


def test_search_counts_what_it_leaves_out_for_each_vendor():
    found, more = CATALOGUE.search(["trimmer"], "Nose hair trimmer", per_vendor=1)
    assert [i["id"] for i in found] == ["1", "2"] and more == {"A": 1}


def test_likeness_needs_the_telling_words_not_just_common_ones():
    long_title = "Digital Kitchen Scale 10kg 1g Electronic Weight Machine LED Display"
    assert [i["id"] for i in CATALOGUE.like(long_title)] == ["3"]
    assert CATALOGUE.like("Ceramic coffee mug") == []


def test_words_are_matched_whole():
    assert not matches("table cover", "Nail clippers with a portable protective cover")
    assert matches("pushup board", "Push Up Board 9 in 1") and matches("push up", "Pushup stand")
    assert matches("mouse trap", "Premium Mouse Traps for Home") and not matches("", "Lamp")


def test_shopbase_designs_become_one_listing_per_name_and_price():
    row = {"pid": 9, "img_sm": "1692394384_S_1.jpg", "name": "LCD Tablet ", "sprice": "160.00", "price": "250.00"}
    (one,) = shopbase_listings([row, {**row, "pid": 10}])
    assert (one["price"], one["price_type"], one["shop_price"], one["variant"], one["id"]) == (160, "Reseller", 250, "2 designs", "shopbase-9")
    assert "Aug 2023" in one["note"] and one["stock"] == "Unknown"


def test_nittoz_says_when_the_price_depends_on_the_variant():
    row = {"id": 1, "name": "Lamp", "slug": "lamp", "wholesale_price": 900, "regular_price": 1500, "image": "x", "in_stock": False,
           "has_variants": True, "wholesale_price_range": {"min": 700, "max": 900}}
    (one,) = nittoz_listings([row])
    assert one["stock"] == "Out of stock" and one["note"].startswith("Depends on the variant: ৳700 to ৳900")


CARD = """<div class="product_card"><img data-orig="https://img/{id}.png"><a class="product_name_link" title=" {name} "
  href="https://dropshipping.com.bd/product/{slug}-{id}">x</a><span class="product_new_price">৳{price}</span></div>"""


def test_mohasagor_never_carries_a_reseller_price():
    fan = CARD.format(id=12480, name="Neck Fan – USB", slug="neck-fan-usb", price="1,350")
    (one,) = mohasagor_listings(fan + fan)
    assert (one["title"], one["price"], one["price_type"], one["id"]) == ("Neck Fan – USB", None, "Login needed", "mohasagor-12480")
    assert (one["shop_price"], one["image"]) == (1350, "https://img/12480.png")


class Answer:
    def __init__(self, text="", **answer):
        self.text, self.answer = text, answer

    def json(self):
        return self.answer


def test_mohasagor_is_read_like_a_visitor_who_scrolls_to_the_end(monkeypatch):
    asked = []

    def get(url, form=None, headers=None, visit=None):
        if not form:
            return Answer('<meta name="csrf-token" content="abc">')
        asked.append((form["page"], headers["X-CSRF-TOKEN"]))
        return Answer(data=CARD.format(id=form["page"], name="Fan", slug="fan", price=100), product_length=100 if form["page"] < 3 else 7)

    monkeypatch.setattr(suppliers.web, "get", get)
    assert [i["id"] for i in suppliers.mohasagor()] == ["mohasagor-1", "mohasagor-2", "mohasagor-3"]
    assert asked == [(1, "abc"), (2, "abc"), (3, "abc")]


def test_a_changed_page_leaves_the_platform_out_and_says_so(tmp_path, monkeypatch):
    log = []
    monkeypatch.setattr(suppliers, "CACHE", tmp_path)
    monkeypatch.setattr(suppliers, "PLATFORMS", (("Mohasagor", suppliers.mohasagor), ("Nittoz", lambda: [{"id": "n", "title": "Lamp"}])))
    monkeypatch.setattr(suppliers.web, "get", lambda url, **_: Answer("<html>New design</html>"))
    assert [i["id"] for i in suppliers.catalogue(lambda *entry: log.append(entry)).listings] == ["n"]
    assert ("Mohasagor", "Failed", "No listings from this platform: the products page has changed") in log


def test_bbazar_is_read_page_by_page(monkeypatch):
    shelf = {1: [{"id": 5, "name": "Neck fan", "image": "a.png", "sale_price": 630}], 2: [{"id": 6, "name": "Lamp", "image": "b.png", "sale_price": 0}]}
    monkeypatch.setattr(suppliers.web, "get", lambda url, params: Answer(products={"data": shelf[params["page"]], "last_page": 2}))
    assert [(i["id"], i["shop_price"]) for i in suppliers.bbazar()] == [("bbazar-5", 630), ("bbazar-6", None)]


def test_a_list_is_read_once_a_day_even_when_many_ask_at_once(tmp_path, monkeypatch):
    visits = []

    def build():
        visits.append(1)
        time.sleep(0.05)
        return [{"id": "1"}]

    monkeypatch.setattr(suppliers, "CACHE", tmp_path)
    with ThreadPoolExecutor(8) as pool:
        assert list(pool.map(lambda _: suppliers._daily(tmp_path / "shop.json", build), range(8))) == [[{"id": "1"}]] * 8
    assert len(visits) == 1


def test_bbazar_never_carries_a_reseller_price():
    asked = set()

    class Row(dict):
        def __getitem__(self, key):
            asked.add(key)
            return super().__getitem__(key)

        def get(self, key, default=None):
            asked.add(key)
            return super().get(key, default)

    (one,) = bbazar_listings([Row(id=5, name="Lamp 1/2 inch", image="a.png", sale_price=630, regular_price=790)])
    assert asked == {"id", "name", "image", "sale_price"}
    assert (one["price"], one["price_type"], one["shop_price"]) == (None, "Login needed", 630)
    assert one["url"] == "https://bbazar.com.bd/product/Lamp%201%202%20inch/item-5"


@pytest.mark.parametrize("text,price", [("Tk. 1,350", 1350), ("৳1,350.50", 1350.5), ("৳1,350 ৳1,500", None), ("৳350 - ৳500", None), ("৳1,350 (10% off)", None), ("Call us", None)])
def test_a_shop_price_is_read_only_when_it_is_the_one_number_there(text, price):
    (one,) = mohasagor_listings(CARD.format(id=1, name="Fan", slug="fan", price="@").replace("৳@", text))
    assert one["shop_price"] == price


def test_one_odd_row_does_not_cost_the_whole_platform():
    shopbase = {"pid": 9, "img_sm": None, "name": "Lamp", "sprice": "1,600.00", "price": None}
    assert [(i["price"], i["shop_price"]) for i in shopbase_listings([{**shopbase, "sprice": None}, {**shopbase, "name": None}, shopbase])] == [(1600, None)]
    nittoz = {"id": 1, "name": "Lamp", "slug": "lamp", "wholesale_price": "200", "regular_price": "1,299", "image": "x", "in_stock": True, "has_variants": False}
    assert [(i["price"], i["shop_price"]) for i in nittoz_listings([{**nittoz, "wholesale_price": None}, {}, nittoz])] == [(200, 1299)]
    bbazar = {"id": 5, "name": "Lamp", "image": "a.png", "sale_price": 630}
    assert [i["id"] for i in bbazar_listings([{**bbazar, "name": None}, bbazar])] == ["bbazar-5"]


def test_an_empty_answer_counts_as_a_failure_and_is_not_kept(tmp_path, monkeypatch):
    log, shelf = [], []
    monkeypatch.setattr(suppliers, "CACHE", tmp_path)
    monkeypatch.setattr(suppliers, "PLATFORMS", (("Nittoz", lambda: shelf),))
    assert suppliers.catalogue(lambda *entry: log.append(entry)).listings == []
    assert log == [("Nittoz", "Failed", "No listings from this platform: the site sent no products")]
    shelf.append({"id": "n", "title": "Lamp"})
    assert len(suppliers.catalogue().listings) == 1


@pytest.mark.parametrize("read,answer", [
    (suppliers.nittoz, {"data": {"products": [], "pagination": {"has_more": True}}}),
    (suppliers.mohasagor, {"data": CARD.format(id=1, name="Fan", slug="fan", price=100), "product_length": 100}),
])
def test_a_list_without_an_end_is_not_read_forever(read, answer, monkeypatch):
    visits = []
    monkeypatch.setattr(suppliers.web, "get", lambda *_, **__: visits.append(1) or Answer('<meta name="csrf-token" content="abc">', **answer))
    read()
    assert len(visits) < 5


def test_the_commands_after_start_use_its_lists_and_visit_nobody(tmp_path, monkeypatch):
    monkeypatch.setattr(suppliers, "CACHE", tmp_path)
    monkeypatch.setattr(suppliers, "PLATFORMS", (("Shop A", lambda: pytest.fail("visited")), ("Fresh", lambda: pytest.fail("visited")), ("Old", lambda: pytest.fail("visited"))))
    started = datetime(2026, 12, 25, 12, 0)
    for name, built in (("fresh", datetime(2026, 12, 25, 12, 5)), ("old", datetime(2026, 12, 23, 12, 0))):  # the old one could not be read again at the start
        (tmp_path / f"{name}.json").write_text(json.dumps({"built_at": built.isoformat(), "items": [{"id": name, "title": "Lamp"}]}))
    assert [i["id"] for i in suppliers.saved_catalogue(started).listings] == ["fresh"]


def test_a_list_that_was_read_before_the_owner_said_no_is_not_used(monkeypatch):
    save_json(suppliers.CACHE / "bbazar.json", {"built_at": datetime.now().isoformat(), "items": bbazar_listings([{"id": 1, "name": "Lamp", "sale_price": 300, "image": "a.jpg"}])})
    monkeypatch.setattr(suppliers, "PLATFORMS", (("BBazar", suppliers.bbazar),))
    read, log = lambda: suppliers.catalogue(lambda *entry: log.append(entry)).listings, []
    assert len(read()) == len(suppliers.saved_catalogue(datetime.now()).listings) == 1
    for answer in ('bbazar = "no"', ""):
        robots.ANSWERS.write_text(answer)
        assert read() == suppliers.saved_catalogue(datetime.now()).listings == []
        assert log[-1][:2] == ("BBazar", "Failed") and "BBazar was not visited" in log[-1][2]
