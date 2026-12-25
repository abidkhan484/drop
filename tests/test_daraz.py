import json

import pytest

from dropship import daraz, web
from dropship.daraz import Unexpected, parse_listing


def item(**changes):
    return {
        "itemId": "100000001", "name": "Oil spray bottle 470ml", "itemUrl": "//www.daraz.com.bd/products/oil-i100000001.html?spm=1", "image": "https://img/x.jpg",
        "price": "300", "itemSoldCntShow": "250 Sold/Month", "querystring": "sale=250&ip=1.2.3.4", "ratingScore": "4.6225", "review": "120",
        "brandName": "No Brand", "sellerName": "Shop", "location": "Dhaka", **changes,
    }


def answer(*items, breadcrumb=("Kitchen",)):
    return {"mods": {"breadcrumb": list(breadcrumb), "listItems": list(items)}}


def test_the_exact_monthly_count_is_read_not_the_rounded_label():
    (row,) = parse_listing(answer(item(name="Oil\r\n spray ", itemSoldCntShow="1.0K Sold/Month", querystring="sale=1049")), "pk", "/kitchen-dining/", monthly=True)
    assert row["title"] == "Oil spray"
    assert (row["id"], row["sales_30d"], row["price"], row["currency"], row["rating"], row["reviews"]) == ("pk-100000001", 1049, 300, "PKR", 4.6, 120)
    assert row["url"] == "https://www.daraz.com.bd/products/oil-i100000001.html" and row["brand"] == ""
    assert "1.2.3.4" not in str(row)


def test_lifetime_sales_are_never_stored_as_monthly_sales():
    lifetime = answer(item(itemSoldCntShow="72.6K sold"))
    with pytest.raises(Unexpected, match="does not fit"):
        parse_listing(lifetime, "bd", "/kitchen-dining/", monthly=True)
    (row,) = parse_listing(lifetime, "bd", "/tag/oil-spray/", monthly=False)
    assert "sales_30d" not in row and row["sales_total"] == 250


def test_an_unknown_category_is_not_taken_for_data():
    with pytest.raises(Unexpected, match="does not know"):
        parse_listing(answer(item(), breadcrumb=()), "bd", "/sports-outdoors/", monthly=True)
    with pytest.raises(Unexpected, match="no product list"):
        parse_listing({"ret": ["blocked"]}, "bd", "/kitchen-dining/", monthly=True)


def test_a_count_without_its_label_is_no_monthly_count():
    (row,) = parse_listing(answer(item(itemSoldCntShow=None, querystring="sale=72600")), "bd", "/kitchen-dining/", monthly=True)
    assert row["sales_30d"] is None


def test_one_odd_item_does_not_cost_the_whole_list():
    rows = parse_listing(answer(item(name=None), item(price="on request"), item(price="1,299")), "bd", "/kitchen-dining/", monthly=True)
    assert [r["price"] for r in rows] == [1299]
    with pytest.raises(Unexpected, match="no product list"):
        parse_listing({"mods": None}, "bd", "/kitchen-dining/", monthly=True)


def test_an_answer_from_another_country_is_not_taken_for_this_one(monkeypatch):
    page = web.Page("https://www.daraz.com.bd/kitchen-dining/", 200, json.dumps(answer(item())), "")
    monkeypatch.setattr(web, "get", lambda *_, **__: page)
    assert daraz.best_sellers("kitchen-dining", site="bd")
    with pytest.raises(Unexpected, match="Daraz Pakistan led to www.daraz.com.bd"):
        daraz.best_sellers("kitchen-dining", site="pk")
