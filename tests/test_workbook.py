"""The workbook's formulas must give the same answers as the Python rules, and match the video's sheet."""

import shutil
import subprocess
from datetime import date

import openpyxl
import pytest

from dropship.rows import Research, Settings, best_first
from dropship.vendors import Weights
from dropship.workbook import PRICE, Typed, build_workbook, typed_prices

SETTINGS = Settings(
    fx_to_bdt={"BDT": 1, "INR": 1.344}, fx_note="test rate", own_low=2.5, own_high=3, band_low=671, band_high=2015,
    weights=Weights(0.5, 0.5, 40),
)
VIDEO = [
    ("Astronaut Galaxy Projector", 4000, 689, 528),
    ("Lizard Repellent", 8000, 379, 54),
    ("Cervical Pillow", 3000, 597, 120),
    ("Pushup Board", 6000, 299, 345),
    ("Karaoke", 6000, 547, 278),
    ("LED Writing Pad", 3000, 166, 80),
]
PLATFORMS = [
    {"name": "Trusted", "url": "https://trusted.example", "reliability": 90, "popularity_rank": 1},
    {"name": "Average", "url": "https://average.example", "reliability": 60, "popularity_rank": 2},
    {"name": "Shady", "url": "https://shady.example", "reliability": 20, "popularity_rank": 3},
    {"name": "Unrated", "url": "https://unrated.example", "reliability": None},
]


def product(i, name, sales, price, currency="INR"):
    return {
        "id": f"p{i}", "name": name, "variant": "Standard", "category": "Test", "source": "amazon.in",
        "url": f"https://www.amazon.in/dp/B{i:09d}", "sales_30d": sales, "price": price, "currency": currency,
    }


def offer(pid, vendor, price, **changes):
    return {
        "product_id": pid, "vendor": vendor, "title": f"{vendor} listing", "url": f"https://{vendor.lower()}.example/{pid}",
        "match": "Exact", "price": price, "price_type": "Reseller", "stock": "In stock", "min_qty": 1, **changes,
    }


def video_research():
    """The video's six rows, with its rupee costs converted so that the multiples stay the same."""
    products = [product(i, name, sales, price) for i, (name, sales, price, _) in enumerate(VIDEO)]
    offers = [offer(f"p{i}", "Trusted", cost * 1.344) for i, (_, _, _, cost) in enumerate(VIDEO)]
    return Research("video", SETTINGS, products, offers, PLATFORMS)


def messy_research():
    """Several vendors, a tie, unusable offers, a product nobody sells and one with no sales figure."""
    products = [
        product(0, "Neck pillow", 3000, 597),
        product(1, 'LED "magic" pad & pen', 3000, 420, "BDT"),
        product(2, "Nobody sells this", 500, 300),
        product(3, "No sales figure", None, 900, "BDT"),
        product(4, "Only bad offers", 100, 900, "BDT"),
        product(5, "Price behind a login", 700, 1000, "BDT"),
        product(6, "Only a similar one behind a login", 90, 500, "BDT"),
    ]
    products[0]["market_price"] = 650
    products[3]["market_price"] = 5000
    products[1]["twins"] = [product(9, "Same pad, dearer", 118, 1199, "BDT")]
    offers = [
        offer("p0", "Average", 200), offer("p0", "Trusted", 210), offer("p0", "Shady", 20), offer("p0", "Unrated", 15),
        offer("p0", "Trusted", 40, match="Similar"),
        offer("p1", "Average", 150), offer("p1", "Average", 150, title="Same price twice"),
        offer("p1", "Trusted", 90, match="Different"), offer("p1", "Trusted", 95, stock="Out of stock"),
        offer("p3", "Trusted", 300, match="Similar", min_qty=None),
        offer("p4", "Trusted", 100, min_qty=12), offer("p4", "Trusted", 100, price_type="Retail"),
        offer("p4", "Trusted", None), offer("gone", "Trusted", 1),
        offer("p5", "Average", None, price_type="Login needed", shop_price=900), offer("p5", "Trusted", 950, price_type="Retail"),
        offer("p5", "Trusted", None, price_type="Login needed", shop_price=1000), offer("p5", "Shady", None, price_type="Login needed", shop_price=100),
        offer("p5", "Trusted", None, price_type="Login needed", shop_price=950, match="Similar", title="Similar one"),
        offer("p6", "Average", None, price_type="Login needed", shop_price=250, match="Similar"),
        offer("p6", "Average", None, price_type="Login needed", shop_price=250, match="Similar", title="Same price twice"),
        offer("p0", "Average", None, price_type="Login needed", second_check="Both say Exact"),
    ]
    return Research("messy", SETTINGS, products, offers, PLATFORMS)


def thin_research():
    """Every multiple is low, so beating the average is not enough to launch."""
    products = [product(0, "Rice cooker", 98, 715, "BDT"), product(1, "Kettle", 200, 660, "BDT")]
    return Research("thin", SETTINGS, products, [offer("p0", "Trusted", 480), offer("p1", "Trusted", 600)], PLATFORMS)


def similar_research():
    """The best multiple belongs to a vendor whose item is not the same."""
    products = [product(0, "Baby carrier", 92, 900, "BDT"), product(1, "Oil spray", 300, 540, "BDT"), product(2, "Kettle", 200, 660, "BDT")]
    offers = [offer("p0", "Trusted", 200, match="Similar"), offer("p1", "Trusted", 180), offer("p2", "Trusted", 600)]
    return Research("similar", SETTINGS, products, offers, PLATFORMS)


def tied_research():
    """Two products share a multiple that has no end, their vendor has money complaints, and a third waits for a login."""
    products = [product(0, "Tied one", 10, 900, "BDT"), product(1, "Tied two", 20, 1200, "BDT"), product(2, "Kettle", 30, 100, "BDT"), product(3, "Lamp", 5, 500, "BDT")]
    offers = [offer("p0", "Trusted", 270), offer("p1", "Trusted", 360), offer("p2", "Average", 100),
              offer("p3", "Trusted", None, price_type="Login needed", shop_price=400, match="Similar")]
    return Research("tied", SETTINGS, products, offers, [{**PLATFORMS[0], "money_complaints": True}, *PLATFORMS[1:]])


def undercut_research():
    """Both beat the average at the price of the best seller, but the first sells for less elsewhere in Bangladesh. The addresses
    of its vendors are longer than Excel can open from a formula."""
    long = "https://trusted.example/" + "x" * 240
    products = [product(0, "Milk frother", 400, 900, "BDT"), product(1, "Oil spray", 300, 540, "BDT"), product(2, "Kettle", 200, 660, "BDT")]
    products[0] |= {"market_price": 420, "market_url": "https://shop.example/frother"}
    products[1]["market_price"] = 540
    offers = [offer("p0", "Trusted", 300, url=long), offer("p1", "Trusted", 180), offer("p2", "Trusted", 600),
              offer("p0", "Average", None, price_type="Login needed", shop_price=280, url=long + "y")]
    return Research("undercut", SETTINGS, products, offers, PLATFORMS)


def values(path):
    book = openpyxl.load_workbook(path, data_only=True)
    return {ws.title: [[cell.value for cell in row] for row in ws.iter_rows()] for ws in book}


def recalculated(path, folder, edit=lambda book: None):
    """Drops every stored value and lets LibreOffice work the formulas out by itself, after an optional edit."""
    stripped = folder / "stripped" / path.name
    stripped.parent.mkdir()
    book = openpyxl.load_workbook(path)
    edit(book)
    book.save(stripped)
    subprocess.run(
        ["soffice", f"-env:UserInstallation=file://{folder}/profile", "--headless", "--convert-to", "xlsx",
         "--outdir", str(folder / "out"), str(stripped)],
        check=True, capture_output=True, timeout=90,
    )
    return values(folder / "out" / path.name)


def column(sheet, header, top=0):
    index = sheet[top].index(header)
    return [row[index] for row in sheet[top + 1:]]


def test_the_video_sheet_comes_out_the_same(tmp_path):
    book = values(build_workbook(video_research(), tmp_path / "video.xlsx"))
    assert column(book["Products"], "Selling Multiple") == pytest.approx(
        [1.304924242, 7.018518519, 4.975, 0.8666666667, 1.967625899, 2.075], rel=1e-8
    )
    assert [n for n in column(book["Launch"], "Product", top=5) if n] == ["Lizard Repellent", "Cervical Pillow"]
    assert column(book["Products"], "Status") == ["Below average", "Launch", "Launch", "Below average", "Below average", "Below average"]
    assert book["Launch"][0][0] == pytest.approx(3.0346, abs=1e-4)


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice is not installed")
@pytest.mark.parametrize("research", [video_research, messy_research, thin_research, similar_research, tied_research, undercut_research])
def test_formulas_agree_with_the_stored_values(research, tmp_path):
    path = build_workbook(research(), tmp_path / "book.xlsx")
    stored, fresh = values(path), recalculated(path, tmp_path)
    assert stored.keys() == fresh.keys()
    different = []
    for name in stored:
        for r, (a_row, b_row) in enumerate(zip(stored[name], fresh[name], strict=True), start=1):
            for c, (a, b) in enumerate(zip(a_row, b_row, strict=True)):
                a, b = (None if value == "" else value for value in (a, b))  # an empty formula result reads back as either
                same = a == pytest.approx(b, rel=1e-6) if isinstance(a, (int, float)) and isinstance(b, (int, float)) else a == b
                if not same:
                    different.append(f"{name} row {r}, {stored[name][0][c] or c}: stored {a!r}, recalculated {b!r}")
    assert not different, "\n".join(different)


def test_products_with_the_same_multiple_both_reach_the_launch_tab(tmp_path):
    book = values(build_workbook(tied_research(), tmp_path / "tied.xlsx"))
    assert column(book["Products"], "Launch order") == [1, 2, None, None]
    assert [n for n in column(book["Launch"], "Product", top=5) if n] == ["Tied one", "Tied two"]


def test_a_vendor_with_money_complaints_carries_a_warning(tmp_path):
    products = values(build_workbook(tied_research(), tmp_path / "tied.xlsx"))["Products"]
    assert column(products, "Best Vendor") == ["Trusted (money complaints)", "Trusted (money complaints)", "Average", None]
    assert column(products, "Vendor to log in to first")[-1] == "Trusted (money complaints) (similar item)"


def test_every_formula_works_in_older_excel_versions(tmp_path):
    book = openpyxl.load_workbook(build_workbook(messy_research(), tmp_path / "messy.xlsx"))
    formulas = [cell.value for sheet in book for row in sheet.iter_rows() for cell in row if cell.data_type == "f"]
    assert formulas and not [f for f in formulas if "_xlfn" in f]  # the mark of functions that came after Excel 2007


def test_the_best_products_come_first(tmp_path):
    book = values(build_workbook(best_first(messy_research()), tmp_path / "messy.xlsx"))
    assert column(book["Products"], "Product") == [
        "Neck pillow", "No sales figure", 'LED "magic" pad & pen', "Only a similar one behind a login", "Price behind a login", "Nobody sells this", "Only bad offers"]


def test_twins_show_the_highest_price_people_pay(tmp_path):
    products = values(build_workbook(messy_research(), tmp_path / "messy.xlsx"))["Products"]
    pad = dict(zip(products[0], products[2], strict=True))
    assert (pad["Selling Price (৳)"], pad["Highest price the same item sells at (৳)"], pad["Sellers of the same item seen"]) == (420, 1199, 2)
    assert (pad["Last 30 day sales of all of them"], pad["Multiple at the highest price"]) == (3118, pytest.approx(1199 / 150))


def test_a_product_that_only_beats_a_low_average_is_marked_as_thin(tmp_path):
    book = values(build_workbook(thin_research(), tmp_path / "thin.xlsx"))
    assert column(book["Products"], "Status") == ["Thin margin", "Below average"]
    assert column(book["Launch"], "Status", top=5)[0] == "Thin margin"
    assert "none is ready to sell yet" in book["Launch"][0][1]


def test_a_product_that_others_in_bangladesh_sell_for_less_is_marked_as_thin(tmp_path):
    path = build_workbook(undercut_research(), tmp_path / "undercut.xlsx")
    products = values(path)["Products"]
    assert column(products, "Status") == ["Thin margin", "Launch", "Below average"]
    assert column(products, "Multiple at that price")[:2] == [pytest.approx(1.4), 3]
    cell = openpyxl.load_workbook(path)["Products"].cell(2, products[0].index("Lowest shop price in Bangladesh (৳)") + 1)
    assert cell.value == 420 and cell.hyperlink.target == "https://shop.example/frother"  # a number that formulas can use, and a link


def test_an_address_that_excel_cannot_open_from_a_formula_is_no_link(tmp_path):
    book = values(build_workbook(undercut_research(), tmp_path / "undercut.xlsx"))
    assert column(book["Products"], "Supplier Link") == ["In Vendor Prices", "Open", "Open"]
    assert column(book["Launch"], "Supplier Link", top=5)[:2] == ["In Vendor Prices", "Open"]
    assert column(book["Products"], "Vendor to log in to first") == ["Average", None, None]


def test_the_launch_tab_has_room_for_every_product(tmp_path):
    products = [product(n, f"Lamp {n}", 10, 900 - n, "BDT") for n in range(25)]
    offers = [offer(f"p{n}", "Trusted", 300 if n < 20 else 1500) for n in range(25)]
    book = values(build_workbook(Research("many", SETTINGS, products, offers, PLATFORMS), tmp_path / "many.xlsx"))
    assert [n for n in column(book["Launch"], "Product", top=5) if n] == [f"Lamp {n}" for n in range(20)]


def test_a_high_multiple_on_a_different_item_is_never_marked_for_launch(tmp_path):
    book = values(build_workbook(similar_research(), tmp_path / "similar.xlsx"))
    assert column(book["Products"], "Status") == ["Check the item", "Launch", "Below average"]


def test_the_best_vendor_is_the_trusted_one_and_bad_offers_never_win(tmp_path):
    book = values(build_workbook(messy_research(), tmp_path / "messy.xlsx"))
    assert column(book["Products"], "Best Vendor") == ["Trusted", "Average", None, "Trusted", None, None, None]
    assert column(book["Products"], "Status")[-3:] == ["No vendor found", "Price behind a login", "Price behind a login"]
    assert "gone" not in str(book["Vendor Prices"])


def test_the_vendor_to_log_in_to_is_chosen_like_the_best_vendor(tmp_path):
    products = values(build_workbook(messy_research(), tmp_path / "messy.xlsx"))["Products"]
    names, costs, multiples = (column(products, h)[-2:] for h in ("Vendor to log in to first", "Its public shop price (৳)", "Multiple if you pay that price"))
    assert (names, costs) == (["Trusted (similar item)", "Average (similar item)"], [950, 250])  # a lead may be a similar item, and says so
    assert multiples == [pytest.approx(1000 / 950), 2]


def test_the_yellow_cell_to_fill_in_first_is_darker_than_the_others(tmp_path):
    book = openpyxl.load_workbook(build_workbook(messy_research(), tmp_path / "messy.xlsx"), data_only=True)
    sheet = book["Vendor Prices"]
    header = [c.value for c in sheet[1]]
    price, key = (openpyxl.utils.get_column_letter(header.index(name) + 1) for name in (PRICE, "Login first key"))
    marks = [(str(cells.sqref), rule.formula[0]) for cells in sheet.conditional_formatting for rule in cells.rules]
    assert (f"{price}2:{price}{sheet.max_row}", f'LEN({key}2)>0') in marks
    first = [row for row in sheet.iter_rows(min_row=2, values_only=True) if row[header.index("Login first key")]]
    assert [(row[header.index("Product")], row[header.index("Vendor's own shop price (৳)")]) for row in first] == [
        ("Price behind a login", 950), ("Only a similar one behind a login", 250), ("Only a similar one behind a login", 250)]


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice is not installed")
def test_typing_a_login_price_brings_that_vendor_into_the_comparison(tmp_path):
    path = build_workbook(messy_research(), tmp_path / "book.xlsx")
    header = values(path)["Vendor Prices"][0]

    def type_price(book):
        for row in book["Vendor Prices"].iter_rows(min_row=2):
            cells = {name: row[header.index(name)] for name in ("Product", "Vendor", "Price type", "Match", PRICE)}
            if [cells[name].value for name in ("Product", "Vendor", "Price type", "Match")] == ["Price behind a login", "Trusted", "Login needed", "Exact"]:
                cells[PRICE].value = 250

    products = recalculated(path, tmp_path, type_price)["Products"]
    typed = dict(zip(products[0], products[6], strict=True))
    assert (typed["Best Vendor"], typed["Cost Price (৳)"], typed["Selling Multiple"], typed["Status"]) == ("Trusted", 250, 4, "Launch")
    assert (typed["Vendor to log in to first"], typed["Its public shop price (৳)"]) == ("Trusted (similar item)", 950)  # the next one to try


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice is not installed")
def test_the_owner_can_correct_a_match_and_note_a_competitor_ad(tmp_path):
    research = similar_research()
    research.products += [product(3, "Lamp", 5, 500, "BDT"), product(4, "Fan", 5, 500, "BDT")]
    research.offers += [offer(p, "Trusted", None, price_type="Login needed", shop_price=400, match="Similar") for p in ("p3", "p4")]
    path = build_workbook(research, tmp_path / "book.xlsx")

    def correct(book):
        offers, products = book["Vendor Prices"], book["Products"]
        match = [c.value for c in offers[1]].index("Match") + 1
        for row, verdict in ((2, "Exact"), (5, "Different"), (6, "Exact")):
            offers.cell(row, match).value = verdict
        products.cell(2, [c.value for c in products[1]].index("Competitor ad (paste its link here)") + 1).value = "https://ad.example"

    book = recalculated(path, tmp_path, correct)
    first, second = (dict(zip(book["Launch"][5], row, strict=True)) for row in book["Launch"][6:8])
    assert (first["Product"], first["Status"], first["Competitor Ad (paste it in Products)"]) == ("Baby carrier", "Launch", "https://ad.example")
    assert (second["Product"], second["Competitor Ad (paste it in Products)"] or None) == ("Oil spray", None)
    assert column(book["Products"], "Status")[-2:] == ["No vendor found", "Price behind a login"]
    assert [v or None for v in column(book["Products"], "Vendor to log in to first")[-2:]] == [None, "Trusted"]  # no longer a similar item


def test_typed_prices_are_read_back_with_the_day(tmp_path):
    research = messy_research()
    path = build_workbook(research, tmp_path / "book.xlsx")
    assert typed_prices(path) == {}
    book = openpyxl.load_workbook(path)
    sheet = book["Vendor Prices"]
    header = [c.value for c in sheet[1]]
    typed = [row for row in sheet.iter_rows(min_row=2) if row[header.index("Price type")].value == "Login needed"]
    for row, price in zip(typed, (130, "৳140", 0), strict=False):
        row[header.index(PRICE)].value = price
    book.save(path)
    (address, found), = typed_prices(path).items()  # the one with a sign in front and the zero are no prices
    assert found == Typed(130, date.today().isoformat(), "book.xlsx")

    for o in research.offers:
        if o["url"] == address and o["price_type"] == "Login needed":
            o |= {"price": 130, "typed_before": 130, "typed_in": "book.xlsx", "fetched_at": "Typed 2026-12-01"}
    path = build_workbook(research, tmp_path / "next.xlsx")
    assert typed_prices(path)[address] == Typed(130, "2026-12-01", "book.xlsx")  # taken over, not typed again

    for clear, expected in (("Price read", Typed(130, date.today().isoformat(), "book.xlsx")), (PRICE, Typed(None, date.today().isoformat(), "next.xlsx"))):
        book = openpyxl.load_workbook(path)
        for row in book["Vendor Prices"].iter_rows(min_row=2):
            if row[header.index(PRICE)].value == 130:
                row[header.index(clear)].value = None
        book.save(path)
        assert typed_prices(path)[address] == expected


def test_an_empty_run_still_produces_a_readable_workbook(tmp_path):
    book = values(build_workbook(Research("empty", SETTINGS, [], [], []), tmp_path / "empty.xlsx"))
    assert set(book) == {"Products", "Vendor Prices", "Platforms", "Launch", "Settings", "Skipped", "Run Log"}
