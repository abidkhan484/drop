"""Reads Amazon.in pages that you saved from your own browser. It never contacts Amazon.

The robots.txt of Amazon.in asks AI agents to stay away, so no script or agent opens an Amazon page.
Amazon shows its sales figure as a minimum: "4K+ bought in past month" is at least 4,000.
"""

import re
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote

from bs4 import BeautifulSoup

from dropship.reading import good_rows

UNITS = {"": 1, "K": 1_000, "L": 100_000, "M": 1_000_000}
BLOCK_PAGE = re.compile(r"validatecaptcha|api-services-support@amazon\.com", re.IGNORECASE)


class NotReadable(Exception):
    pass


def _text(node, selector: str) -> str:
    found = node.select_one(selector)
    return re.sub(r"[\s\u200e\u200f]+", " ", found.get_text(" ")).strip() if found else ""


def _number(text: str) -> float | None:
    found = re.search(r"\d[\d,]*(?:\.\d+)?", text)
    return float(found[0].replace(",", "")) if found else None


def _rupees(text: str) -> float | None:
    """The first price in rupees. To a visitor from abroad, Amazon can show dollars."""
    found = re.search(r"₹\s*(\d.*)", text)
    return _number(found[1]) if found else None


def bought_in_past_month(text: str) -> int | None:
    """'4K+ bought in past month' gives 4000. Weekly figures are not monthly ones, so they give None."""
    found = re.search(r"([\d,.]+)\s*([KLM]?)\+?\s*bought in past month", re.sub(r"\s+", " ", text), re.IGNORECASE)
    return round(float(found[1].replace(",", "")) * UNITS[found[2].upper()]) if found else None


def _product(asin: str, saved_at: str, **fields) -> dict:
    return {
        "id": f"amazon-{asin}", "url": f"https://www.amazon.in/dp/{asin}", "source": "Amazon.in", "currency": "INR", "brand": "", "seller": "",
        "fetched_at": saved_at, **fields,
    }


def parse(html: str, saved_at: str) -> list[dict]:
    """The products of a page. The image is the address that the page gives for it."""
    if BLOCK_PAGE.search(html[:60_000]) and len(html) < 20_000:
        raise NotReadable("this is Amazon's block page, not a product page")
    soup = BeautifulSoup(html, "html.parser")
    results = soup.select('div[data-component-type="s-search-result"][data-asin]')
    if results:
        return good_rows([r for r in results if r["data-asin"]], lambda result: _from_search(result, saved_at))
    if soup.select_one("#productTitle"):
        return [_from_product_page(soup, html, saved_at)]
    raise NotReadable("this is not a search page or a product page. Best Sellers lists do not show monthly sales, so use the links in config/rules.toml")


def _from_search(result, saved_at: str) -> dict:
    price = result.select_one('[data-cy="price-recipe"] .a-price:not(.a-text-price) .a-offscreen')
    ratings = result.select_one('a[aria-label$="ratings"], a[aria-label$="rating"]')
    image = result.select_one("img.s-image")
    return _product(
        result["data-asin"], saved_at,
        title=_text(result, "h2"),
        price=_rupees(price.get_text()) if price else None,
        sales_30d=bought_in_past_month(result.get_text(" ")),
        rating=_number(_text(result, '[data-cy="reviews-ratings-slot"]')),
        reviews=int(_number(ratings["aria-label"]) or 0) if ratings else 0,
        image=image.get("src") if image else None,
    )


def _from_product_page(soup, html: str, saved_at: str) -> dict:
    asin = re.search(r'name="ASIN" value="(\w{10})"|/dp/(\w{10})', html)
    if not asin:
        raise NotReadable("the product page has no Amazon product number")
    image = soup.select_one("#landingImage")
    price = _text(soup, "#corePriceDisplay_desktop_feature_div .priceToPay") or _text(soup, "#corePrice_feature_div .a-offscreen")
    return _product(
        asin[1] or asin[2], saved_at,
        title=_text(soup, "#productTitle"),
        price=_rupees(price),
        sales_30d=bought_in_past_month(_text(soup, "#social-proofing-faceout-title-tk_bought")),
        rating=_number(_text(soup, "#acrPopover .a-icon-alt")),
        reviews=int(_number(_text(soup, "#acrCustomerReviewText")) or 0),
        image=(image.get("data-old-hires") or image.get("src")) if image else None,
    )


def _saved_photo(page: Path, address: str | None) -> str | None:
    """The photo that the browser saved beside the page. One that is still at Amazon is left there."""
    photo = page.parent / unquote(address or "")
    inside = photo.resolve().is_relative_to(page.parent.resolve())
    return str(photo) if inside and photo.is_file() else None


def read_saved(path: Path) -> list[dict]:
    saved_at = datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
    items = parse(path.read_text(encoding="utf-8", errors="replace"), saved_at)
    return [{**item, "image": _saved_photo(path, item["image"])} for item in items]
