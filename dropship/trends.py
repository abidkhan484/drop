"""Collects the month's best sellers for every category and picks the strongest for the scouts to judge.

A list that was read is kept for a day. Monthly counts hardly move within a day, and Daraz refuses
visitors who ask too often, so a second run on the same day only reads what is still missing.
"""

import json
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

import httpx

from dropship import amazon, daraz, robots, web
from dropship.files import alone, save_json
from dropship.reading import ODD_DATA

AMAZON_PAGES = Path("amazon-pages")
MAX_PAGE_AGE_DAYS = 30
CACHE = Path("data/cache")


def cheap_enough(item: dict) -> bool:
    """A supplier with a similar title asks less than the shop price. The limits are those of rule 4 in trend-scout.md."""
    return any((hint["multiple"] or 0) >= (1.0 if hint["price"] else 0.8) for hint in item["hints"])


# How many items of each kind a scout sees at first: (name, most, test)
SHARES = (
    ("bd, supplier looks cheap enough", 25, lambda i: i["id"].startswith("bd-") and cheap_enough(i)),
    ("bd new arrivals", 5, lambda i: i["id"].startswith("bd-") and i["new_arrival"]),
    ("bd other best sellers", 10, lambda i: i["id"].startswith("bd-")),
    ("pk", 4, lambda i: i["id"].startswith("pk-") and cheap_enough(i)),
    ("lk", 4, lambda i: i["id"].startswith("lk-") and cheap_enough(i)),
    ("np", 4, lambda i: i["id"].startswith("np-") and cheap_enough(i)),
    ("amazon", 12, lambda i: i["id"].startswith("amazon-")),
)

Log = Callable[[str, str, str], None]


def _jobs(rules: dict, site: str, rates: dict) -> Iterator[tuple[str, str, dict]]:
    search, rate = rules["search"], rates[daraz.SITES[site][1]]
    price = f"{search['min_price'] / rate:.0f}-{search['max_price'] / rate:.0f}"
    for category, spec in rules["categories"].items():
        for address in spec["daraz"]:
            yield category, address, {"price": price}
    if site == "bd" and search.get("new_arrivals"):
        for category, spec in rules["categories"].items():
            yield category, spec["daraz"][0], {"price": price, "new": True}


def _read_country(rules: dict, site: str, rates: dict, log: Log) -> list[tuple[str, dict]]:
    """Two starts at once take turns here, so the second one finds the lists of the first."""
    with alone(_path(site).with_suffix(".lock")):
        return _read_lists(rules, site, rates, log)


def _read_lists(rules: dict, site: str, rates: dict, log: Log) -> list[tuple[str, dict]]:
    name, found, missing, refusal = daraz.SITES[site][2], [], [], ""
    kept, search = _load_kept(site), rules["search"]
    for category, address, options in _jobs(rules, site, rates):
        new = bool(options.get("new"))
        what = f"{address}{' new' if new else ''}"
        key = f"{what}, ৳{search['min_price']} to ৳{search['max_price']}"
        if key not in kept:
            try:
                items = daraz.best_sellers(address, site=site, **options)
                if not items and not new:
                    raise daraz.Unexpected("Daraz sent an empty list")
                kept[key] = {"read_at": datetime.now().isoformat(), "items": items}
                _keep(site, kept)
            except web.Blocked as error:
                refusal = refusal or str(error)
            except (daraz.Unexpected, httpx.HTTPError, *ODD_DATA) as error:
                log(name, "Skipped", f"{what}: {error}")
                continue
        if key in kept:
            found += [(category, {**item, "new_arrival": new}) for item in kept[key]["items"]]
        else:
            missing.append(what)
    if missing:
        log(name, "Stopped", f"{refusal}. Not read: {', '.join(missing)}")
    log(name, "Read" if found else "Failed", f"{len(found)} best sellers")
    return found


def _path(site: str) -> Path:
    return CACHE / f"daraz-{site}.json"


def _keep(site: str, lists: dict[str, dict]) -> None:
    """Saved after every list, so a run that is cut short costs Daraz no second visit."""
    save_json(_path(site), lists)


def _load_kept(site: str) -> dict[str, dict]:
    path = _path(site)
    kept = json.loads(path.read_text()) if path.exists() and robots.may_use(path) else {}
    oldest = datetime.now() - timedelta(hours=24)
    return {key: entry for key, entry in kept.items() if datetime.fromisoformat(entry["read_at"]) > oldest}


def _read_amazon(rules: dict, log: Log) -> list[tuple[str, dict]]:
    found, pages = [], sorted(AMAZON_PAGES.glob("*.htm*"))
    if not pages:
        log("Amazon.in", "Not read", f"There are no saved pages in {AMAZON_PAGES}. README.md says how to add them")
    for page in pages:
        category = max((c for c in rules["categories"] if page.stem.lower().startswith(c.lower())), key=len, default=None)
        if category is None:
            log("Amazon.in", "Skipped", f"{page.name}: its name starts with no category of this run ({', '.join(rules['categories'])})")
        elif web.age_in_days(page) > MAX_PAGE_AGE_DAYS:
            log("Amazon.in", "Skipped", f"{page.name}: saved more than {MAX_PAGE_AGE_DAYS} days ago, so save it again")
        else:
            try:
                items = amazon.read_saved(page)
            except (amazon.NotReadable, OSError, *ODD_DATA) as error:
                log("Amazon.in", "Skipped", f"{page.name}: {error}")
                continue
            if not any(item["price"] for item in items):
                log("Amazon.in", "Skipped", f"{page.name}: it shows no price in ₹, so nothing on it can be compared")
                continue
            log("Amazon.in", "Read", f"{page.name}: {len(items)} products")
            found += [(category, {**item, "new_arrival": False}) for item in items]
    return found


def read_all(rules: dict, rates: dict, log: Log) -> dict[str, list[dict]]:
    """Every best seller by category, without repeats. Countries are read side by side."""
    with ThreadPoolExecutor(len(daraz.SITES)) as pool:
        countries = list(pool.map(lambda site: _read_country(rules, site, rates, log), rules["search"]["countries"]))
    lists: dict[str, dict[str, dict]] = {category: {} for category in rules["categories"]}
    seen: set[str] = set()
    search = rules["search"]
    for category, item in [pair for country in countries for pair in country] + _read_amazon(rules, log):
        known = lists[category].get(item["id"])
        if known:
            known["new_arrival"] |= item["new_arrival"]
        elif item["id"] not in seen and (item["sales_30d"] or 0) >= search["min_sales"] and (
            search["min_price"] <= (item["price"] or 0) * rates[item["currency"]] <= search["max_price"]  # Daraz lets some cheaper ones through
        ):
            seen.add(item["id"])
            lists[category][item["id"]] = item
    return {category: list(items.values()) for category, items in lists.items()}


def freshness(item: dict) -> str:
    """Few reviews for this month's sales means most of the sales are recent."""
    if item["new_arrival"]:
        return "New arrival"
    if not item["id"].startswith("amazon-") and item["sales_30d"] >= 20 and item["reviews"] < 0.2 * item["sales_30d"]:
        return "Rising"
    return ""


def strongest(items: list[dict]) -> list[dict]:
    """The items a scout judges: best sellers first, with room for new arrivals and the other countries."""
    ranked = sorted(items, key=lambda i: -i["sales_30d"])
    chosen: dict[str, dict] = {}
    for _, most, belongs in SHARES:
        for item in [i for i in ranked if i["id"] not in chosen and belongs(i)][:most]:
            chosen[item["id"]] = item
    return list(chosen.values())
