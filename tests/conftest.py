import httpx
import pytest

from dropship import pictures, platforms, robots, suppliers, trends, web

ALLOWED = 'daraz = "yes"\nbbazar = "yes"\n'


@pytest.fixture(autouse=True)
def own_files(tmp_path, monkeypatch):
    """Tests keep their turns, refusals, saved lists, photos, register and the owner's answers to themselves."""
    answers = tmp_path / "robots.toml"
    answers.write_text(ALLOWED)
    monkeypatch.setattr(web, "LOCKS", tmp_path / "locks")
    monkeypatch.setattr(suppliers, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(trends, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(pictures, "PHOTOS", tmp_path / "photos")
    monkeypatch.setattr(platforms, "REGISTER", tmp_path / "platforms.json")
    monkeypatch.setattr(robots, "ANSWERS", answers)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """No test reaches a real site, whatever else goes wrong in it."""
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", lambda _, request: pytest.fail(f"a test asked for {request.url}"))
