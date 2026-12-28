"""
KaijuDex additions: rarity tags, name boxes that fit the name, gold and wilted stats, the favorite heart and
different art for special events.
"""

import colorsys
import random
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

from PIL import Image, ImageChops, ImageDraw, ImageFont

if TYPE_CHECKING:
    from django.db.models.fields.files import ImageFieldFile

    from bd_models.models import Ball, Special

Color = tuple[int, int, int]

# size 15 * n makes every font pixel exactly n card pixels
PIXEL_FONT = str(Path(__file__).parent / "src" / "KaijuDex-Title.ttf")

# ===== Rarity =====

# highest rarity number for each tag, anything above is a common
RARITIES = [(0.1, "MYTHIC"), (2, "LEGENDARY"), (12, "EPIC"), (25, "RARE"), (38, "UNCOMMON")]

# light edge, edge, dark edge, inside, letters
TAG_COLORS: dict[str, tuple[Color, Color, Color, Color, Color]] = {
    "COMMON": ((226, 228, 234), (158, 162, 174), (98, 102, 116), (44, 46, 54), (236, 238, 244)),
    "UNCOMMON": ((176, 246, 150), (78, 200, 88), (34, 122, 62), (14, 50, 34), (204, 255, 184)),
    "RARE": ((156, 222, 255), (62, 148, 250), (32, 84, 190), (14, 34, 86), (196, 234, 255)),
    "EPIC": ((232, 178, 255), (172, 88, 246), (106, 44, 180), (46, 18, 86), (240, 208, 255)),
    "LEGENDARY": ((255, 248, 176), (255, 212, 48), (204, 134, 16), (88, 50, 8), (255, 240, 132)),
}
MYTHIC_INSIDE = (34, 20, 58)
TAG_CENTER = (714, 1018)  # on the bar between the art and the ability box


def get_rarity_name(rarity: float) -> str:
    for highest, name in RARITIES:
        if rarity <= highest:
            return name
    return "COMMON"


def rainbow(position: float, saturation: float, value: float = 1) -> Color:
    red, green, blue = colorsys.hsv_to_rgb(position * 0.86, saturation, value)
    return round(255 * red), round(255 * green), round(255 * blue)


@lru_cache
def make_rarity_tag(name: str) -> Image.Image:
    block, rows = 8, 9
    font = ImageFont.truetype(PIXEL_FONT, 15 * 4)
    text_width = font.getlength(name) - 4
    columns = -(-int(text_width + 56) // block)
    columns += columns % 2
    size = (columns * block, rows * block)
    image = Image.new("RGBA", size)
    draw = ImageDraw.Draw(image)

    def inside(x: int, y: int, layer: int) -> bool:
        side = min(x, columns - 1 - x) - layer
        edge = min(y, rows - 1 - y) - layer
        return side >= 0 and edge >= 0 and side + edge >= (1 if layer > 1 else 2)

    for y in range(rows):
        for x in range(columns):
            if not inside(x, y, 0):
                continue
            if not inside(x, y, 1):
                color = (0, 0, 0)
            elif name == "MYTHIC":
                if inside(x, y, 2):
                    color = MYTHIC_INSIDE
                elif y < 3:
                    color = rainbow(x / columns, 0.38)
                elif y < 6:
                    color = rainbow(x / columns, 0.62)
                else:
                    color = rainbow(x / columns, 0.8, 0.82)
            elif inside(x, y, 2):
                color = TAG_COLORS[name][3]
            else:
                color = TAG_COLORS[name][0 if y == 1 else 2 if y == rows - 2 else 1]
            draw.rectangle((x * block, y * block, (x + 1) * block - 1, (y + 1) * block - 1), fill=color)

    position = (round((size[0] - text_width) / 2), size[1] // 2 + 20)
    letters = (0, 0, 0) if name == "MYTHIC" else TAG_COLORS[name][4]
    draw.text(position, name, font=font, fill=letters, stroke_width=2, stroke_fill=(0, 0, 0), anchor="ls")
    if name == "MYTHIC":
        mask = Image.new("L", size)
        ImageDraw.Draw(mask).text(position, name, font=font, fill=255, anchor="ls")
        colors = Image.new("RGBA", size)
        colors_draw = ImageDraw.Draw(colors)
        for x in range(0, size[0], 4):
            colors_draw.rectangle((x, 0, x + 3, size[1]), fill=rainbow(x / size[0], 0.42))
        image.paste(colors, (0, 0), mask)
    return image


def draw_rarity_tag(image: Image.Image, rarity: float):
    tag = make_rarity_tag(get_rarity_name(rarity))
    image.alpha_composite(tag, (TAG_CENTER[0] - tag.width // 2, TAG_CENTER[1] - tag.height // 2))


# ===== Name box =====
#
# Backgrounds shared by many kaiju don't have a name box drawn at the top. Instead, a full length one is stored inside
# the art window, where the art hides it, and it is cut to the length of the name. Backgrounds without a stored box
# are left as they are.

ART_WINDOW = (34, 261, 1393, 992)
STORED_BOX = (136, 510, 1292, 748)
BOX_END = 1113  # right edge of the full length box
BOX_CAP = 170  # length of the rounded end, which is never cut
BOX_STEP = 17  # two background pixels, so the box stays on the pixel grid


def get_name_box(background: Image.Image) -> Image.Image | None:
    """Return the full length name box stored in a background, if there is one. Call this before pasting the art."""
    alpha = background.getchannel("A")
    box = background.crop(STORED_BOX)
    if box.getchannel("A").getbbox() is None:
        return None
    alpha.paste(0, STORED_BOX)
    if alpha.crop(ART_WINDOW).getbbox() is not None:
        return None  # the window isn't empty around it, so this is just a normal picture
    return box


def draw_name_box(image: Image.Image, box: Image.Image, name_end: float):
    """Draw the box at the top of the card, ending right after the name."""
    removed = max(0, int(BOX_END - name_end - 20) // BOX_STEP * BOX_STEP)
    cap_start = box.width - BOX_CAP
    fitted = Image.new("RGBA", box.size)
    fitted.paste(box.crop((0, 0, cap_start - removed, box.height)), (0, 0))
    fitted.paste(box.crop((cap_start, 0, box.width, box.height)), (cap_start - removed, 0))
    image.alpha_composite(fitted)


# ===== Stats =====

PERFECT_COLOR = (255, 208, 64, 255)
SPARKLE_COLOR = (255, 236, 140, 255)
SPARKLES = ((-172, -52, 2), (166, 44, 2), (150, -58, 1), (-150, 54, 1))
WILTED_COLOR = (12, 10, 12, 255)
WILTED_ASH = (178, 168, 150, 255)
WILTED_ASH_EDGE = (104, 94, 82, 255)


def is_perfect(bonus: int, maximum: int) -> bool:
    return maximum > 0 and bonus >= maximum


def is_worst(bonus: int, maximum: int) -> bool:
    return maximum > 0 and bonus <= -maximum


def draw_sparkles(draw: ImageDraw.ImageDraw, center: tuple[int, int]):
    block = 8
    for offset_x, offset_y, size in SPARKLES:
        x, y = center[0] + offset_x, center[1] + offset_y
        reach = size * block
        draw.rectangle((x - reach, y, x + reach + block - 1, y + block - 1), fill=SPARKLE_COLOR)
        draw.rectangle((x, y - reach, x + block - 1, y + reach + block - 1), fill=SPARKLE_COLOR)
        draw.rectangle((x, y, x + block - 1, y + block - 1), fill=(255, 255, 255, 255))


def grow(mask: Image.Image) -> Image.Image:
    """Make a shape one pixel bigger on every side."""
    result = mask
    for offset in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        result = ImageChops.lighter(result, ImageChops.offset(mask, *offset))
    return result


def draw_wilted_stat(image: Image.Image, center: tuple[int, int], value: int, max_width: int):
    """Draw a number in black, with its digits drooping and crumbling like a dead flower."""
    text = str(value)
    rng = random.Random(value)  # the same number always wilts the same way
    font = ImageFont.truetype(PIXEL_FONT, 15 * 2)  # drawn small, then enlarged
    height = -font.getbbox("0", anchor="ls")[1]
    canvas = Image.new("L", (round(font.getlength(text)) + 8 * len(text) + 24, height + 24))

    x = 12
    for i, digit in enumerate(text):
        width = round(font.getlength(digit))
        glyph = Image.new("L", (width, height))
        ImageDraw.Draw(glyph).text((0, height), digit, font=font, fill=255, anchor="ls")
        glyph = glyph.point(lambda p: 255 if p > 127 else 0)
        for _ in range(2):  # missing bits
            bit_x, bit_y = rng.randrange(width), rng.randrange(height)
            glyph.paste(0, (bit_x, bit_y, bit_x + rng.randint(1, 2), bit_y + 1))
        lean = (1, -1)[i % 2] * rng.uniform(1.5, 3)
        sag = rng.randint(0, 3)
        for row in range(height):  # the top of the digit hangs to the side
            shift = round(lean * (1 - row / height) ** 1.7)
            strip = glyph.crop((0, row, width, row + 1))
            canvas.paste(255, (x + shift, 11 + sag + row), strip)
        x += width + 5
    for _ in range(len(text) + 1):  # crumbs on the ground
        crumb = rng.randrange(12, x)
        canvas.paste(255, (crumb, height + 15, crumb + rng.randint(1, 2), height + 16))

    # dead ash behind the digits, so they can be read on dark boxes
    ash = grow(grow(canvas))
    ash_edge = grow(ash)
    bounds = ash_edge.getbbox()
    if bounds is None:
        return
    scale = max(1, min(4, max_width // (bounds[2] - bounds[0])))
    size = ((bounds[2] - bounds[0]) * scale, (bounds[3] - bounds[1]) * scale)
    position = (center[0] - size[0] // 2, center[1] - size[1] // 2)
    for layer, color in ((ash_edge, WILTED_ASH_EDGE), (ash, WILTED_ASH), (canvas, WILTED_COLOR)):
        image.paste(color, position, layer.crop(bounds).resize(size, Image.Resampling.NEAREST))


# ===== ID and favorite heart =====

ID_RIGHT = 1376
ID_BOTTOM = 1934
HEART = (".##.##.", "#o##r##", "#orrrd#", "#rrrrd#", ".#rrd#.", "..#d#..", "...#...")
HEART_COLORS = {"#": (122, 10, 36), "o": (255, 190, 200), "r": (244, 52, 84), "d": (176, 20, 58)}


def draw_id(image: Image.Image, text: str, favorite: bool, color: tuple[int, ...], left: float):
    """Draw the ID in the bottom right corner, without ever reaching the credits, which end at `left`."""
    draw = ImageDraw.Draw(image)
    for pixel in (4, 3, 2):
        font = ImageFont.truetype(PIXEL_FONT, 15 * pixel)
        block = pixel + 2
        id_left = round(ID_RIGHT - font.getlength(text))
        heart_left = id_left - (len(HEART[0]) + 2) * block
        if (heart_left if favorite else id_left) >= left + 20:
            break
    else:
        return
    draw.text((ID_RIGHT, ID_BOTTOM), text, font=font, fill=color, anchor="rs")
    if favorite:
        top = ID_BOTTOM + font.getbbox("0", anchor="ls")[1] // 2 - len(HEART) * block // 2
        for y, row in enumerate(HEART):
            for x, key in enumerate(row):
                if key != ".":
                    corner = (heart_left + x * block, top + y * block)
                    draw.rectangle((*corner, corner[0] + block - 1, corner[1] + block - 1), fill=HEART_COLORS[key])


# ===== Art for special events =====


def get_special_art(ball: "Ball", special: "Special | None", *, spawn: bool = False) -> "ImageFieldFile | None":
    """
    Find the art of a kaiju made for a special event. It's a variant of that kaiju named after the event for the card
    ("Shiny"), or after the event followed by "Spawn" for the picture sent when it spawns ("Shiny Spawn").
    """
    from bd_models.models import variants

    if special is None:
        return None
    name = f"{special.name} spawn" if spawn else special.name
    for variant in variants.values():
        if variant.base_ball_id != ball.pk or variant.name.strip().lower() != name.strip().lower():
            continue
        art = variant.collection_card
        if art and art.storage.exists(art.name):
            return art
    return None
