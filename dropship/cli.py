"""Commands of the /find-products workflow. Scripts fetch and keep every figure, agents only hand in decisions."""

import argparse
import os
import sys
from pathlib import Path

import httpx

from dropship import daraz, decisions, flow, platforms, robots, rules, suppliers, web
from dropship.rows import average_of, offer_rows, product_rows
from dropship.store import NoRun, Run


def taka(amount: float | None) -> str:
    return "?" if amount is None else f"৳{amount:,.0f}"


def price_of(item: dict, rates: dict) -> str:
    in_taka = taka(item["price"] * rates[item["currency"]])
    return in_taka if item["currency"] == "BDT" else f"{item['currency']} {item['price']:,.0f} ({in_taka})"


def ask_for_decisions(path: Path, then: str) -> None:
    print(f"\nWrite one decision for every id above, as a JSON list, to {path}\nThen run: uv run dropship {then}")


def start(args) -> None:
    run = flow.begin(args.categories)
    print(f"Run {run.id}")
    for entry in run.log_entries():
        print(f"  {entry['step']}: {entry['status']}, {entry['detail']}")
    for category in run.settings["rules"]["categories"]:
        items = run.read(f"lists/{category}", [])
        print(f"  {category}: {len(items)} best sellers, {sum(bool(i['hints']) for i in items)} with a possible supplier")


def status(args) -> None:
    run = Run.latest()
    print(f"Run {run.id}")
    for step, done, wanted, missing in flow.progress(run):
        print(f"  {step}: {done} of {wanted}" + (f". Missing: {', '.join(missing)}" if missing else ""))
    age, absent = platforms.age_in_days(), platforms.absent()
    state = "missing" if age is None else f"no entry for {', '.join(absent)}" if absent else f"checked {age} days ago"
    fresh = age is not None and not absent and age <= platforms.MAX_AGE_DAYS
    print(f"  Platform register: {state}, {'fresh' if fresh else 'needs the platform-scout'}")


def candidates(args) -> None:
    run = Run.latest()
    shown, rates = flow.candidates(run, args.category, args.more), run.settings["rates"]
    total, most = len(run.read(f"lists/{args.category}")), run.settings["rules"]["search"]["keep_per_category"]
    print(f"{args.category}: {len(shown)} of the {total} best sellers read. Keep at most {most}.")
    print("id | sold last month | shop price | rating (reviews) | new? | brand | title")
    print("   > supplier listing with similar words. A hint, not a match: vendor | price | multiple | stock | listing\n")
    for i in shown:
        print(f"{i['id']} | {i['sales_30d']:,} | {price_of(i, rates)} | {i['rating'] or '-'} ({i['reviews']}) | {i['freshness'] or '-'} | {i['brand'] or '-'} | {i['title'][:130]}")
        for hint in i["hints"]:
            print(f"   > {_supplier_line(hint)}")
    print("\nPictures of all of them: " + ", ".join(map(str, flow.candidate_pictures(run, args.category))))
    ask_for_decisions(flow.decision_file(run, args.category), f"pick {args.category}")


def _supplier_line(listing: dict) -> str:
    price = taka(listing["price"]) if listing["price"] else f"after login, own shop {taka(listing['shop_price'])}"
    multiple = "?" if listing["multiple"] is None else f"{listing['multiple']:.2f}x" + ("" if listing["price"] else " or better")
    return f"{listing['vendor']} | {price} | {multiple} | {listing['stock']} | {listing['title'][:150]}"


def stock(args) -> None:
    run, questions = Run.latest(), {}
    for word in args.questions:
        if flow.BEST_SELLER_ID.fullmatch(word):
            phrases = questions.setdefault(word, [])
        elif questions:
            phrases.append(word)
        else:
            raise flow.NotReady(f"Start with the id of a best seller, then its phrases. {word!r} is not an id.")
    print("vendor | price | multiple | stock | listing")
    for item, found, hidden in flow.supply(run, questions):
        print(f"\n{item['id']} sells at {price_of(item, run.settings['rates'])}: {item['title'][:130]}")
        for listing in found:
            print(f"   {_supplier_line(listing)}")
        if not found:
            print("   No supplier title holds every word of a phrase.")
        if hidden:
            print(f"   Not shown, less alike: {', '.join(f'{n} more at {vendor}' for vendor, n in hidden.items())}. A narrower phrase brings them up.")


def pick(args) -> None:
    run = Run.latest()
    kept, skipped = flow.accept_picks(run, args.category)
    gone = flow.dropped(run)
    print(f"Accepted. {len(kept)} kept, {len(skipped)} skipped.")
    for item in kept:
        print(f"  {item['id']} | {item['name']} | {item['variant']}" + (f" | stays dropped: {gone[item['id']]}" if item["id"] in gone else ""))


def drop(args) -> None:
    flow.drop(Run.latest(), args.product, args.reason)
    print(f"{args.product} moved to the Skipped tab.")


def search(args) -> None:
    run = Run.latest()
    for item, found in flow.search_all(run):
        priced = sum(1 for f in found if f["price_type"] == "Reseller")
        login = sum(1 for f in found if f["price_type"] == "Login needed")
        print(f"{item['id']} | {item['category']} | {item['name']} | {priced} open reseller prices, {login} behind a login, {len(found) - priced - login} shop prices")


def _describe(run: Run, product_id: str, found: list[dict], blind: bool) -> None:
    item = flow.product(run, product_id)
    print(f"\n=== {item['id']} | {item['name']} | {item['variant']} | {price_of(item, run.settings['rates'])}")
    print(f"Best seller's full title: {item['title']}")
    if not blind:
        print(f"Search terms used: {', '.join(item['search_terms'])}")
    if blind and not found:
        return
    print(f"Picture, best seller first in green: {flow.picture(run, product_id)}")
    print("id | vendor | price | type | stock | listing")
    for f in found:
        shown_price = taka(f["price"]) if f["price"] else f"after login (own shop {taka(f['shop_price'])})"
        print(f"{f.get('listing_id', f['id'])} | {f['vendor']} | {shown_price} | {f['price_type']} | {f['stock']} | {f['title']}{' | ' + f['variant'] if f['variant'] else ''}")


def listings(args) -> None:
    run = Run.latest()
    for product_id in args.products:
        _describe(run, product_id, flow.listings(run, product_id), blind=False)
        ask_for_decisions(flow.decision_file(run, product_id), f"match {product_id}")


def find(args) -> None:
    run = Run.latest()
    before = {i["id"] for i in flow.listings(run, args.product)}
    found = flow.gather(run, flow.product(run, args.product), flow.catalogue(run), args.terms)
    print(f"{len(found) - len(before)} new listings.")
    _describe(run, args.product, found, blind=False)
    ask_for_decisions(flow.decision_file(run, args.product), f"match {args.product}")


def match(args) -> None:
    run = Run.latest()
    for product_id in args.products:
        accepted = flow.accept_matches(run, product_id)
        print(f"Accepted {product_id}: " + (", ".join(f"{o['vendor']} {o['match']} {taka(o['price']) if o['price'] else 'after login'}" for o in accepted) or "no match"))


def pairs(args) -> None:
    run = Run.latest()
    for product_id in args.products:
        found, sellers = flow.pairs(run, product_id), flow.sellers(run, product_id)
        if not found and not sellers:
            print(f"\n=== {product_id}: nothing to check")
            continue
        _describe(run, product_id, found, blind=True)
        if sellers:
            print(f"Other sellers, perhaps of the same item. Their picture, best seller first in green: {flow.sellers_picture(run, product_id)}")
            print("id | shop price | listing")
            for s in sellers:
                print(f"{s['id']} | {price_of(s, run.settings['rates'])} | {s['title']}")
        ask_for_decisions(flow.decision_file(run, f"check-{product_id}"), f"check {product_id}")


def check(args) -> None:
    run = Run.latest()
    for product_id in args.products:
        print(f"Accepted {product_id}: {len(flow.accept_checks(run, product_id))} listings judged")


def rank(args) -> None:
    research = flow.research(Run.latest())
    rows = product_rows(research, offer_rows(research))
    average = average_of(rows)
    print(f"Average selling multiple: {f'{average:.2f}x' if average else 'no product has a vendor price yet'}")
    print("order | status | id | product | sold | shop price | vendor | cost, the vendor's own shop price | multiple | match | second check | "
          "highest price others get for the same item | lowest price the same item sells at in Bangladesh, if lower | "
          "vendor to log in to first, with the multiple if you pay its shop price")
    for r in rows:
        multiple, after_login = (f"{r[key]:.2f}x" if r[key] else "-" for key in ("multiple", "login_multiple"))
        dearest, cheapest = (taka(r[price]) + (f", {r[times]:.2f}x" if r[times] else "") for price, times in (("top_bdt", "top_multiple"), ("market_price", "market_multiple")))
        dearest = dearest if r["sellers"] > 1 and r["top_bdt"] > r["price_bdt"] else "-"
        cheapest = cheapest if r["market_price"] and r["market_price"] < r["price_bdt"] else "-"
        login = f"{r['login_vendor']}, {after_login} at its shop price of {taka(r['login_cost'])}" if r["login_vendor"] else "-"
        login += f". {r['login_note']}" if r["login_note"] else ""
        cost = f"{taka(r['cost'])}, own shop {taka(r['vendor_shop_price'])}" if r["cost"] else "-"
        match = f"Similar: {r['match_note']}" if r["match"] == "Similar" else r["match"] or "-"
        print(f"{r['launch_order'] or '-'} | {r['status']} | {r['id']} | {r['name']} | {r['sales_30d']:,} | {taka(r['price_bdt'])} | {r['vendor'] or '-'} | "
              f"{cost} | {multiple} | {match} | {r['second_check'] or '-'} | {dearest} | {cheapest} | {login}")


def sheet(args) -> None:
    print(f"Workbook: {flow.write_sheet(Run.latest())}")


def show_platforms(args) -> None:
    if args.file:
        entries = decisions.read(Path(args.file))
        if problems := platforms.problems_in(entries):
            raise decisions.Rejected(problems)
        changed = platforms.changes(platforms.load(), entries)
        platforms.save(entries)
        print(f"Saved {len(entries)} platforms to {platforms.REGISTER.resolve()}\nChanged: " + ("; ".join(changed) or "nothing"))
    print(f"The scripts read the prices of {', '.join(name for name, _ in suppliers.PLATFORMS)}, so each of them needs an entry.")
    if closed := [name for site, (name, _) in robots.SITES.items() if robots.answers()[site] != "yes"]:
        print(f"The owner has not allowed robots on {' and '.join(closed)}. Open none of their pages.")
    print("Points for each part of the reliability score:")
    for part, table in platforms.RUBRIC.items():
        print(f"  {part}: " + "; ".join(f"{points} = {meaning}" for points, meaning in table.items()))
    for p in platforms.load():
        print(f"{p['popularity_rank']} | {p['name']} | reliability {p['reliability']} | {p['price_access']} | checked {p['checked_at']}")


def categories(args) -> None:
    for address, name in daraz.subcategories(args.address):
        print(f"{address} | {name}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="dropship", description=__doc__)
    commands = parser.add_subparsers(required=True, metavar="command")

    def add(name, action, help, *arguments):
        command = commands.add_parser(name, help=help)
        command.set_defaults(action=action)
        for flags, options in arguments:
            command.add_argument(*flags, **options)

    product, some_products = (("product",), {}), (("products",), {"nargs": "+", "metavar": "product"})
    category = (("category",), {})
    add("start", start, "new run: read the best sellers and the supplier catalogues, up to 5 minutes",
        (("categories",), {"nargs": "*", "metavar": "category", "help": "read only these, all of them when left out"}))
    add("status", status, "what is done and what is missing")
    add("candidates", candidates, "best sellers for a trend scout to judge", category, (("--more",), {"action": "store_true", "help": "add 20 more, Bangladesh first"}))
    add("stock", stock, "what suppliers ask for best sellers, with the multiple: an id, its phrases, the next id, its phrases",
        (("questions",), {"nargs": "+", "metavar": "id or phrase"}))
    add("pick", pick, "hand in a trend scout's decisions", category)
    add("drop", drop, "remove a kept product", product, (("reason",), {}))
    add("search", search, "search every platform for every kept product, about 2 minutes")
    add("listings", listings, "vendor listings for a vendor finder to judge", some_products)
    add("find", find, "search one product again with other words", product, (("terms",), {"nargs": "+", "metavar": "term"}))
    add("match", match, "hand in a vendor finder's decisions", some_products)
    add("pairs", pairs, "matches and other sellers for the second check, without the first verdict", some_products)
    add("check", check, "hand in the second check", some_products)
    add("rank", rank, "best vendor, selling multiple and launch order")
    add("sheet", sheet, "write the Excel workbook")
    add("platforms", show_platforms, "show the platform register, or replace it with a file", (("file",), {"nargs": "?"}))
    add("categories", categories, "Daraz category addresses inside a category", (("address",), {}))
    args = parser.parse_args(sys.argv[1:] or ["--help"])
    os.chdir(Path(__file__).resolve().parent.parent)
    try:
        args.action(args)
    except decisions.Rejected as error:
        sys.exit(f"Not accepted. Fix these and run it again:\n{error}")
    except (NoRun, flow.NotReady, rules.BadRules, robots.BadAnswers, daraz.Unexpected, web.NotAllowed) as error:
        sys.exit(str(error))
    except web.Blocked as error:
        sys.exit(f"BLOCKED: {error}. Leave this site alone for today.")
    except httpx.HTTPError as error:
        sys.exit(f"The site did not answer. Check the internet connection and try again. {error}")


if __name__ == "__main__":
    main()
