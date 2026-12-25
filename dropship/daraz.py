"""Reads Daraz's own monthly sales counts. Daraz publishes them for Bangladesh, Pakistan, Sri Lanka and Nepal.

Only addresses that Daraz's robots.txt allows are used: category pages and /tag/ pages, never /catalog/.
With sort=order the sold figure is units this month. In every other order it is units since listing.
"""

import re
from urllib.parse import parse_qsl, urlsplit

from dropship import web
from dropship.reading import good_rows, number

SITES = {
    "bd": ("www.daraz.com.bd", "BDT", "Daraz Bangladesh"),
    "pk": ("www.daraz.pk", "PKR", "Daraz Pakistan"),
    "lk": ("www.daraz.lk", "LKR", "Daraz Sri Lanka"),
    "np": ("www.daraz.com.np", "NPR", "Daraz Nepal"),
}


class Unexpected(Exception):
    """The answer is not the data asked for, so nothing from it may be stored."""


def parse_listing(data: dict, site: str, path: str, monthly: bool) -> list[dict]:
    mods = data.get("mods") if isinstance(data, dict) else None
    if not isinstance(mods, dict):
        raise Unexpected(f"Daraz sent no product list for {path}")
    if not path.startswith("/tag/") and not mods.get("breadcrumb"):
        raise Unexpected(f"Daraz does not know the category {path}")
    try:
        return good_rows(mods.get("listItems") or [], lambda item: _row(item, site, path, monthly))
    except ValueError as error:
        raise Unexpected(f"{path}: {error}") from None


def _row(item: dict, site: str, path: str, monthly: bool) -> dict:
    label = (item.get("itemSoldCntShow") or "").lower()
    if label and ("month" in label) != monthly:
        raise Unexpected(f"The sold label {label!r} does not fit {path}: Daraz changed something")
    # The label is rounded, "1.0K Sold/Month". The exact count stands beside it, but only the label says what it counts.
    sold = dict(parse_qsl(item.get("querystring") or "")).get("sale", "") if label else ""
    brand, (_, currency, source) = item.get("brandName") or "", SITES[site]
    return {
        "id": f"{site}-{item['itemId']}",
        "title": " ".join(item["name"].split()),  # some titles hold line breaks
        "url": re.sub(r"^//", "https://", item["itemUrl"].split("?")[0]),
        "image": item.get("image"),
        "source": source,
        "price": number(item.get("price")),
        "currency": currency,
        "sales_30d" if monthly else "sales_total": int(sold) if sold.isdigit() else None,
        "rating": round(number(item.get("ratingScore")) or 0, 1) or None,
        "reviews": int(item["review"]) if str(item.get("review") or "").isdigit() else 0,
        "brand": "" if brand.lower() == "no brand" else brand,
        "seller": item.get("sellerName") or "",
        "ships_from": item.get("location") or "",
        "fetched_at": web.now(),
    }


def _read(path: str, site: str, **params) -> dict:
    host, _, name = SITES[site]
    answer = web.get(f"https://{host}{path}", params={"ajax": "true", "page": 1, **params}, headers={"Accept": "application/json"})
    if (led_to := urlsplit(answer.url).hostname) != host:  # its prices would be in another currency
        raise Unexpected(f"{name} led to {led_to}")
    try:
        return answer.json()
    except ValueError:
        raise Unexpected(f"Daraz sent a web page instead of data for {path}. The category name may be wrong.") from None


def best_sellers(category: str, *, site: str = "bd", price: str | None = None, new: bool = False) -> list[dict]:
    """The 40 best sellers of the month. price is a range in the site's own currency, such as '250-700'."""
    options = {"price": price} if price else {}
    if new:
        options["service"] = "New_Arrival"
    path = f"/{category}/"
    return parse_listing(_read(path, site, sort="order", **options), site, path, monthly=True)


def subcategories(category: str, site: str = "bd") -> list[tuple[str, str]]:
    """(address, name) of the categories inside a category."""
    mods = _read(f"/{category}/", site, sort="order").get("mods") or {}
    filters = (mods.get("filter") or {}).get("filterItems") or []
    return [(o["value"], o["title"]) for f in filters if f.get("name") == "category" for o in f.get("options") or []]


def search(term: str, site: str = "bd") -> list[dict]:
    """Best match first. Use this for price checks: the monthly order mixes in loosely related items."""
    path = f"/tag/{'-'.join(re.findall(r'[a-z0-9]+', term.lower()))}/"
    return parse_listing(_read(path, site, sort="popularity"), site, path, monthly=False)
