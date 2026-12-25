"""Reads config/rules.toml and says plainly what is wrong with it."""

import tomllib
from pathlib import Path

from dropship.daraz import SITES

RULES = Path("config/rules.toml")
NUMBERS = {
    "search": ("min_price", "max_price", "min_sales", "keep_per_category"),
    "your_price": ("low", "high"),
    "vendor": ("weight_price", "weight_reliability", "min_reliability"),
}


class BadRules(Exception):
    pass


def load(path: Path = RULES) -> dict:
    try:
        rules = tomllib.loads(path.read_text())
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise BadRules(f"{path} cannot be read: {error}") from None
    if problems := _missing_numbers(rules) or _problems_in(rules):
        raise BadRules(f"{path}\n" + "\n".join(f"- {p}" for p in problems))
    return rules


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _missing_numbers(rules: dict) -> list[str]:
    return [f"{table}.{key} must be a number" for table, keys in NUMBERS.items() for key in keys if not _is_number(rules.get(table, {}).get(key))]


def _has_addresses(category) -> bool:
    addresses = category.get("daraz") if isinstance(category, dict) else None
    return isinstance(addresses, list) and bool(addresses) and all(isinstance(a, str) and a for a in addresses)


def _problems_in(rules: dict) -> list[str]:
    problems, search, own, vendor, categories = [], rules["search"], rules["your_price"], rules["vendor"], rules.get("categories", {})
    unknown = [c for c in search.get("countries", []) if c not in SITES]
    if unknown or not search.get("countries"):
        problems.append(f"search.countries: {', '.join(unknown) or 'an empty list'} is not one of {', '.join(SITES)}")
    if not 0 < search["min_price"] < search["max_price"]:
        problems.append("search.min_price must be above 0 and below max_price")
    problems += [f"search.{key} must be at least 1" for key in ("min_sales", "keep_per_category") if search[key] < 1]
    if not 0 < own["low"] <= own["high"]:
        problems.append("your_price.low must be above 0 and not above high")
    band = own.get("band_inr")
    if not (isinstance(band, list) and len(band) == 2 and all(map(_is_number, band)) and band[0] < band[1]):
        problems.append("your_price.band_inr must hold two numbers, the lower one first")
    if abs(vendor["weight_price"] + vendor["weight_reliability"] - 1) > 0.001:
        problems.append("vendor.weight_price and weight_reliability must add up to 1")
    if not categories:
        problems.append("categories: there is none, so no scout would have work")
    return problems + [
        f'categories.{name}: daraz must be a list of addresses in brackets, such as ["kitchen-dining"]' for name, c in categories.items() if not _has_addresses(c)
    ]
