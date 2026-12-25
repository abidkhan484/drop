"""Finds products on Bangladeshi reseller platforms and shops. Only what each site shows in public is read.

The whole list of each platform is read when a run starts, at most once a day, and searched on this computer.
So many agents can ask at once without a single visit. A listing has: id, vendor, title, url, image, price, price_type,
shop_price, stock, min_qty, variant, note, fetched_at. price_type is
  Reseller      what you would pay the vendor
  Login needed  the vendor shows its reseller price only after login, so price is empty. Its shop_price
                is public and is the most a reseller should have to pay
  Retail        what shoppers pay. Shown for comparison and never used as your cost
"""

import json
import math
import re
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote

import httpx
from bs4 import BeautifulSoup

from dropship import robots, web
from dropship.files import alone, save_json
from dropship.reading import ODD_DATA, good_rows, number

CACHE = Path("data/cache")
KEPT_FOR = timedelta(hours=24)
SMALL_WORDS = {"for", "with", "and", "the", "of", "a", "an", "in", "to", "set", "new", "pcs", "piece", "best", "quality", "premium", "high"}


def words(text: str) -> list[str]:
    found = re.findall(r"[a-z0-9]+|[\u0980-\u09ff]+", text.lower())
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in found if w not in SMALL_WORDS]


def matches(term: str, title: str) -> bool:
    """True when the title holds every word of the search term. 'pushup' also finds 'push up', and the other way round."""
    found, wanted = words(title), words(term)
    have = {*found, *(first + second for first, second in zip(found, found[1:]))}
    return bool(wanted) and (all(word in have for word in wanted) or "".join(wanted) in have)


class Catalogue:
    """Every listing of the reseller platforms, searchable by phrase or by likeness to a best seller's title."""

    def __init__(self, listings: Iterable[dict]):
        self.listings = list(listings)
        self._places = defaultdict(list)
        for i, item in enumerate(self.listings):
            for word in set(words(item["title"])):
                self._places[word].append(i)
        self._whole = Counter()
        for word, places in self._places.items():
            for i in places:
                self._whole[i] += self._weight(word)

    def _weight(self, word: str) -> float:
        """Rare words say more about a product than common ones."""
        return math.log(1 + len(self.listings) / (1 + len(self._places.get(word, ()))))

    def _likeness(self, title: str) -> dict[int, float]:
        """How much each listing's wording has in common with a title, from 0 to 1."""
        telling, shared = set(words(title)), Counter()
        for word in telling:
            for i in self._places.get(word, ()):
                shared[i] += self._weight(word)
        whole = sum(map(self._weight, telling))
        return {i: weight / math.sqrt(whole * self._whole[i]) for i, weight in shared.items()}

    def search(self, terms: list[str], title: str, per_vendor: int = 4) -> tuple[list[dict], dict[str, int]]:
        """Listings that hold every word of a term. Of each vendor those most like the best seller's title, and how many more it has."""
        likeness = self._likeness(title)
        found = [i for i, item in enumerate(self.listings) if any(matches(term, item["title"]) for term in terms)]
        shown, count = [], Counter()
        for i in sorted(found, key=lambda i: -likeness.get(i, 0)):
            vendor = self.listings[i]["vendor"]
            count[vendor] += 1
            if count[vendor] <= per_vendor:
                shown.append(dict(self.listings[i]))
        return shown, {vendor: n - per_vendor for vendor, n in count.items() if n > per_vendor}

    def like(self, title: str, limit: int = 2, least: float = 0.33) -> list[dict]:
        """Listings worded much like a title, best first. Mostly the same kind of item, so a hint and not a match."""
        ranked = sorted(self._likeness(title).items(), key=lambda pair: (-pair[1], pair[0]))
        return [self.listings[i] for i, likeness in ranked[:limit] if likeness >= least]


def catalogue(log: Callable[[str, str, str], None] = lambda *_: None) -> Catalogue:
    """Reads all reseller platforms side by side. A platform that fails is logged and left out."""

    def read(platform: tuple[str, Callable[[], list[dict]]]) -> list[dict]:
        name, build = platform
        try:
            listings = _daily(_file(name), build)
        except (web.Blocked, httpx.HTTPError, *ODD_DATA) as error:
            log(name, "Failed", f"No listings from this platform: {error}")
            return []
        log(name, "Read", f"{len(listings)} listings")
        return listings

    with ThreadPoolExecutor(len(PLATFORMS)) as pool:
        return Catalogue(item for listings in pool.map(read, PLATFORMS) for item in listings)


def saved_catalogue(started: datetime) -> Catalogue:
    """The lists of a run that started then, for all its later commands. Nobody is visited: a platform that could not
    be read at the start stays out of the run."""
    return Catalogue(item for name, _ in PLATFORMS for item in _saved(_file(name), since=started - KEPT_FOR) or ())


def _listing(title: str, **fields) -> dict:
    return {
        "title": " ".join(title.split()), "shop_price": None, "stock": "Unknown", "min_qty": 1, "variant": "", "note": "", "image": None,
        "fetched_at": web.now(), **fields,
    }


def _file(platform: str) -> Path:
    return CACHE / f"{platform.split()[0].lower()}.json"


def _daily(path: Path, build: Callable[[], list[dict]]) -> list[dict]:
    """The list saved within the last 24 hours. When there is none, one process reads the site and the others wait for it."""
    if (items := _saved(path, since=datetime.now() - KEPT_FOR)) is None:
        with alone(path.with_suffix(".lock")):
            if (items := _saved(path, since=datetime.now() - KEPT_FOR)) is None:
                items = build()
                if not items:
                    raise ValueError("the site sent no products")
                save_json(path, {"built_at": datetime.now().isoformat(), "items": items})
    return items


def _saved(path: Path, since: datetime) -> list[dict] | None:
    if not path.exists() or not robots.may_use(path):
        return None
    saved = json.loads(path.read_text())
    return saved["items"] if datetime.fromisoformat(saved["built_at"]) > since else None


def _pages(read: Callable[[int], tuple]) -> Iterator:
    """The content of page 1, 2, 3 and so on. read returns it with whether more pages follow. A page that is empty or
    comes twice is the end, whatever the site says."""
    before, page, more = None, 1, True
    while more:
        content, more = read(page)
        if not content or content == before:
            return
        yield content
        before, page = content, page + 1


# ShopBase BD has no search, so its public category feeds are read.

SHOPBASE = "https://shopbasebd.com"


def shopbase() -> list[dict]:
    page = web.get(f"{SHOPBASE}/store/product-category").text
    categories = sorted(set(re.findall(r"/store/sample/products/(\d+)", page)), key=int)
    rows = [row for c in categories for row in web.get(f"{SHOPBASE}/store/sample-product/data/{c}").json()]
    return shopbase_listings(rows)


def shopbase_listings(rows: list[dict]) -> list[dict]:
    """The feed has one row per colour or design. Rows with the same name and price become one listing."""

    def listing(row: dict) -> dict:
        photo = row["img_sm"]
        return _listing(
            id=f"shopbase-{row['pid']}", vendor="ShopBase BD", title=row["name"], price=float(number(row["sprice"])), price_type="Reseller",
            shop_price=number(row["price"]), url=f"{SHOPBASE}/store/sample/product/details/{row['pid']}",
            image=f"{SHOPBASE}/public/uploads/shop/products/{photo}" if photo else None, note=f"Listed {_upload_date(photo)}.",
        )

    grouped = defaultdict(list)
    for item in good_rows(rows, listing):
        grouped[item["title"], item["price"]].append(item)
    return [{**designs[0], "variant": f"{len(designs)} designs" if len(designs) > 1 else ""} for designs in grouped.values()]


def _upload_date(image_name: str | None) -> str:
    stamp = re.match(r"\d{10}", image_name or "")
    return datetime.fromtimestamp(int(stamp[0])).strftime("%b %Y") if stamp else "on an unknown date"


# Nittoz (formerly Droploo) documents a product list with reseller prices that needs no login: https://package.nittoz.com/api.html


def nittoz() -> list[dict]:
    def read(page: int) -> tuple[list, bool]:
        data = web.get("https://dropshipper.nittoz.com/api/v1/dropshippers/products", params={"per_page": 200, "page": page}).json()["data"]
        return data["products"], data["pagination"]["has_more"]

    return nittoz_listings([row for products in _pages(read) for row in products])


def nittoz_listings(rows: list[dict]) -> list[dict]:
    def listing(row: dict) -> dict:
        note = "Reseller price from the product list that Nittoz documents. It needs no login. The product page shows the shop price."
        spread = row.get("wholesale_price_range") or {}
        if spread and spread["min"] != spread["max"]:
            note = f"Depends on the variant: ৳{spread['min']} to ৳{spread['max']}. " + note
        return _listing(
            id=f"nittoz-{row['id']}", vendor="Nittoz", title=row["name"], price=float(number(row["wholesale_price"])), price_type="Reseller",
            shop_price=number(row["regular_price"]), url=f"https://nittoz.com/products/{row['slug']}", image=row["image"],
            stock="In stock" if row["in_stock"] else "Out of stock", variant="Has variants" if row["has_variants"] else "", note=note,
        )

    return good_rows(rows, listing)


# Mohasagor / Dropshipping.com.bd: names, photos and shop prices are public. The reseller price needs a free login.

MOHASAGOR = "https://dropshipping.com.bd"


def mohasagor() -> list[dict]:
    """Its products page loads more items while a visitor scrolls, and hands every visitor a token to ask for them."""
    with httpx.Client() as visit:
        page = web.get(f"{MOHASAGOR}/products", visit=visit).text
        token = BeautifulSoup(page, "html.parser").find("meta", {"name": "csrf-token"})
        if token is None:
            raise ValueError("the products page has changed")

        def read(page: int) -> tuple[str, bool]:
            answer = web.get(
                f"{MOHASAGOR}/load-more-data", form={"page": page, "limit": 100, "category_slug": "", "subcategory_slug": "", "sub_subcategory_slug": ""},
                headers={"X-CSRF-TOKEN": token["content"], "X-Requested-With": "XMLHttpRequest"}, visit=visit,
            ).json()
            return answer["data"], answer["product_length"] == 100

        cards = "".join(_pages(read))
    return mohasagor_listings(cards)


def mohasagor_listings(cards: str) -> list[dict]:
    def listing(card) -> dict:
        link, price, photo = card.select_one("a.product_name_link"), card.select_one(".product_new_price"), card.select_one("img")
        return _listing(
            id=f"mohasagor-{link['href'].rsplit('-', 1)[-1]}", vendor="Mohasagor", title=link["title"], url=link["href"],
            image=photo and (photo.get("data-orig") or photo.get("src")), price=None, price_type="Login needed", shop_price=_only_number(price),
        )

    found = good_rows(BeautifulSoup(cards, "html.parser").select(".product_card"), listing)
    return list({item["id"]: item for item in found}.values())


def _only_number(tag) -> float | None:
    """The price in a tag. Two numbers can be an old and a new price, a range or a discount, so they give no price."""
    figures = re.findall(r"\d[\d,]*(?:\.\d+)?", tag.text) if tag else []
    return number(figures[0]) if len(figures) == 1 else None


# BBazar: names, photos and shop prices are public. The reseller price needs a login.


def bbazar() -> list[dict]:
    def read(page: int) -> tuple[list, bool]:
        answer = web.get("https://bbazar.com.bd/api/products/random", params={"items_per_page": 200, "searchNeedle": "", "img": "web", "page": page})
        products = answer.json()["products"]
        return products["data"], page < products["last_page"]

    return bbazar_listings([row for products in _pages(read) for row in products])


def bbazar_listings(rows: list[dict]) -> list[dict]:
    def listing(row: dict) -> dict:
        return _listing(
            id=f"bbazar-{row['id']}", vendor="BBazar", title=row["name"], price=None, price_type="Login needed", shop_price=number(row["sale_price"]) or None,
            url=f"https://bbazar.com.bd/product/{quote(row['name'].replace('/', ' '))}/item-{row['id']}",
            image=f"https://bbazar.com.bd/{row['image']}",
        )

    return good_rows(rows, listing)


PLATFORMS = (("ShopBase BD", shopbase), ("Nittoz", nittoz), ("Mohasagor", mohasagor), ("BBazar", bbazar))
HOW_READ = {
    "ShopBase BD": "Public category lists with reseller prices, read once a day",
    "Nittoz": "Documented product list with reseller prices, read once a day",
    "Mohasagor": "Names, photos and shop prices are public and read once a day. You type the reseller price after logging in",
    "BBazar": "Its terms exclude robots, so its public shop prices are read only if you allow it. You type the reseller price after logging in",
}
