"""The pricing rules must reproduce the sheet shown in the reference video (12:04 to 13:20)."""

import pytest

from dropship.pricing import average_multiple, est_revenue, own_price_range, rank_for_launch, selling_multiple

# product, last 30 day sales, selling price, cost price, est revenue and multiple as shown on screen
VIDEO_SHEET = [
    ("Astronaut Galaxy Projector", 4000, 689, 528, 2_756_000, 1.304924242),
    ("Lizard Repellent", 8000, 379, 54, 3_032_000, 7.018518519),
    ("Cervical Pillow", 3000, 597, 120, 1_791_000, 4.975),
    ("Pushup Board", 6000, 299, 345, 1_794_000, 0.8666666667),
    ("Karaoke", 6000, 547, 278, 3_282_000, 1.967625899),
    ("LED Writing Pad", 3000, 166, 80, 498_000, 2.075),
]


@pytest.mark.parametrize("name,sales,price,cost,revenue,multiple", VIDEO_SHEET)
def test_each_row_matches_the_video(name, sales, price, cost, revenue, multiple):
    assert est_revenue(sales, price) == revenue
    assert selling_multiple(price, cost) == pytest.approx(multiple, rel=1e-9)


def test_only_products_above_the_average_multiple_are_shortlisted_best_first():
    multiples = {name: selling_multiple(price, cost) for name, _, price, cost, _, _ in VIDEO_SHEET}
    assert average_multiple(multiples.values()) == pytest.approx(3.0346, abs=1e-4)
    assert rank_for_launch(multiples) == ["Lizard Repellent", "Cervical Pillow"]


def test_own_price_is_two_and_a_half_to_three_times_cost():
    assert own_price_range(200, 2.5, 3) == (500, 600)


def test_products_without_a_vendor_price_have_no_multiple_and_do_not_move_the_average():
    assert selling_multiple(500, None) is None
    assert selling_multiple(None, 100) is None
    assert selling_multiple(500, 0) is None
    assert average_multiple([4.0, None, 2.0]) == 3.0
    assert average_multiple([None]) is None
    assert rank_for_launch({"a": 4.0, "b": None, "c": 2.0}) == ["a"]


def test_a_single_priced_product_is_still_launchable():
    # "above average" can never be true for one product, so the only candidate stands on its own.
    assert rank_for_launch({"a": 4.0, "b": None}) == ["a"]
