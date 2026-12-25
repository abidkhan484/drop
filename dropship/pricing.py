"""The price factor from the reference video: Selling Multiple = selling price / cost price.

The workbook holds the same rules as live formulas. These functions supply the values stored
beside those formulas, and tests/test_workbook.py checks that the two agree.
"""

from collections.abc import Iterable


def est_revenue(last_30_day_sales: float | None, selling_price: float | None) -> float | None:
    if last_30_day_sales is None or selling_price is None:
        return None
    return last_30_day_sales * selling_price


def selling_multiple(selling_price: float | None, cost_price: float | None) -> float | None:
    if not selling_price or not cost_price:
        return None
    return selling_price / cost_price


def average_multiple(multiples: Iterable[float | None]) -> float | None:
    known = [m for m in multiples if m is not None]
    return sum(known) / len(known) if known else None


def rank_for_launch(multiples: dict[str, float | None]) -> list[str]:
    """Products whose multiple beats the average, highest first."""
    known = {name: m for name, m in multiples.items() if m is not None}
    if len(known) <= 1:
        return list(known)
    average = average_multiple(known.values())
    return sorted((name for name, m in known.items() if m > average), key=lambda name: -known[name])


def own_price_range(cost_price: float, low: float, high: float) -> tuple[float, float]:
    """What to charge on your own website, as multiples of cost."""
    return cost_price * low, cost_price * high
