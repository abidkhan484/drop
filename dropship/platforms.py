"""The register of Bangladeshi reseller platforms, in data/platforms.json.

The platform-scout agent scores each platform against RUBRIC with evidence. This module checks the
entry and adds the points up, so a reliability score can always be traced to its reasons. The register
repeats what reviewers wrote about companies, so it stays on this computer and out of the repository.
"""

import json
from datetime import date
from pathlib import Path

from dropship import suppliers
from dropship.files import save_json

REGISTER = Path("data/platforms.json")
MAX_AGE_DAYS = 30
RUBRIC = {
    "size": {25: "100K+ app installs, or a rank in a national app store list", 15: "10K+ installs or 50K+ active followers", 8: "smaller", 0: "no evidence"},
    "rating": {20: "app rating 4.2+ from 100+ ratings", 15: "3.8 to 4.2 from 100+", 8: "fewer than 100 ratings, or 3.3 to 3.8", 5: "no ratings found", 0: "below 3.3"},
    "terms": {20: "delivery charge, return charge and payout time are all published", 14: "two of them", 7: "one of them", 0: "none"},
    "catalogue": {20: "new products in the last 30 days, and stock is shown", 12: "only new products", 8: "only stock", 0: "neither, or not visible"},
    "complaints": {15: "searched the last 12 months and found none", 8: "one or two people, or contact details are missing", 0: "three or more people report unpaid money or fraud"},
}
TEXT_FIELDS = ("name", "url", "popularity", "dropship", "price_access", "delivery", "fee", "risks", "lookup", "checked_at")


def _is_text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _has_come(day) -> bool:
    """True for a date like 2026-12-25 that is not in the future."""
    try:
        return date.fromisoformat(str(day)) <= date.today()
    except ValueError:
        return False


def problems_in(platforms) -> list[str]:
    if not isinstance(platforms, list) or not platforms or not all(isinstance(p, dict) for p in platforms):
        return ["The file must hold a JSON list with one object for each platform."]
    problems = []
    for p in platforms:
        name = p.get("name") or "(no name)"
        problems += [f"{name}: {field} is missing. Write 'Not found' if you looked and it is not public." for field in TEXT_FIELDS if not _is_text(p.get(field))]
        if not _has_come(p.get("checked_at")):
            problems.append(f"{name}: checked_at must be a date like 2026-12-25, and not in the future.")
        if not isinstance(p.get("sources"), list) or not p["sources"]:
            problems.append(f"{name}: list the source links for the evidence.")
        score = p.get("score") if isinstance(p.get("score"), dict) else {}
        if extra := set(score) - set(RUBRIC):
            problems.append(f"{name}: remove {', '.join(sorted(extra))} from score. Its parts are {', '.join(RUBRIC)}.")
        for part, table in RUBRIC.items():
            entry = score.get(part) if isinstance(score.get(part), dict) else {}
            if entry.get("points") not in list(table):
                problems.append(f"{name}: score.{part}.points must be one of {', '.join(map(str, table))}.")
            if not _is_text(entry.get("evidence")):
                problems.append(f"{name}: score.{part}.evidence is missing.")
    names, ranks = [str(p.get("name")) for p in platforms], [p.get("popularity_rank") for p in platforms]
    problems += [f"{n} is listed twice." for n in sorted({n for n in names if names.count(n) > 1})]
    problems += [f"{n} is missing. The scripts read its prices, so keep it whatever its rank." for n, _ in suppliers.PLATFORMS if n not in names]
    if not all(isinstance(rank, int) for rank in ranks) or sorted(ranks) != list(range(1, len(platforms) + 1)):
        problems.append(f"popularity_rank must run from 1 to {len(platforms)}, each once.")
    return problems


def changes(before: list[dict], after: list[dict]) -> list[str]:
    old, new = ({p["name"]: p["score"] for p in platforms} for platforms in (before, after))
    found = [f"{name}: new in the register" for name in new if name not in old] + [f"{name}: no longer in the register" for name in old if name not in new]
    for name in old.keys() & new.keys():
        moved = [f"{part} {old[name][part]['points']} -> {new[name][part]['points']}" for part in RUBRIC if old[name][part]["points"] != new[name][part]["points"]]
        found += [f"{name}: {', '.join(moved)}"] if moved else []
    return sorted(found)


def save(platforms: list[dict]) -> None:
    save_json(REGISTER, platforms, indent=1)


def load() -> list[dict]:
    """The register with its points added up. A missing or damaged file counts as none, so the platform-scout can write a new one."""
    try:
        platforms = json.loads(REGISTER.read_text())
    except (OSError, ValueError):
        platforms = []
    return [
        {
            **p,
            "lookup": suppliers.HOW_READ.get(p["name"], p.get("lookup")),
            "money_complaints": p["score"]["complaints"]["points"] == 0,
            "reliability": sum(part["points"] for part in p["score"].values()),
            "reliability_why": "\n".join(f"{part} {e['points']}/{max(RUBRIC[part])}: {e['evidence']}" for part, e in p["score"].items()),
        }
        for p in platforms
    ]


def absent() -> list[str]:
    """Platforms that the scripts read but the register does not know. Without a reliability score none of their prices would count."""
    known = {p["name"] for p in load()}
    return [name for name, _ in suppliers.PLATFORMS if name not in known]


def age_in_days(today: date | None = None) -> int | None:
    """Days since the oldest check in the register, or None when there is no register."""
    checks = [date.fromisoformat(p["checked_at"]) for p in load()]
    return ((today or date.today()) - min(checks)).days if checks else None
