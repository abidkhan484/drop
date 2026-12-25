"""One whole run, with the web replaced by fixed answers."""

import json
import time
from argparse import Namespace
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import httpx
import openpyxl
import pytest

from dropship import cli, daraz, decisions, flow, fx, robots, store, suppliers, trends, web
from dropship.workbook import PRICE

real_rates = fx.rates_to_bdt

RULES = """
[search]
countries = ["bd", "pk"]
min_price = 250
max_price = 3000
new_arrivals = true
min_sales = 10
keep_per_category = 2
[your_price]
low = 2.5
high = 3.0
band_inr = [499, 1499]
[vendor]
weight_price = 0.5
weight_reliability = 0.5
min_reliability = 30
[categories.kitchen]
daraz = ["kitchen-dining", "gone"]
[categories.home]
daraz = ["lighting"]
"""


def best_seller(number, title, sales, **changes):
    site = changes.pop("site", "bd")
    return {"id": f"{site}-{number}", "title": title, "url": f"https://daraz/{number}", "image": None, "source": "Daraz", "price": 600.0,
            "currency": daraz.SITES[site][1], "sales_30d": sales, "rating": 4.5, "reviews": 300, "brand": "", "seller": "", "ships_from": "",
            "fetched_at": "2026-12-25 10:00", **changes}


def fake_best_sellers(category, *, site="bd", price=None, new=False):
    if site == "pk":
        raise web.Blocked("www.daraz.pk refused the visit (HTTP 429)")
    if category == "gone":
        raise daraz.Unexpected("Daraz does not know the category /gone/")
    if new:
        return [best_seller(3, "New egg boiler", 12, reviews=1)] if category == "kitchen-dining" else []
    if category == "lighting":
        return [best_seller(4, "Rechargeable milk frother mixer wand", 90), best_seller(5, "Desk lamp", 5)]
    return [best_seller(1, "Rechargeable Milk Frother Handheld Coffee Mixer", 400), best_seller(2, "Samsung kettle", 300)]


def listing(number, vendor, title, price, price_type="Reseller"):
    return {"id": f"{vendor}-{number}", "vendor": vendor, "title": title, "url": f"https://shop/{number}", "image": None, "price": price,
            "price_type": price_type, "shop_price": 700, "stock": "In stock", "min_qty": 1, "variant": "", "note": "", "fetched_at": "2026-12-25 10:00"}


# name, points for size, points for complaints. No points there puts "money complaints" behind the name.
PLATFORMS = (("ShopBase BD", 66, 8), ("Nittoz", 40, 15), ("Testshop", 63, 0), ("BBazar", 69, 15))


@pytest.fixture
def run(tmp_path, monkeypatch):
    (tmp_path / "rules.toml").write_text(RULES)
    (tmp_path / "platforms.json").write_text(json.dumps([
        {"name": name, "popularity_rank": n, "score": {"size": {"points": size, "evidence": "-"}, "complaints": {"points": complaints, "evidence": "-"}}}
        for n, (name, size, complaints) in enumerate(PLATFORMS, start=1)]))
    monkeypatch.setattr(suppliers, "PLATFORMS", tuple((name, None) for name, _, _ in PLATFORMS))
    monkeypatch.setattr(flow.rules, "load", lambda path=tmp_path / "rules.toml", load=flow.rules.load: load(path))
    monkeypatch.setattr(store, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(flow, "OUTPUT", tmp_path / "output")
    monkeypatch.setattr(trends, "AMAZON_PAGES", tmp_path / "amazon-pages")
    monkeypatch.setattr(fx, "rates_to_bdt", lambda codes: ({"BDT": 1.0, "INR": 1.345, "PKR": 0.44, "LKR": 0.41, "NPR": 0.84}, "test rates"))
    monkeypatch.setattr(daraz, "best_sellers", fake_best_sellers)
    monkeypatch.setattr(daraz, "search", lambda term: [best_seller(9, "Milk frother cheap", None, price=350.0)])
    stock = suppliers.Catalogue([
        listing(1, "ShopBase BD", "Rechargeable milk frother", 200), listing(2, "Nittoz", "Milk frother wand", 150),
        listing(3, "Testshop", "Milk frother mixer", None, "Login needed"), listing(4, "ShopBase BD", "Ladies bag", 300),
        {**listing(7, "BBazar", "Milk frother", None, "Login needed"), "shop_price": 420},
    ])
    monkeypatch.setattr(suppliers, "catalogue", lambda log=None: stock)
    monkeypatch.setattr(suppliers, "saved_catalogue", lambda started: stock)
    return flow.begin()


def hand_in(run, name, value):
    path = flow.decision_file(run, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


KEEP = {"id": "bd-1", "keep": True, "name": "Milk frother", "search_terms": ["milk frother", "coffee mixer"], "solves": "Lumpy coffee", "why": "Sells well"}


def scouted(run):
    flow.candidates(run, "kitchen")
    flow.candidates(run, "home")
    hand_in(run, "kitchen", [KEEP, {"id": "bd-2", "keep": False, "reason": "Major brand"}, {"id": "bd-3", "keep": False, "reason": "Too few sales"}])
    hand_in(run, "home", [{**KEEP, "id": "bd-4", "name": "Milk Frothers"}])
    flow.accept_picks(run, "kitchen")
    flow.accept_picks(run, "home")


def test_a_blocked_country_and_a_wrong_category_are_reported_and_the_rest_goes_on(run):
    said = {(e["step"], e["status"]) for e in run.log_entries()}
    assert ("Daraz Pakistan", "Stopped") in said and ("Daraz Bangladesh", "Skipped") in said and ("Daraz Bangladesh", "Read") in said
    kitchen = {i["id"]: i for i in run.read("lists/kitchen")}
    assert set(kitchen) == {"bd-1", "bd-2", "bd-3"}
    assert (kitchen["bd-3"]["freshness"], kitchen["bd-1"]["freshness"]) == ("New arrival", "")
    assert kitchen["bd-1"]["hints"][0]["vendor"] == "ShopBase BD" and kitchen["bd-2"]["hints"] == []
    assert [i["id"] for i in run.read("lists/home")] == ["bd-4"]  # five sales are below the minimum


def test_lists_that_were_read_before_the_owner_said_no_are_not_used(run, monkeypatch):
    def closed(*_, **__):
        raise web.NotAllowed("Daraz was not visited")

    monkeypatch.setattr(daraz, "best_sellers", closed)
    assert flow.begin().read("lists/home")  # from the lists of the first start
    robots.ANSWERS.write_text('daraz = "no"\nbbazar = "yes"\n')
    with pytest.raises(flow.NotReady, match="Daraz was not visited"):
        flow.begin()


def test_nothing_starts_before_the_owner_has_decided_about_robots(run, tmp_path, monkeypatch):
    robots.ANSWERS.write_text('daraz = "yes"\n')
    with pytest.raises(flow.NotReady, match="Ask the shop owner first"):
        flow.begin()
    robots.ANSWERS.write_text('daraz = "maybe"\n')
    assert 'robots.toml must say "yes" or "no"' in command(monkeypatch, "start")


def test_an_id_that_is_no_kept_product_is_named_in_every_step(run, monkeypatch):
    scouted(run)
    for step in ("listings", "match", "pairs", "check"):
        assert command(monkeypatch, step, "bd-99") == "bd-99 is not one of the kept products. Copy the id exactly."
    assert command(monkeypatch, "find", "bd-99", "lamp") == "bd-99 is not one of the kept products. Copy the id exactly."


def test_the_command_alone_shows_what_there_is(monkeypatch, capsys):
    assert command(monkeypatch) == "0" and "write the Excel workbook" in capsys.readouterr().out


def test_a_saved_amazon_page_of_another_category_is_not_called_misnamed(run):
    trends.AMAZON_PAGES.mkdir()
    (trends.AMAZON_PAGES / "home.html").write_text("<html>")
    said = [e["detail"] for e in flow.begin(["kitchen"]).log_entries() if e["step"] == "Amazon.in"]
    assert said == ["home.html: its name starts with no category of this run (kitchen)"]


def test_the_platform_scout_hears_which_sites_the_owner_has_not_allowed(capsys):
    def said():
        cli.show_platforms(Namespace(file=None))
        return capsys.readouterr().out

    assert "has not allowed" not in said()
    robots.ANSWERS.write_text('daraz = "no"\n')
    assert "The owner has not allowed robots on Daraz and BBazar. Open none of their pages." in said()


def test_no_vendor_is_ranked_before_the_register_can_judge_it(run, monkeypatch, capsys):
    scouted(run)
    register = flow.platforms.REGISTER
    entries = [{**p, "checked_at": date.today().isoformat()} for p in json.loads(register.read_text())]

    def status():
        cli.status(Namespace())
        return capsys.readouterr().out.splitlines()[-1].strip()

    register.write_text(json.dumps(entries))
    assert status() == "Platform register: checked 0 days ago, fresh"
    register.write_text(json.dumps([p for p in entries if p["name"] != "Nittoz"]))
    assert status() == "Platform register: no entry for Nittoz, needs the platform-scout"
    register.unlink()
    assert status() == "Platform register: missing, needs the platform-scout"
    for step in ("rank", "sheet"):
        said = command(monkeypatch, step)
        assert "ShopBase BD, Nittoz, Testshop, BBazar" in said and "platform-scout" in said


def test_a_run_without_any_best_seller_says_why(run, monkeypatch):
    monkeypatch.setattr(trends, "CACHE", trends.CACHE / "empty")
    monkeypatch.setattr(daraz, "best_sellers", lambda *_, **__: (_ for _ in ()).throw(web.NotAllowed("Daraz was not visited")))
    with pytest.raises(flow.NotReady, match="No best seller was read(.|\\n)*Daraz was not visited"):
        flow.begin()


def test_a_run_can_be_limited_to_some_categories(run):
    small = flow.begin(["home"])
    assert list(small.settings["rules"]["categories"]) == ["home"] and small.read("lists/kitchen") is None
    with pytest.raises(flow.NotReady, match="no category garden. Choose from: kitchen, home"):
        flow.begin(["garden"])


def test_every_candidate_is_pictured_once(run, monkeypatch):
    drawn = []
    monkeypatch.setattr(flow, "gallery", lambda items, path: drawn.append(([i["id"] for i in items], path.name)))
    monkeypatch.setattr(flow, "PER_PICTURE", 2)
    monkeypatch.setattr(trends, "strongest", lambda items: items[:1])
    flow.candidates(run, "kitchen")
    flow.candidates(run, "kitchen")
    flow.candidates(run, "kitchen", more=True)
    assert drawn == [(["bd-1"], "candidates-kitchen-000.jpg"), (["bd-2", "bd-3"], "candidates-kitchen-001.jpg")]


def test_more_candidates_come_from_bangladesh_first(run, monkeypatch):
    cheap = [{**listing(1, "Nittoz", "Kettle", 10), "multiple": 1.4}]
    items = [best_seller(20, "Pakistani cooker", 900, site="pk", hints=cheap), best_seller(21, "Local kettle", 15, hints=cheap), best_seller(22, "Local pot", 30, hints=[])]
    run.write("lists/kitchen", [{**i, "new_arrival": False, "freshness": ""} for i in items])
    monkeypatch.setattr(trends, "strongest", lambda items: [])
    assert [i["id"] for i in flow.candidates(run, "kitchen")] == []
    assert [i["id"] for i in flow.candidates(run, "kitchen", more=True)] == ["bd-21", "bd-22", "pk-20"]


def test_scouts_first_see_what_a_supplier_seems_to_sell_for_less():
    def item(number, sales, *hints):
        return best_seller(number, "Lamp", sales, new_arrival=False, hints=[{"price": price, "multiple": multiple} for price, multiple in hints])

    items = [item(1, 900), item(2, 50, (100, 0.99)), item(3, 40, (100, 1.0)), item(4, 30, (None, 0.8)), item(5, 20, (None, None))]
    assert [i["id"] for i in trends.strongest(items)] == ["bd-3", "bd-4", "bd-1", "bd-2", "bd-5"]


def test_a_second_run_reads_only_the_lists_that_are_missing(run, monkeypatch):
    asked = []
    monkeypatch.setattr(daraz, "best_sellers", lambda category, *, site, **_: asked.append((site, category)) or [best_seller(8, "Pakistani lamp", 50, site="pk")])
    again = flow.begin()
    assert sorted(asked) == [("bd", "gone"), ("pk", "gone"), ("pk", "kitchen-dining"), ("pk", "lighting")]
    assert {"bd-1", "bd-2", "bd-3", "pk-8"} <= {i["id"] for i in again.read("lists/kitchen")}


def test_a_new_price_limit_reads_the_lists_again(run, tmp_path, monkeypatch):
    def shelf(category, *, site="bd", price=None, new=False):  # Daraz sends only what lies in the range
        low, high = map(float, price.split("-"))
        items = [best_seller(1, "Mop", 90), best_seller(2, "Robot cleaner", 500, price=4200.0)]
        return [i for i in items if low <= i["price"] <= high] if site == "bd" else []

    monkeypatch.setattr(trends, "CACHE", trends.CACHE / "other")
    monkeypatch.setattr(daraz, "best_sellers", shelf)
    assert [i["id"] for i in flow.begin(["home"]).read("lists/home")] == ["bd-1"]
    (tmp_path / "rules.toml").write_text(RULES.replace("max_price = 3000", "max_price = 5000"))
    assert [i["id"] for i in flow.begin(["home"]).read("lists/home")] == ["bd-1", "bd-2"]


def test_two_starts_at_once_take_turns_and_ask_daraz_once(run, monkeypatch):
    asked = []

    def slow(category, *, site, new=False, **_):
        asked.append((site, category, new))
        time.sleep(0.02)
        return [best_seller(category, "Lamp", 50, site=site)]

    monkeypatch.setattr(trends, "CACHE", trends.CACHE / "other")
    monkeypatch.setattr(daraz, "best_sellers", slow)
    with ThreadPoolExecutor(2) as pool:
        kitchen, home = pool.map(flow.begin, (["kitchen"], ["home", "kitchen"]))
    assert len(asked) == len(set(asked)) == 8
    assert kitchen.read("lists/kitchen") and home.read("lists/home")
    assert flow.begin().read("lists/home") and len(asked) == 8  # both starts left their lists for the next one


def test_an_empty_list_is_not_kept_for_the_day(run, monkeypatch):
    asked = []
    monkeypatch.setattr(trends, "CACHE", trends.CACHE / "other")
    monkeypatch.setattr(daraz, "best_sellers", lambda category, *, site, new=False, **_: asked.append((site, category, new)) or (
        [best_seller(1, "Mop", 90)] if (site, category, new) == ("bd", "kitchen-dining", False) else []))
    first = flow.begin()
    assert ("Daraz Bangladesh", "Skipped", "lighting: Daraz sent an empty list") in {tuple(e.values()) for e in first.log_entries()}
    asked.clear()
    flow.begin()
    # A full list is kept, and so is one without any new arrivals.
    assert sorted(asked) == [("bd", "gone", False), ("bd", "lighting", False), ("pk", "gone", False), ("pk", "kitchen-dining", False), ("pk", "lighting", False)]


def test_one_answer_in_an_unknown_shape_does_not_stop_the_start(run, monkeypatch):
    monkeypatch.setattr(trends, "CACHE", trends.CACHE / "other")
    monkeypatch.setattr(daraz, "best_sellers", lambda category, **_: [best_seller(1, "Mop", 90)] if category == "lighting" else {}["mods"])
    run = flow.begin()
    assert [i["id"] for i in run.read("lists/home")] == ["bd-1"] and run.read("lists/kitchen") == []


def test_a_saved_page_goes_to_the_category_with_the_longest_name(run, monkeypatch):
    trends.AMAZON_PAGES.mkdir()
    (trends.AMAZON_PAGES / "home-garden-2.html").write_text("<html></html>")
    read, log = [], []
    monkeypatch.setattr(trends.amazon, "read_saved", lambda page: read.append(page.name) or [best_seller(1, "Broom", 90)])
    found = trends._read_amazon({"categories": {"home": {}, "home-garden": {}}}, lambda *entry: log.append(entry))
    assert [category for category, _ in found] == ["home-garden"] and log == [("Amazon.in", "Read", "home-garden-2.html: 1 products")]


def test_a_saved_amazon_page_counts_with_a_capital_letter_and_without_rupee_prices_says_so(run, monkeypatch):
    log, pages = [], {"Home.html": [{**best_seller(1, "Broom", 90), "price": None}], "home-2.html": [best_seller(2, "Mop", 90), {**best_seller(3, "Pan", 90), "price": None}]}
    trends.AMAZON_PAGES.mkdir()
    for name in pages:
        (trends.AMAZON_PAGES / name).write_text("<html></html>")
    monkeypatch.setattr(trends.amazon, "read_saved", lambda page: pages[page.name])
    found = trends._read_amazon({"categories": {"home": {}}}, lambda *entry: log.append(entry))
    assert [(category, item["id"]) for category, item in found] == [("home", "bd-2"), ("home", "bd-3")]
    assert log == [("Amazon.in", "Skipped", "Home.html: it shows no price in ₹, so nothing on it can be compared"), ("Amazon.in", "Read", "home-2.html: 2 products")]


def test_a_scout_sees_the_multiple_before_keeping_a_product(run):
    (item, found, hidden), (_, nothing, _) = flow.supply(run, {"bd-1": ["milk frother"], "bd-2": ["kettle"]})
    assert item["price"] == 600 and hidden == {} and nothing == []
    assert [(f["vendor"], f["multiple"]) for f in found] == [
        ("Nittoz", 4), ("ShopBase BD", 3), ("BBazar", 600 / 420), ("Testshop", 600 / 700)]
    with pytest.raises(flow.NotReady, match="Not a best seller of this run: bd-404. Copy the id"):
        flow.supply(run, {"bd-1": ["milk frother"], "bd-404": ["milk frother"]})
    with pytest.raises(flow.NotReady, match="at least one phrase. Missing for: bd-2"):
        flow.supply(run, {"bd-1": ["milk frother"], "bd-2": []})


def test_many_products_are_asked_about_in_one_command(run, capsys, monkeypatch):
    monkeypatch.setattr(cli.Run, "latest", lambda: run)
    cli.stock(Namespace(questions=["bd-1", "milk frother", "coffee mixer", "bd-2", "kettle"]))
    shown = capsys.readouterr().out
    assert "   Nittoz | ৳150 | 4.00x | In stock | Milk frother wand" in shown
    assert "   BBazar | after login, own shop ৳420 | 1.43x or better | In stock | Milk frother" in shown
    assert "bd-2 sells at ৳600: Samsung kettle\n   No supplier title" in shown
    with pytest.raises(flow.NotReady, match="'milk frother' is not an id"):
        cli.stock(Namespace(questions=["milk frother", "bd-1"]))


def test_a_cheap_item_that_slipped_through_is_left_out(run, monkeypatch):
    monkeypatch.setattr(trends, "CACHE", trends.CACHE / "other")
    monkeypatch.setattr(daraz, "best_sellers", lambda *_, **__: [best_seller(1, "Mop", 90, price=177.0), best_seller(2, "Big mop", 90, price=3001.0), best_seller(3, "Good mop", 90, price=250.0)])
    assert [i["id"] for i in flow.begin(["home"]).read("lists/home")] == ["bd-3"]


def test_the_closest_listings_are_shown_and_the_rest_is_counted(run, monkeypatch):
    crowd = [listing(n, "Nittoz", f"Milk frother number {n}", 100) for n in range(20, 26)]
    closest = listing(30, "Nittoz", "Milk frother handheld coffee mixer", 100)
    monkeypatch.setattr(suppliers, "saved_catalogue", lambda started: suppliers.Catalogue([*crowd, closest]))
    ((_, found, hidden),) = flow.supply(run, {"bd-1": ["milk frother"]})
    assert "Nittoz-30" in {f["id"] for f in found} and hidden == {"Nittoz": 3}


def test_the_same_product_from_two_scouts_is_kept_once(run):
    scouted(run)
    assert [p["id"] for p in flow.products(run)] == ["bd-1"]
    reasons = {s["id"]: s["reason"] for s in flow.research(run).skipped}
    assert reasons["bd-4"] == "Same product as Milk frother, which sells more"


def test_reasons_name_the_other_item_instead_of_its_id(run):
    flow.candidates(run, "kitchen")
    hand_in(run, "kitchen", [KEEP, {"id": "bd-2", "keep": False, "same_as": "bd-1"}, {"id": "bd-3", "keep": False, "reason": "Like bd-2, but not like bd-77"}])
    flow.accept_picks(run, "kitchen")
    hand_in(run, "check-bd-1", [{"id": "bd-2", "match": "Exact"}])
    flow.accept_checks(run, "bd-1")
    reasons = {s["id"]: s["reason"] for s in flow.research(run).skipped}
    assert reasons == {"bd-2": "Same item as Milk frother", "bd-3": "Like 'Samsung kettle', but not like bd-77"}


def test_another_seller_counts_only_when_the_second_agent_confirms_the_item(run, capsys, monkeypatch):
    flow.candidates(run, "kitchen")
    hand_in(run, "kitchen", [KEEP, {"id": "bd-2", "keep": False, "same_as": "bd-1"}, {"id": "bd-3", "keep": False, "same_as": "bd-1"}])
    flow.accept_picks(run, "kitchen")
    assert flow.progress(run)[3] == ("Matches checked a second time", 0, 1, ["bd-1"])  # no vendor was matched yet, but these two need a look
    monkeypatch.setattr(cli.Run, "latest", lambda: run)
    cli.pairs(Namespace(products=["bd-1"]))
    shown = capsys.readouterr().out
    assert "bd-2 | ৳600 | Samsung kettle" in shown and str(flow.sellers_picture(run, "bd-1")) in shown and flow.sellers_picture(run, "bd-1").exists()

    reasons = {s["id"]: s["reason"] for s in flow.research(run).skipped}
    assert reasons["bd-3"] == "A scout took it for the same item as Milk frother. Nobody has checked that yet"

    hand_in(run, "check-bd-1", [{"id": "bd-2", "match": "Exact"}])
    with pytest.raises(decisions.Rejected, match="bd-3 has no decision"):
        flow.accept_checks(run, "bd-1")
    hand_in(run, "check-bd-1", [{"id": "bd-2", "match": "Exact"}, {"id": "bd-3", "match": "Similar", "note": "One whisk, the best seller has two"}])
    flow.accept_checks(run, "bd-1")
    research = flow.research(run)
    assert [s["id"] for s in research.products[0]["twins"]] == ["bd-2"]
    reasons = {s["id"]: s["reason"] for s in research.skipped}
    assert reasons["bd-3"] == "Looks like Milk frother, but the second check found a difference: One whisk, the best seller has two"
    assert flow.progress(run)[3][1:] == (1, 1, [])


def behind_a_login(run):
    """The only match of the run is one whose price the owner has to type in."""
    scouted(run)
    flow.search_all(run)
    hand_in(run, "bd-1", [{"id": "ShopBase BD-1", "match": "Different"}, {"id": "Nittoz-2", "match": "Different"}, {"id": "Testshop-3", "match": "Different"}, {"id": "BBazar-7", "match": "Exact"}])
    flow.accept_matches(run, "bd-1")


def type_in(path, price):
    book = openpyxl.load_workbook(path)
    sheet = book["Vendor Prices"]
    sheet.cell(2, [cell.value for cell in sheet[1]].index(PRICE) + 1).value = price
    book.save(path)
    return path


def known_price(run):
    research = flow.research(run)
    return research.offers[0]["price"], [e["detail"] for e in research.log if e["step"] == "Prices you typed"]


def test_a_typed_price_lives_on_in_the_next_workbooks_until_the_owner_deletes_it(run):
    behind_a_login(run)
    assert known_price(run) == (None, [])
    type_in(flow.write_sheet(run), 240)
    (flow.OUTPUT / "notes.xlsx").write_text("not a workbook")
    assert known_price(run) == (240, ["notes.xlsx is not a workbook of this kind", "1 from earlier workbooks"])
    type_in(flow.write_sheet(run), None)
    assert known_price(run) == (None, ["notes.xlsx is not a workbook of this kind"])


def test_the_owner_may_go_on_typing_in_an_older_workbook(run):
    behind_a_login(run)
    first = type_in(flow.write_sheet(run), 240)
    flow.write_sheet(run)  # took 240 over
    for price in (300, None, 260):
        type_in(first, price)
        assert known_price(run)[0] == price
    third = flow.write_sheet(run)  # took 260 over
    first.unlink()
    assert known_price(run)[0] == 260  # nothing else says so any more, and nothing says otherwise
    type_in(third, 280)
    assert known_price(run)[0] == 280


def test_the_log_says_how_much_was_looked_at_and_that_amazon_was_not(run):
    scouted(run)
    said = {e["step"]: e["detail"] for e in flow.research(run).log}
    assert said["Trend scout: kitchen"] == "Looked at 3 of 3 best sellers, the most promising first, and kept 1"
    assert "no saved pages" in said["Amazon.in"]


def test_a_search_that_keeps_failing_is_logged_once(run, monkeypatch):
    monkeypatch.setattr(daraz, "search", lambda term: (_ for _ in ()).throw(web.NotAllowed("Daraz was not visited")))
    item = {**best_seller(20, "Writing tablet", 300, site="pk"), "name": "LCD tablet", "search_terms": ["lcd tablet"]}
    for terms in (["lcd tablet"], ["writing pad"]):
        flow.gather(run, item, flow.catalogue(run), terms)
    assert [e["detail"] for e in run.log_entries() if "tablet" in e["detail"]] == ["No shop price from Bangladesh for LCD tablet. Daraz was not visited"]


def test_a_bad_hand_in_changes_nothing(run):
    flow.candidates(run, "kitchen")
    with pytest.raises(decisions.Rejected, match="No such file"):
        flow.accept_picks(run, "kitchen")
    hand_in(run, "kitchen", [KEEP])
    with pytest.raises(decisions.Rejected, match="bd-2 has no decision"):
        flow.accept_picks(run, "kitchen")
    assert run.read("picks/kitchen") is None


def test_from_best_seller_to_workbook(run):
    scouted(run)
    flow.search_all(run)
    found = {i["id"] for i in flow.listings(run, "bd-1")}
    assert found == {"ShopBase BD-1", "Nittoz-2", "Testshop-3", "BBazar-7"} and flow.picture(run, "bd-1").exists()

    hand_in(run, "bd-1", [{"id": "ShopBase BD-1", "match": "Exact"}, {"id": "Nittoz-2", "match": "Exact"}, {"id": "Testshop-3", "match": "Exact"},
                          {"id": "BBazar-7", "match": "Exact"}])
    flow.accept_matches(run, "bd-1")
    assert {o["listing_id"] for o in flow.pairs(run, "bd-1")} == {"ShopBase BD-1", "Nittoz-2", "Testshop-3", "BBazar-7"}
    assert flow.progress(run)[3] == ("Matches checked a second time", 0, 1, ["bd-1"])

    # The second agent sees that the cheap one is smaller and that the login one is another product.
    hand_in(run, "check-bd-1", [{"id": "ShopBase BD-1", "match": "Exact"}, {"id": "Nittoz-2", "match": "Similar", "note": "Runs on AA batteries"},
                                {"id": "Testshop-3", "match": "Different"}, {"id": "BBazar-7", "match": "Exact"}])
    flow.accept_checks(run, "bd-1")
    after = {o["listing_id"]: (o["match"], o["second_check"]) for o in flow.offers(run)}
    assert after == {"ShopBase BD-1": ("Exact", "Both say Exact"), "Nittoz-2": ("Similar", "Agents differed, stricter one used (Similar)"), "BBazar-7": ("Exact", "Both say Exact")}
    assert all(done == wanted for _, done, wanted, _ in flow.progress(run))

    sheet = openpyxl.load_workbook(flow.write_sheet(run), data_only=True)["Products"]
    header, row = ([cell.value for cell in line] for line in list(sheet.iter_rows())[:2])
    shown = dict(zip(header, row, strict=True))
    assert (shown["Best Vendor"], shown["Cost Price (৳)"], shown["Selling Multiple"], shown["Lowest shop price in Bangladesh (৳)"]) == ("ShopBase BD", 200, 3, 420)
    assert shown["Multiple if you pay that price"] == pytest.approx(600 / 420)


def test_the_ranking_holds_what_the_report_needs(run, capsys, monkeypatch):
    monkeypatch.setattr(trends, "CACHE", trends.CACHE / "other")
    monkeypatch.setattr(daraz, "best_sellers", lambda *_, **__: [
        best_seller(1, "Milk frother", 400), best_seller(2, "The same milk frother", 90, price=900.0), best_seller(3, "Desk lamp", 50)])
    run = flow.begin(["home"])
    monkeypatch.setattr(cli.Run, "latest", lambda: run)
    flow.candidates(run, "home")
    hand_in(run, "home", [KEEP, {"id": "bd-2", "keep": False, "same_as": "bd-1"}, {**KEEP, "id": "bd-3", "name": "Desk lamp", "search_terms": ["desk lamp", "table lamp"]}])
    flow.accept_picks(run, "home")
    flow.search_all(run)
    verdicts = [{"id": "ShopBase BD-1", "match": "Similar", "note": "One speed"}, {"id": "Nittoz-2", "match": "Different"},
                {"id": "Testshop-3", "match": "Similar", "note": "No stand"}, {"id": "BBazar-7", "match": "Different"}]
    hand_in(run, "bd-1", verdicts)
    flow.accept_matches(run, "bd-1")
    hand_in(run, "check-bd-1", [verdicts[0], verdicts[2], {"id": "bd-2", "match": "Exact"}])
    flow.accept_checks(run, "bd-1")
    cli.rank(Namespace())
    average, header, frother, lamp = capsys.readouterr().out.splitlines()
    assert average == "Average selling multiple: 3.00x" and len(header.split(" | ")) == len(frother.split(" | ")) == len(lamp.split(" | "))
    assert frother == ("1 | Check the item | bd-1 | Milk frother | 400 | ৳600 | ShopBase BD | ৳200, own shop ৳700 | 3.00x | Similar: One speed | Both say Similar | ৳900, 4.50x | - | "
                       "Testshop (money complaints) (similar item), 0.86x at its shop price of ৳700. No stand")
    assert lamp == "- | No vendor found | bd-3 | Desk lamp | 50 | ৳600 | - | - | - | - | - | - | - | -"


def test_a_new_sheet_never_replaces_an_older_one(run):
    assert flow.write_sheet(run) != flow.write_sheet(run)


def test_a_dropped_product_is_gone_with_its_reason(run):
    scouted(run)
    flow.drop(run, "bd-1", "Too bulky")
    assert [p["id"] for p in flow.products(run)] == ["bd-4"]
    assert any(s["reason"] == "Too bulky" for s in flow.research(run).skipped)


def with_stock(run, monkeypatch, *stock):
    monkeypatch.setattr(suppliers, "saved_catalogue", lambda started: suppliers.Catalogue(stock))
    scouted(run)
    flow.search_all(run)


def test_the_commands_after_start_visit_no_supplier(run, monkeypatch):
    asked_for = []
    monkeypatch.setattr(suppliers, "catalogue", lambda log=None: pytest.fail("the suppliers were visited"))
    monkeypatch.setattr(suppliers, "saved_catalogue", lambda started: asked_for.append(started) or suppliers.Catalogue([listing(2, "Nittoz", "Milk frother wand", 150)]))
    scouted(run)
    flow.supply(run, {"bd-1": ["milk frother"]})
    flow.search_all(run)
    monkeypatch.setattr(cli.Run, "latest", lambda: run)
    cli.find(Namespace(product="bd-1", terms=["frother"]))
    assert len(asked_for) == 3 and {day.isoformat(timespec="minutes") for day in asked_for} == {run.settings["started_at"]}


def test_a_start_without_any_supplier_says_why(run, monkeypatch):
    monkeypatch.setattr(suppliers, "catalogue", lambda log: log("Nittoz", "Failed", "No listings from this platform: closed today") or suppliers.Catalogue([]))
    with pytest.raises(flow.NotReady, match="No supplier was read(.|\\n)*closed today"):
        flow.begin()


def test_a_similar_listing_takes_over_when_the_check_strikes_out_the_exact_one(run, monkeypatch):
    with_stock(run, monkeypatch, listing(1, "Nittoz", "Milk frother stand only", 90), listing(2, "Nittoz", "Milk frother AA battery", 200))
    hand_in(run, "bd-1", [{"id": "Nittoz-1", "match": "Exact"}, {"id": "Nittoz-2", "match": "Similar", "note": "Runs on AA batteries"}])
    flow.accept_matches(run, "bd-1")
    second = {"id": "Nittoz-2", "match": "Similar", "note": "Runs on AA batteries"}
    for first, left in (("Exact", ["Nittoz-1"]), ("Different", ["Nittoz-2"])):
        hand_in(run, "check-bd-1", [{"id": "Nittoz-1", "match": first}, second])
        flow.accept_checks(run, "bd-1")
        assert [o["listing_id"] for o in flow.offers(run)] == left


def test_two_sizes_that_a_scout_keeps_under_one_name_both_stay(run):
    flow.candidates(run, "kitchen")
    hand_in(run, "kitchen", [{**KEEP, "variant": "One whisk"}, {**KEEP, "id": "bd-2", "variant": "Two whisks"}, {"id": "bd-3", "keep": False, "reason": "Too few sales"}])
    flow.accept_picks(run, "kitchen")
    assert [p["id"] for p in flow.products(run)] == ["bd-1", "bd-2"]


def test_drops_and_searches_at_the_same_time_lose_nothing(run, monkeypatch):
    items = [best_seller(n, f"Lamp {n}", 90) for n in range(20, 26)]
    run.write("picks/home", {"kept": [{**i, "name": f"Lamp {i['id']}", "category": "home", "twins": []} for i in items], "skipped": []})
    ids = [i["id"] for i in items]
    slow_read = run.__class__.read

    def read(self, name, default=None):
        value = slow_read(self, name, default)
        time.sleep(0.01)  # long enough for another command to get in between
        return value

    monkeypatch.setattr(run.__class__, "read", read)
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda product_id: flow.drop(run, product_id, "Too bulky"), ids))
        assert set(run.read("dropped")) == set(ids)
        stock = suppliers.Catalogue(listing(n, "Nittoz", f"{word} lamp", 100) for n, word in enumerate(("red", "blue", "green", "black")))
        list(pool.map(lambda word: flow.gather(run, items[0], stock, [f"{word} lamp"]), ("red", "blue", "green", "black")))
    assert len(run.read("listings/bd-20")) == 4


def test_the_reason_for_a_drop_holds_words_and_no_figures(run):
    scouted(run)
    for reason, problem in (("Costs ৳900 at Nittoz", "take '৳9' out of the reason"), (" ", "say why")):
        with pytest.raises(decisions.Rejected, match=problem):
            flow.drop(run, "bd-1", reason)
    assert run.read("dropped") is None


def test_a_dropped_product_that_a_scout_keeps_again_is_named(run, capsys, monkeypatch):
    scouted(run)
    flow.drop(run, "bd-1", "Too bulky")
    monkeypatch.setattr(cli.Run, "latest", lambda: run)
    cli.pick(Namespace(category="kitchen"))
    assert "bd-1 | Milk frother | Standard | stays dropped: Too bulky" in capsys.readouterr().out


def test_an_item_that_sells_for_less_elsewhere_in_bangladesh_is_no_launch(run, capsys, monkeypatch):
    """The best seller costs 900, and the same item goes for 420 at another seller. At a cost of 300 that leaves 1.4x."""
    monkeypatch.setattr(trends, "CACHE", trends.CACHE / "other")
    monkeypatch.setattr(daraz, "best_sellers", lambda *_, **__: [best_seller(1, "Milk frother", 400, price=900.0), best_seller(2, "The same milk frother", 90, price=420.0)])
    run = flow.begin(["home"])
    flow.candidates(run, "home")
    hand_in(run, "home", [KEEP, {"id": "bd-2", "keep": False, "same_as": "bd-1"}])
    flow.accept_picks(run, "home")
    monkeypatch.setattr(suppliers, "saved_catalogue", lambda started: suppliers.Catalogue([listing(1, "ShopBase BD", "Milk frother", 300)]))
    flow.search_all(run)
    hand_in(run, "bd-1", [{"id": "ShopBase BD-1", "match": "Exact"}])
    flow.accept_matches(run, "bd-1")
    monkeypatch.setattr(cli.Run, "latest", lambda: run)
    for verdict, status, lowest in (({"match": "Similar", "note": "One whisk"}, "Launch", "-"), ({"match": "Exact"}, "Thin margin", "৳420, 1.40x")):
        hand_in(run, "check-bd-1", [{"id": "ShopBase BD-1", "match": "Exact"}, {"id": "bd-2", **verdict}])
        flow.accept_checks(run, "bd-1")
        cli.rank(Namespace())
        header, row = (line.split(" | ") for line in capsys.readouterr().out.splitlines()[1:3])
        shown = dict(zip(header, row, strict=True))
        assert (shown["status"], shown["lowest price the same item sells at in Bangladesh, if lower"]) == (status, lowest)


def command(monkeypatch, *words):
    """What a command says when it stops, the way a shell runs it."""
    monkeypatch.setattr("sys.argv", ["dropship", *words])
    monkeypatch.setattr(cli.os, "chdir", lambda _: None)
    with pytest.raises(SystemExit) as stopped:
        cli.main()
    return str(stopped.value)


def test_a_file_that_is_missing_or_no_json_is_named_and_no_crash(run, tmp_path, monkeypatch):
    broken = tmp_path / "broken.json"
    broken.write_text("[{]")
    assert "cannot be read: No such file" in command(monkeypatch, "platforms", str(tmp_path / "none.json"))
    assert f"{broken} is not valid JSON" in command(monkeypatch, "platforms", str(broken))
    monkeypatch.setattr(cli.Run, "latest", lambda: run)
    flow.candidates(run, "kitchen")
    assert "cannot be read: No such file" in command(monkeypatch, "pick", "kitchen")


def test_without_internet_a_command_says_so_and_does_not_crash(run, monkeypatch):
    def fails(*_, **__):
        raise httpx.ConnectError("Name or service not known")

    before = set(store.RUNS.iterdir())
    monkeypatch.setattr(web, "get", fails)
    monkeypatch.setattr(fx, "rates_to_bdt", real_rates)
    assert "No exchange rates" in (said := command(monkeypatch, "start")) and "Name or service not known" in said
    monkeypatch.setattr(web, "get", lambda _: web.Page("", 200, '{"result": "success", "rates": {}}', ""))
    assert "No exchange rates" in command(monkeypatch, "start")
    assert set(store.RUNS.iterdir()) == before  # nothing half done is left behind
    monkeypatch.setattr(web, "get", fails)
    assert "Name or service not known" in command(monkeypatch, "categories", "kitchen-dining")
