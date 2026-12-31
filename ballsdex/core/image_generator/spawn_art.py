"""KaijuDex addition: sends a smaller copy of big spawn pictures so they load faster. The uploaded files never change."""

import logging
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps

log = logging.getLogger("ballsdex.core.image_generator.spawn_art")

MAX_SIDE = 1280  # bigger than Discord shows a picture in chat
SMALL_ENOUGH = 200 * 1024  # files under this many bytes are sent as they are


@lru_cache(maxsize=128)
def shrink(path: str, modified: int) -> bytes | None:
    """
    Return a small WebP copy of the picture, or `None` if the original is better.

    `modified` is only there so a replaced file is not mistaken for the old one.
    """
    with Image.open(path) as image:
        if getattr(image, "is_animated", False):
            return None
        image = ImageOps.exif_transpose(image)
        has_alpha = image.has_transparency_data
        image = image.convert("RGBA" if has_alpha else "RGB")
        image.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
        buffer = BytesIO()
        image.save(buffer, format="WEBP", quality=88, method=4)
    data = buffer.getvalue()
    return data if len(data) < Path(path).stat().st_size else None


def get_spawn_file(path: str) -> tuple[str | BytesIO, str]:
    """Return what to send for a spawn picture, and its file extension. This blocks, run it in a thread."""
    extension = path.rsplit(".", 1)[-1]
    try:
        stat = Path(path).stat()
        if stat.st_size > SMALL_ENOUGH and (data := shrink(path, stat.st_mtime_ns)):
            return BytesIO(data), "webp"
    except Exception:
        log.exception("Could not shrink the spawn picture %s, sending the original.", path)
    return path, extension
