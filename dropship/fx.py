"""Today's exchange rates into taka."""

from dropship import web

SOURCE = "https://open.er-api.com/v6/latest/BDT"


def rates_to_bdt(codes: tuple[str, ...] = ("INR", "USD")) -> tuple[dict[str, float], str]:
    data = web.get(SOURCE).json()
    if data.get("result") != "success":
        raise ValueError(f"No exchange rates from {SOURCE}")
    rates = {"BDT": 1.0, **{code: round(1 / data["rates"][code], 4) for code in codes}}
    return rates, f"exchangerate-api.com, {data['time_last_update_utc'][:16]}"
