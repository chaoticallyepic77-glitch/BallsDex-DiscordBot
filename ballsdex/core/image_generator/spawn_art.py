"""
KaijuDex addition: makes spawns load faster. The uploaded files never change.

Big pictures are sent as a smaller copy. Animated ones are sent as a picture of their first frame, and the
spawn message switches to the animation later on.
"""

import logging
from dataclasses import dataclass
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps

log = logging.getLogger("ballsdex.core.image_generator.spawn_art")

MAX_SIDE = 1280  # bigger than Discord shows a picture in chat
SMALL_ENOUGH = 200 * 1024  # files under this many bytes are sent as they are
ANIMATION_DELAY = 30  # seconds before a spawn switches from the picture to the animation


@dataclass
class SpawnFile:
    """What to send for a spawn picture. `animated` is set if `file` is only the first frame of an animation."""

    file: str | BytesIO
    extension: str
    animated: bool = False


@lru_cache(maxsize=128)
def shrink(path: str, modified: int) -> tuple[bytes | None, bool]:
    """
    Return a small WebP copy of the picture (`None` if the original is better), and if the original is animated.

    `modified` is only there so a replaced file is not mistaken for the old one.
    """
    size = Path(path).stat().st_size
    with Image.open(path) as image:
        animated = getattr(image, "is_animated", False)
        if not animated and size <= SMALL_ENOUGH:
            return None, False
        if animated:
            # skip blank frames, for animations that start with a fade in
            for frame in range(min(image.n_frames, 30)):
                image.seek(frame)
                if any(low != high for low, high in image.convert("RGBA").getextrema()):
                    break
            else:
                image.seek(0)
        has_alpha = image.has_transparency_data
        picture = ImageOps.exif_transpose(image).convert("RGBA" if has_alpha else "RGB")
    picture.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
    buffer = BytesIO()
    picture.save(buffer, format="WEBP", quality=88, method=4)
    data = buffer.getvalue()
    return (data if animated or len(data) < size else None), animated


def get_spawn_file(path: str) -> SpawnFile:
    """Return what to send for a spawn picture. This blocks, run it in a thread."""
    try:
        data, animated = shrink(path, Path(path).stat().st_mtime_ns)
        if data:
            return SpawnFile(BytesIO(data), "webp", animated)
    except Exception:
        log.exception("Could not shrink the spawn picture %s, sending the original.", path)
    return SpawnFile(path, path.rsplit(".", 1)[-1])
