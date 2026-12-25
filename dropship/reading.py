"""Turns what a site sends into values. One odd row costs only itself, never the whole list."""

from collections.abc import Callable, Iterable

ODD_DATA = (KeyError, TypeError, ValueError, AttributeError)  # what Python raises when data has another shape than expected


def number(value) -> float | None:
    """A figure as a site writes it: 1299, "1299" or "1,299.00"."""
    return float(str(value).replace(",", "")) if value not in (None, "") else None


def good_rows(rows: Iterable, read: Callable) -> list:
    """read(row) for every row that it understands. When it understands none of them, the site has changed."""
    found, problem = [], None
    for row in rows:
        try:
            found.append(read(row))
        except ODD_DATA as error:
            problem = error
    if problem and not found:
        raise ValueError(f"no product could be read, so the site has changed: {problem!r}")
    return found
