import pytest

from dropship.amazon import NotReadable, bought_in_past_month, parse, read_saved

RESULT = """<div data-component-type="s-search-result" data-asin="B0DY1RBSN2"><img class="s-image" src="https://m.media-amazon.com/a.jpg">
<h2>Grass Broom</h2><div data-cy="reviews-ratings-slot">3.8 out of 5 stars</div><a aria-label="1,818 ratings">1.8K</a>
<div data-cy="price-recipe"><span class="a-price"><span class="a-offscreen">₹1,299</span></span>
<span class="a-price a-text-price" data-a-strike="true"><span class="a-offscreen">₹1,999</span></span></div>
<span>5K+ bought</span> <span>in past month</span></div>"""


@pytest.mark.parametrize(
    "text,units",
    [("4K+ bought in past month", 4000), ("50+ bought in past month", 50), ("1.2L+ bought in past month", 120_000),
     ("8K+ bought in past week", None), ("", None)],
)
def test_the_sales_badge(text, units):
    assert bought_in_past_month(text) == units


def test_a_saved_search_page():
    (row,) = parse(f"<html><body>{RESULT}</body></html>", "2026-12-25 10:00")
    assert (row["id"], row["title"], row["price"], row["sales_30d"], row["rating"], row["reviews"], row["currency"]) == (
        "amazon-B0DY1RBSN2", "Grass Broom", 1299, 5000, 3.8, 1818, "INR")


@pytest.mark.parametrize(
    "html,reason",
    [('<form action="/errors_page/validateCaptcha">Click the button below to continue shopping</form>', "block page"),
     ("<html><div id='gridItemRoot'>#1 Broom</div></html>", "Best Sellers lists do not show monthly sales")],
)
def test_other_pages_are_refused_with_a_reason(html, reason):
    with pytest.raises(NotReadable, match=reason):
        parse(html, "2026-12-25 10:00")


def test_only_rupee_prices_are_read():
    (row,) = parse(f"<html><body>{RESULT.replace('₹1,299', '$299.00')}</body></html>", "2026-12-25 10:00")
    assert row["price"] is None


def test_photos_come_from_the_saved_folder_and_never_from_amazon(tmp_path):
    page = tmp_path / "kitchen.html"
    page.write_text(f"<html><body>{RESULT}</body></html>")
    assert read_saved(page)[0]["image"] is None
    (tmp_path / "kitchen page_files").mkdir()
    photo = tmp_path / "kitchen page_files" / "a.jpg"
    photo.write_bytes(b"photo")
    for source, expected in (("./kitchen%20page_files/a.jpg", str(photo)), ("./kitchen%20page_files/gone.jpg", None), ("../../etc/hostname", None)):
        page.write_text(f"<html><body>{RESULT.replace('https://m.media-amazon.com/a.jpg', source)}</body></html>")
        assert read_saved(page)[0]["image"] == expected
