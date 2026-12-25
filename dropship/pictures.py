"""Puts many product photos into one picture, so agents can judge products and matches by eye."""

import hashlib
import io
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from dropship import web
from dropship.files import replacing

TILE, LABEL, COLUMNS = 250, 62, 5
PHOTOS = Path("data/cache/photos")
UNREADABLE = (OSError, ValueError, SyntaxError, Image.DecompressionBombError)  # all that Pillow raises for a broken photo


def _photo(address: str | None) -> Image.Image | None:
    """A small copy of the photo at a web address or in a file. It is kept, so a photo is loaded from its shop once."""
    if not address:
        return None
    kept = PHOTOS / f"{hashlib.sha1(address.encode()).hexdigest()}.jpg"
    try:
        if not kept.exists():
            data = web.image(address) if "//" in address else Path(address).read_bytes()
            if not data:
                return None
            photo = Image.open(io.BytesIO(data)).convert("RGB")
            photo.thumbnail((TILE - 8, TILE - 8))
            with replacing(kept) as temporary:
                photo.save(temporary, quality=88)
        return Image.open(kept).convert("RGB")
    except UNREADABLE:
        return None


def contact_sheet(product: dict, listings: Iterable[dict], path: Path) -> Path:
    """The best seller first, in green, and the vendor listings after it."""
    return _draw([{**product, "vendor": "BEST SELLER"}, *listings], path, green=1)


def gallery(items: Iterable[dict], path: Path) -> Path:
    return _draw(list(items), path, green=0)


def _draw(items: list[dict], path: Path, green: int) -> Path:
    with ThreadPoolExecutor(6) as pool:
        photos = list(pool.map(lambda item: _photo(item.get("image")), items))
    rows = -(-len(items) // COLUMNS)
    sheet = Image.new("RGB", (COLUMNS * TILE, rows * (TILE + LABEL)), "white")
    draw, font = ImageDraw.Draw(sheet), ImageFont.load_default(13)
    for i, (item, photo) in enumerate(zip(items, photos, strict=True)):
        x, y = (i % COLUMNS) * TILE, (i // COLUMNS) * (TILE + LABEL)
        draw.rectangle((x, y, x + TILE - 1, y + LABEL), fill="#0B5" if i < green else "#222")
        title = item.get("title") or ""
        draw.text((x + 6, y + 4), f"{item.get('vendor', '')}  {item['id']}".strip(), fill="white", font=font)
        draw.text((x + 6, y + 22), title[:35], fill="white", font=font)
        draw.text((x + 6, y + 40), title[35:70], fill="white", font=font)
        if photo:
            sheet.paste(photo, (x + (TILE - photo.width) // 2, y + LABEL + (TILE - photo.height) // 2))
        else:
            draw.text((x + 80, y + LABEL + 115), "no picture", fill="#999", font=font)
    with replacing(path) as temporary:
        sheet.save(temporary, quality=85)
    return path
