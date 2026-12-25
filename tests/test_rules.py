import pytest
from test_flow import RULES

from dropship import rules


@pytest.fixture
def changed(tmp_path):
    """Loads sample rules after replacing one piece of their text."""

    def load(old: str, new: str) -> dict:
        assert RULES.count(old) == 1
        path = tmp_path / "rules.toml"
        path.write_text(RULES.replace(old, new))
        return rules.load(path)

    return load


def test_the_rules_in_use_are_in_order():
    assert rules.load()["search"]["min_sales"] >= 1


@pytest.mark.parametrize(
    "old,new,problem",
    [
        ("min_sales = 10", "min_sales = 0", "search.min_sales must be at least 1"),
        ("min_price = 250", "min_price = 5000", "search.min_price must be above 0 and below max_price"),
        ("min_price = 250", 'min_price = "250"', "search.min_price must be a number"),
        ("min_reliability = 30", "", "vendor.min_reliability must be a number"),
        ("weight_price = 0.5", "weight_price = 0.6", "must add up to 1"),
        ("low = 2.5", "low = 3.5", "your_price.low must be above 0 and not above high"),
        ("band_inr = [499, 1499]", "band_inr = [499]", "your_price.band_inr must hold two numbers, the lower one first"),
        ('countries = ["bd", "pk"]', 'countries = ["bd", "in"]', "in is not one of bd, pk, lk, np"),
        ("max_price = 3000", "max_price = 3000 taka", "line"),
        ('daraz = ["lighting"]', 'daraz = "lighting"', "categories.home: daraz must be a list of addresses in brackets"),
        ('daraz = ["lighting"]', "daraz = []", "categories.home: daraz must be a list of addresses in brackets"),
    ],
)
def test_a_mistake_is_named_so_that_the_owner_can_mend_it(changed, old, new, problem):
    with pytest.raises(rules.BadRules, match=problem):
        changed(old, new)


def test_rules_that_are_gone_are_named(tmp_path):
    with pytest.raises(rules.BadRules, match="none.toml cannot be read"):
        rules.load(tmp_path / "none.toml")
