import os
import time
from concurrent.futures import ProcessPoolExecutor

import httpx
import pytest

from dropship import robots, web


@pytest.mark.parametrize(
    "status,text",
    [
        (200, "<p>Enter the characters you see below</p>"),
        (200, "<script>location='https://www.daraz.com.bd/_____tmd_____/punish?x5secdata=1'</script>"),
        (200, "<html><title>Just a moment...</title>"),
        (503, "<html>Sorry</html>"),
        (429, ""),
    ],
)
def test_block_pages_are_refused_and_never_returned_as_data(status, text):
    with pytest.raises(web.Blocked):
        web.check("https://shop.example/x", status, text)


def test_an_ordinary_page_passes():
    assert web.check("https://shop.example/x", 200, "<title>Neck pillow</title>").status == 200


def test_a_site_that_refused_is_left_alone_for_hours_and_others_are_not(monkeypatch):
    monkeypatch.setattr(web, "GAP_SECONDS", 0)
    with pytest.raises(web.Blocked):
        web.check("https://www.shop.example/x", 200, "location='/_____tmd_____/punish?x'")
    with pytest.raises(web.Blocked, match="left alone"), web.turn("https://www.shop.example/other"):
        raise AssertionError("the site was visited again")
    with web.turn("https://other.example/"):
        pass
    long_ago = time.time() - (web.REST_HOURS + 1) * 3600
    os.utime(web.LOCKS / "www.shop.example.refused", (long_ago, long_ago))
    with web.turn("https://www.shop.example/other"):
        pass


@pytest.mark.parametrize("answer", ["no", None])
def test_a_site_whose_terms_exclude_robots_is_visited_only_when_the_owner_allows_it(answer, monkeypatch):
    monkeypatch.setattr(web, "GAP_SECONDS", 0)
    monkeypatch.setattr(web, "SLOW_SITES", {})
    robots.ANSWERS.write_text(f'daraz = "{answer}"\nbbazar = "yes"\n') if answer else robots.ANSWERS.unlink()
    for url in ("https://www.daraz.pk/kitchen/", "https://www.daraz.com.bd/x", "https://static-01.daraz.lk/p/a.jpg", "https://bd-live-21.slatic.net/a.jpg"):
        with pytest.raises(web.NotAllowed, match="Daraz was not visited"):
            web.get(url)
        assert web.image(url) is None
    for url in ("https://nittoz.com/x", "https://notdaraz.pk/x", *(["https://bbazar.com.bd/x"] if answer else [])):
        with web.turn(url):
            pass


@pytest.mark.parametrize("text", ['daraz = yes', 'daraz = "maybe"', 'daraz = true', '[robots]\ndaraz = "yes"'])
def test_answers_that_cannot_be_understood_open_no_site_and_are_named(text):
    robots.ANSWERS.write_text(text)
    with pytest.raises(robots.BadAnswers, match="robots.toml"):
        web.get("https://www.daraz.pk/kitchen/")


def _visit(folder):
    web.LOCKS, web.GAP_SECONDS = folder, 0.2
    with web.turn("https://www.shop.example/a"):
        return time.time()


def test_separate_processes_take_turns_on_one_site(tmp_path):
    with ProcessPoolExecutor(4) as pool:
        times = sorted(pool.map(_visit, [tmp_path] * 4))
    assert all(later - earlier >= 0.19 for earlier, later in zip(times, times[1:]))


@pytest.fixture
def shops(monkeypatch):
    """A web of its own: address -> (status, text), or the address it leads on to. Returns that web and the addresses visited."""
    pages, visited = {}, []

    def reply(request):
        visited.append(str(request.url))
        page = pages[str(request.url)]
        return httpx.Response(302, headers={"location": page}) if isinstance(page, str) else httpx.Response(page[0], text=page[1])

    monkeypatch.setattr(web, "GAP_SECONDS", 0)
    monkeypatch.setattr(web, "SLOW_SITES", {})
    monkeypatch.setattr(web.httpx, "Client", lambda client=httpx.Client: client(transport=httpx.MockTransport(reply)))
    return pages, visited


def test_a_redirect_leads_to_no_site_that_may_not_be_visited(shops):
    pages, visited = shops
    pages |= {"https://shop.example/a": "https://www.daraz.pk/a", "https://www.daraz.pk/a": (200, "welcome")}
    assert web.get("https://shop.example/a").url == "https://www.daraz.pk/a"
    visited.clear()
    robots.ANSWERS.write_text('daraz = "no"\n')
    with pytest.raises(web.NotAllowed):
        web.get("https://shop.example/a")
    assert visited == ["https://shop.example/a"] and web.image("https://shop.example/a") is None


def test_a_site_that_refuses_after_a_redirect_is_left_alone_under_both_names(shops):
    pages, visited = shops
    pages |= {"https://shop.example/a": "https://member.shop.example/a", "https://member.shop.example/a": (200, "/_____tmd_____/punish?x")}
    for _ in range(2):
        with pytest.raises(web.Blocked):
            web.get("https://shop.example/a")
    assert visited == ["https://shop.example/a", "https://member.shop.example/a"]


def test_a_redirect_in_a_circle_comes_to_an_end(shops):
    pages, visited = shops
    pages |= {"https://shop.example/a": "https://shop.example/a"}
    with pytest.raises(httpx.HTTPError):
        web.get("https://shop.example/a")
    assert len(visited) < 10


def test_photos_stop_when_their_shop_asks_for_fewer_visits_but_not_when_one_is_missing(shops):
    pages, visited = shops
    pages |= {"https://img.example/gone.jpg": (403, "AccessDenied"), "https://img.example/1.jpg": (429, "slow down"), "https://img.example/2.jpg": (200, "photo")}
    assert [web.image(f"https://img.example/{name}.jpg") for name in ("gone", "2", "1", "2")] == [None, b"photo", None, None]
    assert visited == [f"https://img.example/{name}.jpg" for name in ("gone", "2", "1")]


def _refused(folder):
    """One of several processes that ask at once. The site refuses each of them after a moment."""
    web.LOCKS, web.GAP_SECONDS, visits = folder, 0, []

    def reply(request):
        visits.append(1)
        time.sleep(0.2)
        return httpx.Response(429)

    with pytest.raises(web.Blocked):
        web.get("https://www.shop.example/a", visit=httpx.Client(transport=httpx.MockTransport(reply)))
    return len(visits)


def test_processes_that_wait_for_their_turn_hear_of_a_refusal(tmp_path):
    with ProcessPoolExecutor(3) as pool:
        assert sum(pool.map(_refused, [tmp_path] * 3)) == 1


def test_amazon_is_never_visited_whatever_the_rules_say(shops):
    pages, visited = shops
    pages |= {"https://shop.example/a.jpg": "https://m.media-amazon.com/images/a.jpg"}
    for url in ("https://www.amazon.in/dp/B0DY1RBSN2", "https://amazon.in/", "https://m.media-amazon.com/images/a.jpg"):
        with pytest.raises(web.NotAllowed, match="Amazon was not visited"):
            web.get(url)
    assert web.image("https://shop.example/a.jpg") is None and visited == ["https://shop.example/a.jpg"]


def test_a_cookie_set_by_a_redirect_is_kept_for_the_next_address(monkeypatch):
    """Some sites hand out a cookie and send the visitor back to the same page."""

    def reply(request):
        if "seen=1" in request.headers.get("cookie", ""):
            return httpx.Response(200, text="welcome")
        return httpx.Response(302, headers={"location": str(request.url), "set-cookie": "seen=1"})

    monkeypatch.setattr(web, "GAP_SECONDS", 0)
    monkeypatch.setattr(web.httpx, "Client", lambda client=httpx.Client: client(transport=httpx.MockTransport(reply)))
    assert web.get("https://shop.example/a").text == "welcome"
