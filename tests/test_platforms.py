import copy
import json
import re
from datetime import date
from pathlib import Path

from dropship import platforms, suppliers


def entry(name, rank, **points):
    return {
        "name": name, "popularity_rank": rank, "sources": ["https://play.google.com/x"], **{field: "Seen" for field in platforms.TEXT_FIELDS if field != "name"},
        "checked_at": "2026-12-20", "score": {part: {"points": points.get(part, max(table)), "evidence": f"Evidence for {part}"} for part, table in platforms.RUBRIC.items()},
    }


REGISTER = [entry(name, rank) for rank, (name, _) in enumerate(suppliers.PLATFORMS, 1)]


def test_the_example_for_the_platform_scout_is_accepted():
    example = json.loads(re.search(r"```json\n(.*?)```", Path(".claude/agents/platform-scout.md").read_text(), re.S)[1])
    assert platforms.problems_in(example) == [f"{name} is missing. The scripts read its prices, so keep it whatever its rank." for name, _ in suppliers.PLATFORMS]


def test_the_register_says_how_the_scripts_read_a_platform_whatever_the_scout_wrote():
    platforms.save([entry("Nittoz", 1), entry("Shop", 2)])
    assert [p["lookup"] for p in platforms.load()] == [suppliers.HOW_READ["Nittoz"], "Seen"]
    assert set(suppliers.HOW_READ) == {name for name, _ in suppliers.PLATFORMS}


def test_reliability_adds_up_and_shows_its_reasons():
    platforms.save([entry("Shop", 1, size=15, complaints=0)])
    (shop,) = platforms.load()
    assert shop["reliability"] == 15 + 20 + 20 + 20 + 0
    assert "size 15/25: Evidence for size" in shop["reliability_why"] and shop["money_complaints"]
    assert platforms.age_in_days(date(2026, 12, 30)) == 10


def test_a_damaged_register_counts_as_none_so_that_the_scout_can_replace_it():
    platforms.REGISTER.write_text('[{"name": "Nitt')
    assert platforms.load() == [] and platforms.age_in_days() is None and platforms.absent()
    platforms.save(REGISTER)
    assert platforms.absent() == []


def test_an_entry_without_evidence_or_with_points_outside_the_table_is_refused():
    assert platforms.problems_in(REGISTER) == []
    bad = copy.deepcopy(REGISTER)
    bad[0]["score"]["size"] = {"points": 17, "evidence": ""}
    bad[1] = {**bad[1], "delivery": "", "popularity_rank": None}
    found = "\n".join(platforms.problems_in(bad[:3] + bad[:1]))
    for part in ("size.points must be one of 25, 15, 8, 0", "size.evidence", "delivery is missing", "listed twice", "BBazar is missing", "run from 1 to 4"):
        assert part in found


def test_changes_name_the_part_that_moved():
    after = copy.deepcopy(REGISTER[1:]) + [entry("New shop", 1)]
    after[0]["score"]["complaints"]["points"] = 0
    assert platforms.changes(REGISTER, after) == ["New shop: new in the register", "Nittoz: complaints 15 -> 0", "ShopBase BD: no longer in the register"]


def test_an_entry_that_would_break_the_commands_is_refused():
    bad = copy.deepcopy(REGISTER)
    bad[0]["score"]["total"] = 74
    bad[1]["checked_at"] = "25 Dec 2026"
    found = "\n".join(platforms.problems_in(bad))
    assert "remove total from score" in found and "checked_at must be a date like 2026-12-25" in found
