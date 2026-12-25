"""Writes the Excel workbook, and reads back the prices that the owner typed into an earlier one.

Every derived cell is a live formula, so changing a blue cell in Settings re-ranks vendors and
products. The value of each formula is stored with it, so previews that cannot calculate show it too.
"""

from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import openpyxl
import xlsxwriter
from xlsxwriter.utility import xl_col_to_name

from dropship.rows import MONEY_COMPLAINTS, SIMILAR_ITEM, Research, average_of, offer_rows, product_rows

AD_LIBRARY = "https://www.facebook.com/ads/library/?active_status=active&ad_type=all&country=BD&media_type=all&q="
LONGEST_LINK = 255  # HYPERLINK() gives an error in Excel for a longer address
OPEN, IN_VENDOR_PRICES = '"Open"', '"In Vendor Prices"'  # texts in formulas
PRICE = "Price (৳). Yellow: log in and type it here"
TYPED = "Typed"  # stands before the day in "Price read" when the owner typed the price
ONLY_A_NUMBER = {
    "validate": "decimal", "criteria": ">=", "value": 0, "error_title": "Only the number",
    "error_message": "Type the number alone in English digits, for example 130. With ৳ or tk it would not count.",
}
ONE_OF_THE_MATCHES = {
    "validate": "list", "source": ["Exact", "Similar", "Different"], "error_title": "Exact, Similar or Different",
    "error_message": "Choose Exact, Similar or Different.",
}
STYLES = {
    "text": {"text_wrap": True},
    "warning": {"text_wrap": True, "bg_color": "#F9DEDC"},
    "center": {"align": "center", "text_wrap": True},
    "address": {"font_color": "#1155CC", "underline": 1},
    "link": {"font_color": "#1155CC", "underline": 1, "text_wrap": True},
    "int": {"num_format": "#,##0", "align": "center"},
    "taka": {"num_format": '"৳"#,##0', "align": "center"},
    "taka_link": {"num_format": '"৳"#,##0', "align": "center", "font_color": "#1155CC", "underline": 1},
    "price": {"num_format": "#,##0.##", "align": "center"},
    "rating": {"num_format": "0.0", "align": "center"},
    "score": {"num_format": "0", "align": "center"},
    "multiple": {"num_format": '0.00"x"', "align": "center", "bold": True},
    "input": {"font_color": "#0000FF", "bg_color": "#FFF9DB", "align": "center", "num_format": "#,##0.####"},
    "input_text": {"font_color": "#0000FF", "bg_color": "#FFF9DB"},
    "input_taka": {"font_color": "#0000FF", "bg_color": "#FFF9DB", "align": "center", "num_format": '"৳"#,##0'},
}
STATUS_COLORS = {"Launch": "#E2F3E4", "Check the item": "#ECE4F7", "Thin margin": "#FCE8D5", "Price behind a login": "#E3EEFB", "No vendor found": "#F3F3F3"}


@dataclass(frozen=True)
class Column:
    key: str
    header: str
    width: float
    style: str = "text"
    formula: Callable[[int], str] | None = None  # takes the 0-based row index
    url: str | None = None  # row key that holds the link target
    hidden: bool = False
    style_of: Callable[[dict], str] | None = None  # picks the style from the row
    accepts: dict | None = None  # what the owner may type here


class Table:
    def __init__(self, name: str, columns: list[Column], rows: list[dict], top: int = 0, frozen: int = 2):
        self.name, self.columns, self.rows, self.top, self.frozen = name, columns, rows, top, frozen
        self.letters = {c.key: xl_col_to_name(i) for i, c in enumerate(columns)}

    def cell(self, key: str, i: int) -> str:
        return f"{self.letters[key]}{self.top + i + 2}"

    def range(self, key: str) -> str:
        first, letter = self.top + 2, self.letters[key]
        return f"'{self.name}'!${letter}${first}:${letter}${first + max(len(self.rows), 1) - 1}"

    # Excel before 2019 has no MAXIFS. And COUNTIF(range, ">"&cell) turns the cell into a text of 15 digits, so a
    # long decimal can count as larger than itself. The next two work everywhere.

    def place(self, key: str, i: int, group: str | None = None) -> str:
        """The rank of row i in a column, highest first. Equal values rank in the order of the rows."""

        def above(key: str) -> str:  # from the header to the row above, also after the reader has sorted the tab
            return f"${self.letters[key]}${self.top + 1}:${self.letters[key]}{self.top + i + 1}"

        def count(cells: Callable[[str], str], test: str) -> str:
            same = f"({cells(group)}={self.cell(group, i)})*" if group else ""
            return f"SUMPRODUCT({same}ISNUMBER({cells(key)})*({cells(key)}{test}{self.cell(key, i)}))"

        return f"{count(self.range, '>')}+{count(above, '=')}+1"

    def highest(self, key: str, i: int, group: str) -> str:
        """The highest number of a column among the rows that share row i's group."""
        return f"SUMPRODUCT(MAX(({self.range(group)}={self.cell(group, i)})*{self.range(key)}))"

    def write(self, book, styles, header) -> None:
        sheet = book.get_worksheet_by_name(self.name) or book.add_worksheet(self.name)
        sheet.set_row(self.top, 44)
        for c, column in enumerate(self.columns):
            sheet.set_column(c, c, column.width, None, {"hidden": column.hidden})
            sheet.write_string(self.top, c, column.header, header)
            if column.accepts and self.rows:
                sheet.data_validation(self.top + 1, c, self.top + len(self.rows), c, column.accepts)
            for i, row in enumerate(self.rows):
                style = column.style_of(row) if column.style_of else column.style
                self._write_cell(sheet, self.top + 1 + i, c, column, row, i, styles[style])
        sheet.freeze_panes(self.top + 1, self.frozen)
        _print_on_one_page_width(sheet)
        sheet.repeat_rows(self.top)
        if self.rows:
            sheet.autofilter(self.top, 0, self.top + len(self.rows), len(self.columns) - 1)

    @staticmethod
    def _write_cell(sheet, r, c, column, row, i, style) -> None:
        value = row.get(column.key)
        url = row.get(column.url) if column.url else None
        if column.formula:
            sheet.write_formula(r, c, "=" + column.formula(i), style, "" if value is None else value)
        elif url and len(url) <= 2000:
            sheet.write_url(r, c, url, style, string=str(value or "Open"))
            if isinstance(value, (int, float)):
                sheet.write_number(r, c, value, style)  # still a link, and formulas can use the number
        elif value is None or value == "":
            sheet.write_blank(r, c, None, style)
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            sheet.write_number(r, c, value, style)
        else:
            sheet.write_string(r, c, str(value), style)


def _mark(book, table: Table, key: str, formula: str, look) -> None:
    """Changes the look of the cells of one column for which the formula, written for its first row, is true."""
    column, first = [c.key for c in table.columns].index(key), table.top + 1
    book.get_worksheet_by_name(table.name).conditional_format(
        first, column, first + max(len(table.rows), 1) - 1, column, {"type": "formula", "criteria": formula, "format": look})


def _link(address: str, label: str, without: str) -> str:
    """A link in a formula, or only a text when Excel cannot open the address from there."""
    return f"IF(LEN({address})>{LONGEST_LINK},{without},HYPERLINK({address},{label}))"


def _print_on_one_page_width(sheet) -> None:
    sheet.set_landscape()
    sheet.set_paper(8)  # A3
    sheet.set_margins(0.3, 0.3, 0.4, 0.4)
    sheet.fit_to_pages(1, 0)


def _platform_table(research: Research) -> Table:
    rows = sorted(research.platforms, key=lambda p: (p.get("popularity_rank") or 999, p["name"]))
    return Table(
        "Platforms",
        [
            Column("popularity_rank", "Popularity rank", 11, "center"),
            Column("name", "Platform", 22, "link", url="url"),
            Column("reliability", "Reliability (0-100)", 12, "score"),
            Column("reliability_why", "Why this reliability score", 48),
            Column("popularity", "Popularity evidence", 44),
            Column("dropship", "Ships single orders to your customer?", 20),
            Column("price_access", "Reseller price visible", 22),
            Column("delivery", "Delivery charge", 28),
            Column("fee", "Signup fee", 16),
            Column("risks", "Risks", 44, style_of=lambda p: "warning" if p.get("money_complaints") else "text"),
            Column("lookup", "How prices are read", 26),
            Column("checked_at", "Checked", 13, "center"),
        ],
        rows,
    )


def _offer_table(rows: list[dict], platforms: Table) -> Table:
    table = Table("Vendor Prices", [], rows)

    def ref(key):
        return lambda i: table.cell(key, i)

    price, match, eligible, usable, cheapness = ref("price"), ref("match"), ref("eligible"), ref("usable"), ref("cheapness")
    product, reliability, price_score, rank = ref("product_id"), ref("reliability"), ref("price_score"), ref("rank")
    login_cost, login_cheapness, login_score = ref("login_cost"), ref("login_cheapness"), ref("login_score")

    def platform_row(i: int) -> str:
        return f"MATCH({table.cell('vendor', i)},{platforms.range('name')},0)"

    table.columns = [
        Column("product", "Product", 28),
        Column("vendor", "Vendor", 18),
        Column("title", "Listing found", 46, "link", url="url"),
        Column("match", "Match", 10, "center", accepts=ONE_OF_THE_MATCHES),
        Column("note", "What differs, and other notes", 48),
        Column("second_check", "Second check", 18, "center"),
        Column("price", PRICE, 15, "taka", style_of=lambda row: "input_taka" if row["price_type"] == "Login needed" else "taka", accepts=ONLY_A_NUMBER),
        Column("price_type", "Price type", 13, "center"),
        Column("shop_price", "Vendor's own shop price (৳)", 12, "taka"),
        Column("min_qty", "Min. qty", 8, "int"),
        Column("stock", "Stock", 13, "center"),
        Column("variant", "Vendor's variants", 13, "center"),
        Column("delivery", "Delivery charge", 40),
        Column(
            "reliability", "Reliability", 11, "score",
            lambda i: (
                f'IFERROR(IF(INDEX({platforms.range("reliability")},{platform_row(i)})="","",'
                f'INDEX({platforms.range("reliability")},{platform_row(i)})),"")'
            ),
        ),
        Column(
            "usable", "Counts?", 9, "center",
            lambda i: (
                f'IF(AND({eligible(i)}="Yes",OR({match(i)}="Exact",COUNTIFS({table.range("product_id")},{product(i)},'
                f'{table.range("match")},"Exact",{table.range("eligible")},"Yes")=0)),"Yes","No")'
            ),
        ),
        Column(
            "price_score", "Price score", 10, "score",
            lambda i: f'IF({usable(i)}="Yes",{cheapness(i)}/{table.highest("cheapness", i, "product_id")}*100,"")',
        ),
        Column(
            "score", "Vendor score", 10, "score",
            lambda i: f'IF({usable(i)}="Yes",weight_price*{price_score(i)}+weight_reliability*{reliability(i)},"")',
        ),
        Column("rank", "Rank", 8, "center", lambda i: f'IF({usable(i)}="Yes",{table.place("score", i, "product_id")},"")'),
        Column("fetched_at", "Price read", 17, "center"),
        Column("typed_before", "Typed in an earlier workbook (৳)", 12, "taka", hidden=True),
        Column("typed_in", "That workbook", 30, hidden=True),
        Column("product_id", "Product key", 24, hidden=True),
        Column(
            "eligible", "Meets the rules", 9,
            formula=lambda i: (
                f'IF(AND(N({price(i)})>0,OR({match(i)}="Exact",{match(i)}="Similar"),'
                f'OR({table.cell("price_type", i)}="Reseller",{table.cell("price_type", i)}="Wholesale",{table.cell("price_type", i)}="Login needed"),'
                f'{table.cell("stock", i)}<>"Out of stock",N({table.cell("min_qty", i)})<=1,'
                f'ISNUMBER({reliability(i)}),N({reliability(i)})>=min_reliability),"Yes","No")'
            ),
            hidden=True,
        ),
        Column("cheapness", "1 / price", 10, formula=lambda i: f'IF({usable(i)}="Yes",1/{price(i)},0)', hidden=True),
        Column("rank_key", "Rank key", 28, formula=lambda i: f'{product(i)}&"|"&{rank(i)}', hidden=True),
        Column("vendor_label", "Vendor with warning", 28, hidden=True),
        Column(
            "login_label", "Vendor to log in to", 28,
            formula=lambda i: f'{table.cell("vendor_label", i)}&IF({match(i)}="Exact","","{SIMILAR_ITEM}")', hidden=True,
        ),
        Column(
            "login_cost", "Most you would pay after login", 12,
            formula=lambda i: (
                f'IF(AND({table.cell("price_type", i)}="Login needed",N({price(i)})=0,N({table.cell("shop_price", i)})>0,'
                f'OR({match(i)}="Exact",{match(i)}="Similar"),{table.cell("stock", i)}<>"Out of stock",N({table.cell("min_qty", i)})<=1,'
                f'ISNUMBER({reliability(i)}),N({reliability(i)})>=min_reliability),{table.cell("shop_price", i)},"")'
            ),
            hidden=True,
        ),
        Column(
            "login_cheapness", "1 / that price", 12,
            formula=lambda i: f'IF({login_cost(i)}="",0,1/{login_cost(i)})', hidden=True,
        ),
        Column(
            "login_score", "Vendor score at that price", 12,
            formula=lambda i: (
                f'IF({login_cheapness(i)}=0,0,'
                f'weight_price*({login_cheapness(i)}/{table.highest("login_cheapness", i, "product_id")}*100)+weight_reliability*{reliability(i)})'
            ),
            hidden=True,
        ),
        Column(
            "login_key", "Login first key", 28,
            formula=lambda i: f'IF(AND({login_score(i)}>0,{login_score(i)}={table.highest("login_score", i, "product_id")}),{product(i)}&"|login","")',
            hidden=True,
        ),
    ]
    table.letters = {c.key: xl_col_to_name(i) for i, c in enumerate(table.columns)}
    return table


def _product_table(rows: list[dict], offers: Table) -> Table:
    table = Table("Products", [], rows, frozen=3)

    def cell(key):
        return lambda i: table.cell(key, i)

    price, cost, multiple, vendor_row, login_row = cell("price_bdt"), cell("cost"), cell("multiple"), cell("vendor_row"), cell("login_row")

    def from_best_offer(key: str, text: bool = False) -> Callable[[int], str]:
        as_text = '&""' if text else ""  # an empty cell would otherwise come out as 0
        return lambda i: f'IF({vendor_row(i)}="","",INDEX({offers.range(key)},{vendor_row(i)}){as_text})'

    def when_costed(expression: Callable[[int], str]) -> Callable[[int], str]:
        return lambda i: f'IF({cost(i)}="","",{expression(i)})'

    def ratio(key: str) -> Callable[[int], str]:
        return lambda i: f'IF(OR({cost(i)}="",N({table.cell(key, i)})=0),"",{table.cell(key, i)}/{cost(i)})'

    table.columns = [
        Column(
            "launch_order", "Launch order", 9, "center",
            lambda i: f'IF({table.cell("above_average", i)}="Yes",{table.place("multiple", i)},"")',
        ),
        Column(
            "status", "Status", 19, "center",
            lambda i: (
                f'IF({table.cell("above_average", i)}="Yes",IF(MIN({multiple(i)},{table.cell("market_multiple", i)})<own_low,"Thin margin",'
                f'IF({table.cell("match", i)}="Exact","Launch","Check the item")),'
                f'IF({table.cell("above_average", i)}="No","Below average",'
                f'IF({table.cell("waiting", i)}>0,"Price behind a login","No vendor found")))'
            ),
        ),
        Column("name", "Product", 30, "link", url="url"),
        Column("variant", "Variant", 34),
        Column("category", "Category", 18),
        Column("source", "Found on", 14, "center"),
        Column("sales_30d", "Last 30 day sales", 11, "int"),
        Column(
            "price_bdt", "Selling Price (৳)", 11, "taka",
            lambda i: f'IF(N({table.cell("price", i)})=0,"",{table.cell("price", i)}*INDEX(fx_rate,MATCH({table.cell("currency", i)},fx_code,0)))',
        ),
        Column(
            "revenue", "Est Revenue (৳)", 14, "taka",
            lambda i: f'IF(OR({price(i)}="",{table.cell("sales_30d", i)}=""),"",{table.cell("sales_30d", i)}*{price(i)})',
        ),
        Column("vendor", "Best Vendor", 18, "center", from_best_offer("vendor_label")),
        Column(
            "supplier_label", "Supplier Link", 11, "link",
            lambda i: f'IF({vendor_row(i)}="","",{_link(table.cell("supplier_url", i), OPEN, IN_VENDOR_PRICES)})',
        ),
        Column("match", "Vendor match", 9, "center", from_best_offer("match")),
        Column("second_check", "Second check", 18, "center", from_best_offer("second_check", text=True)),
        Column("cost", "Cost Price (৳)", 10, "taka", from_best_offer("price")),
        Column("multiple", "Selling Multiple", 10, "multiple", ratio("price_bdt")),
        Column(
            "vendor_shop_price", "Vendor's own shop price (৳)", 12, "taka",
            lambda i: f'IF({vendor_row(i)}="","",IF(N(INDEX({offers.range("shop_price")},{vendor_row(i)}))=0,"",INDEX({offers.range("shop_price")},{vendor_row(i)})))',
        ),
        Column("reliability", "Vendor reliability", 10, "score", from_best_offer("reliability")),
        Column(
            "compared", "Vendor prices compared", 10, "int",
            lambda i: f'COUNTIFS({offers.range("product_id")},{table.cell("id", i)},{offers.range("usable")},"Yes")',
        ),
        Column(
            "waiting", "Prices behind a login", 10, "int",
            lambda i: (
                f'COUNTIFS({offers.range("product_id")},{table.cell("id", i)},{offers.range("price_type")},"Login needed",{offers.range("match")},"<>Different")'
                f'-COUNTIFS({offers.range("product_id")},{table.cell("id", i)},{offers.range("price_type")},"Login needed",{offers.range("match")},"<>Different",'
                f'{offers.range("price")},">0")'
            ),
        ),
        Column(
            "login_vendor", "Vendor to log in to first", 18, "link",
            lambda i: (
                f'IF({login_row(i)}="","",'
                f'{_link(*(f"INDEX({offers.range(key)},{login_row(i)})" for key in ("url_text", "login_label", "login_label")))})'
            ),
        ),
        Column(
            "login_cost", "Its public shop price (৳)", 11, "taka",
            lambda i: f'IF({login_row(i)}="","",INDEX({offers.range("login_cost")},{login_row(i)}))',
        ),
        Column(
            "login_multiple", "Multiple if you pay that price", 12, "multiple",
            lambda i: f'IF(OR({price(i)}="",{login_row(i)}=""),"",{price(i)}/{table.cell("login_cost", i)})',
        ),
        Column(
            "above_average", "Above average?", 9, "center",
            lambda i: (
                f'IF({multiple(i)}="","",IF(COUNT({table.range("multiple")})<=1,"Yes",'
                f'IF({multiple(i)}>AVERAGE({table.range("multiple")}),"Yes","No")))'
            ),
            hidden=True,
        ),
        Column("market_price", "Lowest shop price in Bangladesh (৳)", 13, "taka", url="market_url", style_of=lambda row: "taka_link" if row.get("market_url") else "taka"),
        Column("market_multiple", "Multiple at that price", 10, "multiple", ratio("market_price")),
        Column(
            "top_bdt", "Highest price the same item sells at (৳)", 13, "taka",
            lambda i: f'IF(N({table.cell("top_price", i)})=0,"",{table.cell("top_price", i)}*INDEX(fx_rate,MATCH({table.cell("currency", i)},fx_code,0)))',
        ),
        Column("top_multiple", "Multiple at the highest price", 10, "multiple", ratio("top_bdt")),
        Column("sellers", "Sellers of the same item seen", 10, "int"),
        Column("all_sales", "Last 30 day sales of all of them", 11, "int"),
        Column("own_low", "Your price from (৳)", 11, "taka", when_costed(lambda i: f"{cost(i)}*own_low")),
        Column("own_high", "Your price to (৳)", 11, "taka", when_costed(lambda i: f"{cost(i)}*own_high")),
        Column(
            "in_band", "In price band?", 9, "center",
            when_costed(
                lambda i: f'IF(AND(MAX({table.cell("own_high", i)},N({table.cell("market_price", i)}))>=band_low,{table.cell("own_low", i)}<=band_high),"Yes","No")'
            ),
        ),
        Column("rating", "Rating", 8, "rating"),
        Column("reviews", "Reviews", 9, "int"),
        Column("freshness", "New or rising?", 12, "center"),
        Column("solves", "Problem it solves", 34),
        Column("why", "What the scout saw, before vendors were checked", 40),
        Column("competitor_ad", "Competitor ad (paste its link here)", 30, "input_text"),
        Column("title", "Title on the shop", 50),
        Column("url", "Product URL", 30, "address", url="url"),
        Column("supplier_url", "Supplier URL", 30, "address", from_best_offer("url_text")),
        Column("fetched_at", "Read on", 17, "center"),
        Column("price", "Price on the shop", 10, "price"),
        Column("currency", "Currency", 9, "center"),
        Column("top_price", "Highest price on the shop", 10, "price", hidden=True),
        Column("id", "Product key", 24, hidden=True),
        Column(
            "vendor_row", "Vendor row", 10, formula=lambda i: f'IFERROR(MATCH({table.cell("id", i)}&"|1",{offers.range("rank_key")},0),"")',
            hidden=True,
        ),
        Column(
            "login_row", "Login row", 10, formula=lambda i: f'IFERROR(MATCH({table.cell("id", i)}&"|login",{offers.range("login_key")},0),"")',
            hidden=True,
        ),
    ]
    table.letters = {c.key: xl_col_to_name(i) for i, c in enumerate(table.columns)}
    return table


def _launch_table(products: Table) -> Table:
    ranked = sorted((r for r in products.rows if r["launch_order"]), key=lambda r: r["launch_order"])
    table = Table("Launch", [], [], top=5)

    def pull(key: str, text: bool = False) -> Callable[[int], str]:
        as_text = '&""' if text else ""  # an empty cell would otherwise come out as 0
        return lambda i: f'IFERROR(INDEX({products.range(key)},MATCH({i + 1},{products.range("launch_order")},0)){as_text},"")'

    def link(target: Callable[[int], str], label: str, without: str = IN_VENDOR_PRICES) -> Callable[[int], str]:
        return lambda i: f'IF({table.cell("name", i)}="","",{_link(target(i), label, without)})'

    table.columns = [
        Column("order", "Launch order", 9, "center", lambda i: f'IF({table.cell("name", i)}="","",{i + 1})'),
        Column("status", "Status", 13, "center", pull("status")),
        Column("name", "Product", 32, formula=pull("name")),
        Column("variant", "Variant", 34, formula=pull("variant")),
        Column("sales_30d", "Last 30 day sales", 11, "int", pull("sales_30d")),
        Column("price_bdt", "Selling Price (৳)", 11, "taka", pull("price_bdt")),
        Column("revenue", "Est Revenue (৳)", 14, "taka", pull("revenue")),
        Column("vendor", "Best Vendor", 18, "center", pull("vendor")),
        Column("match", "Vendor match", 9, "center", pull("match")),
        Column("second_check", "Second check", 18, "center", pull("second_check")),
        Column("supplier_label", "Supplier Link", 11, "link", link(pull("supplier_url"), OPEN)),
        Column("cost", "Cost Price (৳)", 10, "taka", pull("cost")),
        Column("multiple", "Selling Multiple", 10, "multiple", pull("multiple")),
        Column("own_low", "Your price from (৳)", 11, "taka", pull("own_low")),
        Column("own_high", "Your price to (৳)", 11, "taka", pull("own_high")),
        Column("vendor_shop_price", "Vendor's own shop price (৳)", 12, "taka", pull("vendor_shop_price")),
        Column(
            "ads", "Ad Library Search", 13, "link",
            link(lambda i: f'"{AD_LIBRARY}"&SUBSTITUTE({table.cell("name", i)}," ","%20")', '"Search ads"', '"-"'),
        ),
        Column("competitor_ad", "Competitor Ad (paste it in Products)", 26, formula=pull("competitor_ad", text=True)),
        Column("market_price", "Competitor Selling Price (৳)", 13, "taka", lambda i: f'IF(N({pull("market_price")(i)})=0,"",{pull("market_price")(i)})'),
    ]
    table.letters = {c.key: xl_col_to_name(i) for i, c in enumerate(table.columns)}
    blank = dict.fromkeys(table.letters)
    # One row for every product: a new setting or a typed price can bring any of them up here.
    table.rows = [{**row, "order": i, "ads": "Search ads"} for i, row in enumerate(ranked, 1)] + [blank] * (len(products.rows) - len(ranked))
    return table


def _write_settings(book, research: Research, styles, header) -> None:
    s = research.settings
    sheet = book.add_worksheet("Settings")
    sheet.set_column(0, 0, 34)
    sheet.set_column(1, 1, 13)
    sheet.set_column(2, 2, 90)
    sheet.write_row(0, 0, ["Setting", "Value", "What it does"], header)
    rows = [
        ("own_low", "Your price, from (x cost)", s.own_low, "Reference video 9:50: on your own website you can charge 2.5 to 3 times cost."),
        ("own_high", "Your price, to (x cost)", s.own_high, "Same rule, upper end."),
        ("band_low", "Price band, from (৳)", s.band_low, "Reference video 30:40: ₹499 to ₹1,499 keeps failed deliveries acceptable. Converted at the rate below."),
        ("band_high", "Price band, to (৳)", s.band_high, "Same rule, upper end."),
        ("weight_price", "Vendor choice: weight of price", s.weights.price, "Share of the vendor score that comes from being cheap. The two weights should add up to 1."),
        ("weight_reliability", "Vendor choice: weight of reliability", s.weights.reliability, "Share of the vendor score that comes from the reliability score in the Platforms tab."),
        ("min_reliability", "Vendor choice: minimum reliability", s.weights.min_reliability, "Vendors below this score are never chosen, however cheap."),
    ]
    sheet.data_validation(1, 1, len(rows), 1, ONLY_A_NUMBER)
    for r, (name, label, value, note) in enumerate(rows, start=1):
        sheet.write_string(r, 0, label, styles["text"])
        sheet.write_number(r, 1, value, styles["input"])
        sheet.write_string(r, 2, note, styles["text"])
        book.define_name(name, f"=Settings!$B${r + 1}")
    top = len(rows) + 2
    sheet.write_row(top, 0, ["Currency", "৳ for 1 unit", "Source"], header)
    codes = sorted(s.fx_to_bdt)
    for i, code in enumerate(codes, start=1):
        sheet.write_string(top + i, 0, code, styles["center"])
        sheet.write_number(top + i, 1, s.fx_to_bdt[code], styles["input"])
        sheet.write_string(top + i, 2, "Base currency" if code == "BDT" else s.fx_note, styles["text"])
    first, last = top + 2, top + 1 + len(codes)
    sheet.data_validation(first - 1, 1, last - 1, 1, ONLY_A_NUMBER)
    book.define_name("fx_code", f"=Settings!$A${first}:$A${last}")
    book.define_name("fx_rate", f"=Settings!$B${first}:$B${last}")
    notes = [
        "Blue numbers on yellow are yours to change. Every other cell recalculates from them.",
        "Vendor Prices also has yellow cells: log in to that vendor, type the reseller price, and the vendor joins the comparison. Start with the darker ones, which belong to the 'Vendor to log in to first'.",
        "Prices you typed are taken over into the next workbooks for 30 days, as long as this file stays in the output folder. You may go on typing in an older workbook.",
        "Know better than the agents? Change Match in Vendor Prices, for example after you ordered one piece. Only an Exact item can reach the status Launch. The next run judges again.",
        "'Vendor to log in to first' is the vendor that would win if every price behind a login were that vendor's own public shop price.",
        "'Multiple if you pay that price' uses this shop price as your cost. Resellers usually pay less. At ShopBase BD it was about a third less in December 2026.",
        "'Similar item' behind a vendor: its item differs, or nobody could see that it is the same. Vendor Prices says which. A smaller or simpler item makes the multiple look better than it is.",
        f"'{MONEY_COMPLAINTS}' behind a vendor: in the last 12 months three or more public reviews complained about unpaid money or called it a fraud. Nobody has checked them. Platforms says where and when they were written.",
        "Second check: two agents judge each pair on their own. When they differ, the stricter verdict counts.",
        "Selling Multiple = Selling Price / Cost Price (reference video 8:55). Est Revenue = Last 30 day sales x Selling Price.",
        "Launch lists products whose Selling Multiple beats the average, highest first (reference video 12:20 to 12:55).",
        "Two marks are additions to the video. Thin margin: the multiple is still below 'Your price, from', at the best seller's price or at the lowest shop price in Bangladesh.",
        "Check the item: the multiple is high enough, but the vendor's item is only similar.",
        "Highest price the same item sells at: from the other best-selling listings of that item. It shows what some buyers already pay.",
        "Last 30 day sales is the shop's own figure. Daraz gives a 'Sold/Month' count for that one listing. Amazon shows a minimum: '4K+' is entered as 4,000.",
        "Counts? is Yes for the same or a similar item, sold to resellers one piece at a time, not marked out of stock, from a vendor above the minimum reliability.",
        "A Similar offer counts only when no Exact one does.",
        f"Run {research.run_id}.",
    ]
    for i, note in enumerate(notes):
        sheet.write_string(last + 1 + i, 0, note, styles["plain"])
    sheet.freeze_panes(1, 0)
    _print_on_one_page_width(sheet)


@dataclass(frozen=True)
class Typed:
    """A price that the owner typed. It is None where the owner deleted one that came from an earlier workbook."""

    price: float | None
    day: str
    book: str  # the name of the workbook it was typed into


def typed_prices(path: Path) -> dict[str, Typed]:
    """What the yellow price cells of a workbook hold, by listing address."""
    with closing(openpyxl.load_workbook(path, read_only=True, data_only=True)) as book:
        header, *rows = book["Vendor Prices"].iter_rows(values_only=True)
    address, kind, price, before, source, read = (
        header.index(name) for name in ("Listing URL", "Price type", PRICE, "Typed in an earlier workbook (৳)", "That workbook", "Price read"))
    saved, found = date.fromtimestamp(path.stat().st_mtime).isoformat(), {}
    for row in rows:
        now = row[price] if isinstance(row[price], (int, float)) and row[price] > 0 else None
        if row[kind] != "Login needed":
            continue
        if now != (row[before] or None):
            found[row[address]] = Typed(now, saved, path.name)  # typed, changed or deleted in this workbook
        elif now:
            found.setdefault(row[address], Typed(now, str(row[read] or saved).removeprefix(f"{TYPED} "), row[source]))  # only taken over
    return found


def build_workbook(research: Research, path: Path) -> Path:
    offers = offer_rows(research)
    for row in offers:
        row["url_text"] = row.get("url")
    products = product_rows(research, offers)
    for row in products:
        row["supplier_label"] = None if not row["vendor"] else (OPEN if len(row["supplier_url"]) <= LONGEST_LINK else IN_VENDOR_PRICES).strip('"')

    path.parent.mkdir(parents=True, exist_ok=True)
    with xlsxwriter.Workbook(str(path)) as book:
        base = {"font_name": "Arial", "font_size": 10, "valign": "vcenter"}
        styles = {name: book.add_format({**base, **spec}) for name, spec in STYLES.items()}
        styles["plain"] = book.add_format(base)
        header = book.add_format(
            {**base, "bold": True, "bg_color": "#000000", "font_color": "#FFFFFF", "align": "center", "text_wrap": True}
        )
        for name in ("Products", "Vendor Prices", "Platforms", "Launch"):
            book.add_worksheet(name)
        _write_settings(book, research, styles, header)

        platform_table = _platform_table(research)
        offer_table = _offer_table(offers, platform_table)
        offer_table.columns.append(Column("url_text", "Listing URL", 30, hidden=True))
        offer_table.letters["url_text"] = xl_col_to_name(len(offer_table.columns) - 1)
        product_table = _product_table(products, offer_table)
        launch_table = _launch_table(product_table)
        for table in (product_table, offer_table, platform_table, launch_table):
            table.write(book, styles, header)

        launch = book.get_worksheet_by_name("Launch")
        intro = "is the average Selling Multiple of all products with a vendor price. The products below beat it. "
        ready, not_ready = "Start with the first one marked Launch.", "None of them is marked Launch, so none is ready to sell yet."
        launch.write_formula(
            0, 1, f'="{intro}"&IF(COUNTIF({launch_table.range("status")},"Launch")>0,"{ready}","{not_ready}")',
            styles["plain"], intro + (ready if any(row["status"] == "Launch" for row in launch_table.rows) else not_ready),
        )
        average = average_of(products)
        launch.write_formula(
            0, 0, f'=IF(COUNT({product_table.range("multiple")})=0,"",AVERAGE({product_table.range("multiple")}))',
            styles["multiple"], "" if average is None else average,
        )
        launch.write_string(
            1, 1,
            "Thin margin: the best seller, or another shop in Bangladesh, asks less than 'Your price from' for the same item, so shoppers can find it "
            "cheaper than you can sell it. Compare more vendors before you spend money on ads.",
            styles["plain"],
        )
        launch.write_string(
            2, 1,
            "Check the item: the multiple is high, but the vendor's item differs from the best seller and may simply be a cheaper one. "
            "Read the note in Vendor Prices and order one piece. When it is the same after all, set its Match there to Exact.",
            styles["plain"],
        )
        launch.write_string(
            3, 1,
            "Red vendor's own shop price: it is below 'Your price from', so shoppers can find the vendor's item for less. "
            "ShopBase BD also accepts no complaints about an item that you sell above this price.",
            styles["plain"],
        )

        # These come before the row colours, because the first rule for a cell wins.
        alarm = book.add_format({"font_color": "#C00000", "bold": True})
        for table in (product_table, launch_table):
            _mark(book, table, "vendor_shop_price", f'=AND(N({table.cell("vendor_shop_price", 0)})>0,{table.cell("vendor_shop_price", 0)}<{table.cell("own_low", 0)})', alarm)
        _mark(book, offer_table, "price", f'=ISTEXT({offer_table.cell("price", 0)})', book.add_format({"bg_color": "#F4B6B0"}))
        _mark(book, offer_table, "price", f'=LEN({offer_table.cell("login_key", 0)})>0', book.add_format({"bg_color": "#FFDD66"}))
        _mark(book, product_table, "competitor_ad", "=TRUE", book.add_format({"bg_color": STYLES["input_text"]["bg_color"]}))
        for table, width in ((product_table, len(product_table.columns)), (launch_table, 3)):
            first = table.top + 1
            for label, color in STATUS_COLORS.items():
                rule = {"type": "formula", "criteria": f'=${table.letters["status"]}{first + 1}="{label}"', "format": book.add_format({"bg_color": color})}
                book.get_worksheet_by_name(table.name).conditional_format(first, 0, first + max(len(table.rows), 1) - 1, width - 1, rule)

        for name, rows, columns in (
            ("Skipped", research.skipped, [
                Column("title", "Item", 60, "link", url="url"), Column("category", "Category", 20),
                Column("source", "Found on", 14, "center"), Column("sales_30d", "Last 30 day sales", 11, "int"),
                Column("price", "Price on the shop", 10, "price"), Column("currency", "Currency", 9, "center"), Column("reason", "Why it was skipped", 70),
            ]),
            ("Run Log", research.log, [
                Column("step", "Step", 24), Column("status", "Status", 12, "center"), Column("detail", "Detail", 110),
            ]),
        ):
            Table(name, columns, rows).write(book, styles, header)
    return path
