import io
import json
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

from PIL import Image

from dropship import pictures
from dropship.files import save_json


def _save_often(path):
    for n in range(60):
        save_json(path, {"n": n, "text": "x" * 5000})
        json.loads(path.read_text())  # never half a file


def test_many_writers_of_one_file_do_not_disturb_each_other(tmp_path):
    path = tmp_path / "cache" / "one.json"
    with ProcessPoolExecutor(3) as processes, ThreadPoolExecutor(3) as threads:
        for job in [pool.submit(_save_often, path) for pool in (processes, threads) for _ in range(3)]:
            job.result()
    assert [p.name for p in path.parent.iterdir()] == ["one.json"]


def test_a_photo_is_loaded_from_its_shop_once(monkeypatch):
    photo = io.BytesIO()
    Image.new("RGB", (900, 600), "red").save(photo, "PNG")
    visits = []
    monkeypatch.setattr(pictures.web, "image", lambda url: visits.append(url) or (photo.getvalue() if "good" in url else b"<html>"))
    for _ in range(2):
        assert max(pictures._photo("https://shop/good.png").size) == pictures.TILE - 8
        assert pictures._photo("https://shop/broken.png") is None and pictures._photo(None) is None
    assert visits == ["https://shop/good.png", "https://shop/broken.png", "https://shop/broken.png"]
