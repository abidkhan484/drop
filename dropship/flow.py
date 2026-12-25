"""The steps of one research run. Each step reads the files of the step before it and writes its own."""

import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
from textwrap import shorten
from zipfile import BadZipFile

import httpx

from dropship import daraz, decisions, fx, platforms, robots, rules, suppliers, trends, web
from dropship.files import alone, replacing
from dropship.pictures import contact_sheet, gallery
from dropship.pricing import selling_multiple
from dropship.reading import ODD_DATA
from dropship.rows import Research, Settings, best_first
from dropship.store import Run, file_name
from dropship.vendors import Weights
from dropship.workbook import TYPED, build_workbook, typed_prices

OUTPUT = Path("output")
STRICTNESS = {"Exact": 0, "Similar": 1, "Different": 2}
PER_PICTURE = 25
TYPED_PRICES_LAST_DAYS = 30
BEST_SELLER_ID = re.compile(r"\b(?:bd|pk|lk|np|amazon)-\w+")
READ_ERRORS = (web.Blocked, daraz.Unexpected, httpx.HTTPError)


class NotReady(Exception):
    """A step was asked for before the step it builds on."""


def begin(only: list[str] | None = None) -> Run:
    """Reads the month's best sellers and today's supplier catalogues, for all categories or only the named ones."""
    agreed = rules.load()
    if unknown := set(only or ()) - set(agreed["categories"]):
        raise NotReady(f"There is no category {', '.join(sorted(unknown))}. Choose from: {', '.join(agreed['categories'])}")
    if "undecided" in robots.answers().values():
        raise NotReady(robots.QUESTION)
    if only:
        agreed["categories"] = {name: spec for name, spec in agreed["categories"].items() if name in only}
    try:
        rates, note = fx.rates_to_bdt(("INR", "PKR", "LKR", "NPR"))
    except (*READ_ERRORS, *ODD_DATA) as error:
        raise NotReady(f"No exchange rates could be read, so nothing was started. Check the internet connection and try again. {error}") from None
    run = Run.create({"rules": agreed, "rates": rates, "rates_note": note})
    with ThreadPoolExecutor(2) as pool:
        supplier_lists = pool.submit(suppliers.catalogue, run.log)
        best_sellers = pool.submit(trends.read_all, agreed, rates, run.log)
        stock, lists = supplier_lists.result(), best_sellers.result()
    for what, found in (("best seller", any(lists.values())), ("supplier", stock.listings)):
        if not found:
            reasons = "\n".join(f"- {e['step']}: {e['status']}, {e['detail']}" for e in run.log_entries())
            raise NotReady(f"No {what} was read, so there is nothing to choose from.\n{reasons}")
    for items in lists.values():
        for item in items:
            item["freshness"] = trends.freshness(item)
            item["hints"] = _with_multiples(run, item, stock.like(item["title"]))
    for category, items in lists.items():
        run.write(f"lists/{category}", items)
    return run


def catalogue(run: Run) -> suppliers.Catalogue:
    """The supplier lists that the run started with."""
    return suppliers.saved_catalogue(datetime.fromisoformat(run.settings["started_at"]))


# Scouting


def candidates(run: Run, category: str, more: bool = False) -> list[dict]:
    items = run.read(f"lists/{category}")
    if items is None:
        raise NotReady(f"No best sellers were read for {category!r}. Categories: {', '.join(run.settings['rules']['categories'])}")
    with alone(run.path / "candidates" / f"{category}.lock"):
        shown = run.read(f"candidates/{category}")
        if shown is None:
            shown, added = [], trends.strongest(items)
        else:
            known = {i["id"] for i in shown}
            unseen = sorted(
                (i for i in items if i["id"] not in known),
                key=lambda i: (i["id"].startswith(("pk-", "lk-", "np-")), not trends.cheap_enough(i), -i["sales_30d"]),
            )
            added = unseen[:20] if more else []
        for n in range(0, len(added), PER_PICTURE):
            gallery(added[n : n + PER_PICTURE], run.path / "pictures" / f"candidates-{category}-{len(shown) + n:03}.jpg")
        run.write(f"candidates/{category}", shown + added)
    return shown + added


def candidate_pictures(run: Run, category: str) -> list[Path]:
    return sorted(path.resolve() for path in (run.path / "pictures").glob(f"candidates-{category}-*.jpg"))


def supply(run: Run, questions: dict[str, list[str]]) -> list[tuple[dict, list[dict], dict[str, int]]]:
    """What the suppliers ask for best sellers, so a scout sees the margin before keeping one. A question is an id with its phrases.

    Returns for each the item, the closest listings with their multiple, and how many more each vendor has.
    """
    items = {i["id"]: i for listed in run.all("lists").values() for i in listed}
    if unknown := set(questions) - set(items):
        raise NotReady(f"Not a best seller of this run: {', '.join(sorted(unknown))}. Copy the id exactly.")
    if silent := [item_id for item_id, terms in questions.items() if not terms]:
        raise NotReady(f"Give every id at least one phrase. Missing for: {', '.join(silent)}")
    stock, answers = catalogue(run), []
    for item_id, terms in questions.items():
        found, hidden = stock.search(terms, items[item_id]["title"])
        answers.append((items[item_id], _with_multiples(run, items[item_id], found), hidden))
    return answers


def _with_multiples(run: Run, item: dict, found: list[dict]) -> list[dict]:
    """The best multiple first. Without an open price it is worked out from the vendor's own shop price, the most a reseller should pay."""
    shop_price = item["price"] * run.settings["rates"][item["currency"]]
    found = [{**f, "multiple": selling_multiple(shop_price, f["price"] or f["shop_price"])} for f in found]
    return sorted(found, key=lambda f: (f["price"] is None, -(f["multiple"] or 0)))


def decision_file(run: Run, name: str) -> Path:
    return run.file(f"decisions/{file_name(name)}").resolve()


def _decided(run: Run, name: str):
    return decisions.read(decision_file(run, name))


def accept_picks(run: Run, category: str) -> tuple[list[dict], list[dict]]:
    shown = run.read(f"candidates/{category}")
    if shown is None:
        raise NotReady(f"Look at the candidates first: uv run dropship candidates {category}")
    kept, skipped = decisions.apply_picks(shown, _decided(run, category), run.settings["rules"]["search"]["keep_per_category"])
    run.write(f"picks/{category}", {"kept": [{**i, "category": category} for i in kept], "skipped": [{**i, "category": category} for i in skipped]})
    return kept, skipped


def drop(run: Run, product_id: str, reason: str) -> None:
    if product_id not in {p["id"] for p in products(run)}:
        raise NotReady(f"{product_id} is not one of the kept products.")
    if problems := decisions.figure_in(product_id, "the reason", reason) if reason.strip() else [f"{product_id}: say why it is dropped."]:
        raise decisions.Rejected(problems)
    with alone(run.path / "dropped.lock"):
        run.write("dropped", {**dropped(run), product_id: reason})


def dropped(run: Run) -> dict[str, str]:
    """The products that were removed after a scout had kept them, with the reasons."""
    return run.read("dropped", {})


def _merged(run: Run) -> tuple[list[dict], list[dict]]:
    """(products, skipped). When the scouts of two categories keep the same thing, the one that sells most stays."""
    picks, gone = run.all("picks"), dropped(run)
    kept, first_named = [], {}
    skipped = [item for pick in picks.values() for item in pick["skipped"]]
    for item in sorted((i for pick in picks.values() for i in pick["kept"]), key=lambda i: -i["sales_30d"]):
        if item["id"] in gone:
            skipped.append({**item, "reason": gone[item["id"]]})
            continue
        first = first_named.setdefault(frozenset(suppliers.words(item["name"])) or item["id"], item)
        if first["category"] == item["category"]:
            kept.append(item)  # a scout may keep two sizes of one thing
        else:
            skipped.append({**item, "reason": f"Same product as {first['id']}, which sells more"})
    order = {category: n for n, category in enumerate(run.settings["rules"]["categories"])}
    return sorted(kept, key=lambda p: (order.get(p["category"], 99), -p["sales_30d"])), skipped


def products(run: Run) -> list[dict]:
    return _merged(run)[0]


def product(run: Run, product_id: str) -> dict:
    found = next((p for p in products(run) if p["id"] == product_id), None)
    if found is None:
        raise NotReady(f"{product_id} is not one of the kept products. Copy the id exactly.")
    return found


# Vendor search


def _rivals(item: dict, terms: list[str], limit: int = 3) -> list[dict]:
    """What shoppers in Bangladesh pay for an item that was found abroad."""
    if item["id"].startswith("bd-"):
        return []  # its own Daraz price is the market price already, which saves Daraz a visit
    found = [r for r in daraz.search(terms[0]) if r["id"] != item["id"] and r["price"] and any(suppliers.matches(t, r["title"]) for t in terms)]
    return [
        {"vendor": "Daraz Bangladesh", "price_type": "Retail", "shop_price": None, "stock": "In stock", "min_qty": 1, "variant": "",
         "note": "Shop price, for comparison only.", **{key: r[key] for key in ("id", "title", "url", "image", "price", "fetched_at")}}
        for r in found[:limit]
    ]


def gather(run: Run, item: dict, stock: suppliers.Catalogue, terms: list[str] | None = None) -> list[dict]:
    """Searches every platform and shop for one product and draws the comparison picture. Finds are added to earlier ones."""
    wanted = terms or item["search_terms"]
    new = stock.search(wanted, item["title"])[0]
    try:
        new += _rivals(item, wanted)
    except READ_ERRORS as error:
        run.log("Daraz Bangladesh", "Skipped", f"No shop price from Bangladesh for {item['name']}. {error}")
    name = f"listings/{file_name(item['id'])}"
    with alone(run.path / f"{name}.lock"):
        known = run.read(name, [])
        ids = {i["id"] for i in known}
        found = known + [i for i in new if i["id"] not in ids]
        run.write(name, found)
        contact_sheet(item, found, picture(run, item["id"]))
    return found


def picture(run: Run, product_id: str) -> Path:
    return (run.path / "pictures" / f"{file_name(product_id)}.jpg").resolve()


def search_all(run: Run) -> list[tuple[dict, list[dict]]]:
    waiting = products(run)
    if not waiting:
        raise NotReady("No scout has kept a product yet.")
    stock = catalogue(run)
    with ThreadPoolExecutor(6) as pool:
        return list(zip(waiting, pool.map(lambda item: gather(run, item, stock), waiting), strict=True))


def listings(run: Run, product_id: str) -> list[dict]:
    found = run.read(f"listings/{file_name(product(run, product_id)['id'])}")
    if found is None:
        raise NotReady(f"{product_id} was not searched yet. Run: uv run dropship search")
    return found


def accept_matches(run: Run, product_id: str) -> list[dict]:
    matched = decisions.apply_matches(product(run, product_id)["id"], listings(run, product_id), _decided(run, product_id))
    offers = decisions.closest(matched, checked=False)
    run.write(f"offers/{file_name(product_id)}", offers)
    return offers


# Second check: another agent judges the same pairs without seeing the first verdict, and the stricter one wins.


def pairs(run: Run, product_id: str) -> list[dict]:
    """The vendor listings of one product that need a second look. Shop prices never count as cost, so they do not."""
    return [o for o in run.read(f"offers/{file_name(product_id)}", []) if o["price_type"] != "Retail"]


def sellers(run: Run, product_id: str) -> list[dict]:
    """Other best sellers that a scout took for the same item. They need a second look too, because they set the highest price."""
    return product(run, product_id)["twins"]


def sellers_picture(run: Run, product_id: str) -> Path:
    path = run.path / "pictures" / f"{file_name(product_id)}-sellers.jpg"
    return contact_sheet(product(run, product_id), sellers(run, product_id), path).resolve()


def _to_check(run: Run, product_id: str) -> list[str]:
    return [o["listing_id"] for o in pairs(run, product_id)] + [s["id"] for s in sellers(run, product_id)]


def _checked(run: Run, product_id: str) -> dict[str, dict]:
    return {v["id"]: v for v in run.read(f"checks/{file_name(product_id)}", [])}


def accept_checks(run: Run, product_id: str) -> list[dict]:
    verdicts = _decided(run, f"check-{product(run, product_id)['id']}")
    decisions.apply_matches(product_id, [{"id": i} for i in _to_check(run, product_id)], verdicts)
    run.write(f"checks/{file_name(product_id)}", verdicts)
    return verdicts


def offers(run: Run) -> list[dict]:
    """Every vendor offer that counts after both checks."""
    result = []
    for item in products(run):
        verdicts, checked = _checked(run, item["id"]), []
        for offer in run.read(f"offers/{file_name(item['id'])}", []):
            second = verdicts.get(offer["listing_id"])
            if second is None:
                checked.append({**offer, "second_check": "" if offer["price_type"] == "Retail" else "Not checked"})
                continue
            match = max(offer["match"], second["match"], key=STRICTNESS.get)
            if match == "Different":
                continue
            agreed = second["match"] == offer["match"]
            note = " ".join(n for n in (second.get("note") if match == "Similar" else "", offer["note"]) if n)
            checked.append({**offer, "match": match, "note": offer["note"] if agreed else note,
                            "second_check": f"Both say {match}" if agreed else f"Agents differed, stricter one used ({match})"})
        result += decisions.closest(checked)
    return result


# The workbook


def _keep_confirmed_sellers(run: Run, kept: list[dict], skipped: list[dict]) -> None:
    """Another seller counts as selling the same item only when both agents say so."""
    doubts = {}
    for item in kept:
        verdicts = _checked(run, item["id"])
        for seller in item["twins"]:
            verdict = verdicts.get(seller["id"])
            if verdict is None:
                doubts[seller["id"]] = f"A scout took it for the same item as {item['id']}. Nobody has checked that yet"
            elif verdict["match"] != "Exact":
                doubts[seller["id"]] = f"Looks like {item['id']}, but the second check found a difference" + (f": {verdict['note']}" if verdict.get("note") else "")
        item["twins"] = [s for s in item["twins"] if s["id"] not in doubts]
    for item in skipped:
        item["reason"] = doubts.get(item["id"], item["reason"])


def _take_over_typed_prices(found: list[dict]) -> list[dict]:
    """The owner types prices behind a login into a workbook, and every run writes a new one. Returns what to log about it.

    The newest workbook into which a price was typed wins. One that only took the price over has no say while the workbook
    it came from is there, so the owner can go on working in an older file."""
    books, log = {}, []
    recent = (path for path in OUTPUT.glob("[!~.]*.xlsx") if web.age_in_days(path) <= TYPED_PRICES_LAST_DAYS)  # Excel keeps "~$name.xlsx" beside an open file
    for path in sorted(recent, key=lambda path: path.stem):
        try:
            books[path.name] = typed_prices(path)
        except (KeyError, ValueError, OSError, BadZipFile):
            log.append({"step": "Prices you typed", "status": "Skipped", "detail": f"{path.name} is not a workbook of this kind"})
    typed = {address: entry for name, entries in books.items() for address, entry in entries.items() if entry.book == name or entry.book not in books}
    oldest, taken = (date.today() - timedelta(days=TYPED_PRICES_LAST_DAYS)).isoformat(), 0
    for offer in found:
        entry = typed.get(offer["url"])
        if offer["price_type"] == "Login needed" and entry and entry.price and entry.day >= oldest:
            offer |= {"price": entry.price, "typed_before": entry.price, "typed_in": entry.book, "fetched_at": f"{TYPED} {entry.day}"}
            taken += 1
    return log + ([{"step": "Prices you typed", "status": "Taken over", "detail": f"{taken} from earlier workbooks"}] if taken else [])


def _with_names(skipped: list[dict], kept: list[dict]) -> list[dict]:
    """Agents point at other items by id. The reader of the workbook needs to see what the item is."""
    names = {i["id"]: f"'{shorten(i['title'], 45, placeholder='...')}'" for i in skipped} | {i["id"]: i["name"] for i in kept}
    return [{**item, "reason": BEST_SELLER_ID.sub(lambda found: names.get(found[0], found[0]), item["reason"])} for item in skipped]


def research(run: Run) -> Research:
    """Everything the run found, the best product first."""
    if absent := platforms.absent():
        raise NotReady(f"The platform register has no entry for {', '.join(absent)}, so no vendor can be judged. Start the platform-scout, then go on.")
    agreed, rates = run.settings["rules"], run.settings["rates"]
    kept, skipped = _merged(run)
    _keep_confirmed_sellers(run, kept, skipped)
    found = offers(run)
    typed = _take_over_typed_prices(found)
    low, high = (round(edge * rates["INR"], -1) for edge in agreed["your_price"]["band_inr"])
    for item in kept:
        same = [o for o in found if o["product_id"] == item["id"] and o["match"] == "Exact" and o["price_type"] != "Reseller"]
        shops = [(price, o["url"]) for o in same if (price := o["price"] if o["price_type"] == "Retail" else o["shop_price"])]
        if item["id"].startswith("bd-"):
            shops += [(seller["price"], seller["url"]) for seller in (item, *item.get("twins", []))]
        item["market_price"], item["market_url"] = min(shops, default=(None, None))
    counts = [
        {"step": f"Trend scout: {category}", "status": "Done",
         "detail": f"Looked at {len(p['kept']) + len(p['skipped'])} of {len(run.read(f'lists/{category}'))} best sellers, the most promising first, and kept {len(p['kept'])}"}
        for category, p in run.all("picks").items()
    ]
    return best_first(
        Research(
            run_id=run.id,
            settings=Settings(
                fx_to_bdt=rates, fx_note=run.settings["rates_note"], own_low=agreed["your_price"]["low"], own_high=agreed["your_price"]["high"],
                band_low=low, band_high=high,
                weights=Weights(agreed["vendor"]["weight_price"], agreed["vendor"]["weight_reliability"], agreed["vendor"]["min_reliability"]),
            ),
            products=kept, offers=found, platforms=platforms.load(), skipped=_with_names(skipped, kept), log=run.log_entries() + typed + counts,
        )
    )


def write_sheet(run: Run) -> Path:
    stamp = datetime.now().strftime("%Y-%m-%d-%H%M")
    with alone(web.LOCKS / "output.lock"):
        path, n = OUTPUT / f"products-{stamp}.xlsx", 2
        while path.exists():
            path, n = OUTPUT / f"products-{stamp}-{n}.xlsx", n + 1
        with replacing(path) as temporary:
            build_workbook(research(run), temporary)
    return path.resolve()


def progress(run: Run) -> list[tuple[str, int, int, list[str]]]:
    """(step, done, wanted, what is missing) for every step that agents work on."""
    categories = list(run.settings["rules"]["categories"])
    kept = products(run)
    unpicked = [c for c in categories if not run.file(f"picks/{c}").exists()]
    unsearched = [p["id"] for p in kept if not run.file(f"listings/{file_name(p['id'])}").exists()]
    unmatched = [p["id"] for p in kept if not run.file(f"offers/{file_name(p['id'])}").exists()]
    to_check = {p["id"]: ids for p in kept if (ids := _to_check(run, p["id"]))}
    unchecked = [product_id for product_id, ids in to_check.items() if not set(ids) <= set(_checked(run, product_id))]
    return [
        ("Categories scouted", len(categories) - len(unpicked), len(categories), unpicked),
        ("Products searched on the platforms", len(kept) - len(unsearched), len(kept), unsearched),
        ("Products matched to vendors", len(kept) - len(unmatched), len(kept), unmatched),
        ("Matches checked a second time", len(to_check) - len(unchecked), len(to_check), unchecked),
    ]
