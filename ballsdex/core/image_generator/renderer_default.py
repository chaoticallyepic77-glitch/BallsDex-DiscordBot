import os
import textwrap
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageStat

from settings.models import settings

from . import kaijudex

if TYPE_CHECKING:
    from django.db.models.fields.files import ImageFieldFile

    from bd_models.models import BallInstance


SOURCES_PATH = Path(os.path.dirname(os.path.abspath(__file__)), "./src")

CARD_SIZE = (1428, 2000)
COLLECTION_CARD_CORNERS = ((34, 261), (1393, 992))
BALL_HEALTH = (84, 190, 255, 255)  # KaijuDex: blue
BALL_ATTACK = (255, 90, 90, 255)  # KaijuDex: red
artwork_size = [b - a for a, b in zip(*COLLECTION_CARD_CORNERS)]

GROUP_ICON_SIZE = 100
GROUP_ICON_MARGIN = 30

# ===== TIP =====
#
# If you want to quickly test the image generation, there is a CLI tool to quickly generate
# test images locally, without the bot or the admin panel running:
#
# With Docker: "docker compose run admin-panel django-admin preview > image.png"
# Without: "DJANGO_SETTINGS_MODULE=admin_panel.settings python3 -m django preview"
#
# This will either create a file named "image.png" or directly display it using your system's
# image viewer. There are options available to specify the ball or the special background,
# use the "--help" flag to view all options.

# KaijuDex: the title is a pixel font where size 15 * n makes every font pixel exactly n card pixels.
# Only those sizes are used, so the name stays crisp whatever size it ends up at.
TITLE_FONTS = [ImageFont.truetype(str(SOURCES_PATH / "KaijuDex-Title.ttf"), 15 * n) for n in range(11, 3, -1)]
TITLE_LEFT = 50
TITLE_CENTER = 117  # vertical middle of the name box
TITLE_RIGHT = 1085  # every card's name box ends here, with art in the top right corner

HEALTH_CENTER = (454, 1744)  # middle of the health box
ATTACK_CENTER = (990, 1744)  # middle of the attack box
STATS_WIDTH = 320  # widest a number can be inside its box

ABILITY_CENTER = 714  # horizontal middle of the ability box
ABILITY_NAME_WIDTH = 1260  # widest the ability name can be inside the ability box
ABILITY_MIDDLE = 1358  # vertical middle of the ability box, where the background symbols are
DESCRIPTION_BOTTOM = 1632  # lowest point the description can reach inside the ability box
capacity_name_font = ImageFont.truetype(str(SOURCES_PATH / "KaijuDex-AbilityName.ttf"), 110)
capacity_description_font = ImageFont.truetype(str(SOURCES_PATH / "KaijuDex-AbilityDescription.ttf"), 75)
stats_font = ImageFont.truetype(str(SOURCES_PATH / "KaijuDex-Title.ttf"), 15 * 8)  # same pixel font as the title
credits_font = ImageFont.truetype(str(SOURCES_PATH / "KaijuDex-Credits.ttf"), 40)

CREDITS_REGION = (30, 1875, 800, 1955)  # where the credits are written


def fit_title(text: str, right: int) -> ImageFont.FreeTypeFont:
    """Return the biggest title font that keeps the name inside its box."""
    for font in TITLE_FONTS:
        if TITLE_LEFT + font.getlength(text) <= right:
            return font
    return TITLE_FONTS[-1]


def draw_stat(draw: ImageDraw.ImageDraw, center: tuple[int, int], value: int, color: tuple[int, int, int, int]):
    """Draw a number in the middle of its box, shrinking it only if it has more than 5 digits."""
    text = str(value)
    for pixel in range(8, 3, -1):
        font = stats_font.font_variant(size=15 * pixel)
        width = font.getlength(text) - pixel  # the last digit ends with a one pixel gap
        if width <= STATS_WIDTH:
            break
    height = -font.getbbox("0", anchor="ls")[1]
    draw.text(
        (round(center[0] - width / 2), round(center[1] + height / 2)),
        text,
        font=font,
        fill=color,
        stroke_width=1,
        stroke_fill=(0, 0, 0, 255),
        anchor="ls",
    )


def wrap_evenly(text: str, width: int) -> list[str]:
    """Wrap text on as few lines as possible, with the lines as even as possible since they are centered."""
    lines = textwrap.wrap(text, width)
    longest_word = max(map(len, text.split()), default=0)
    while width > max(10, longest_word):
        width -= 1
        narrower = textwrap.wrap(text, width)
        if len(narrower) != len(lines):
            break
        lines = narrower
    return lines


def fit_ability_name(lines: list[str]) -> ImageFont.FreeTypeFont:
    """Return the biggest font that keeps every line of the ability name inside the ability box."""
    font = capacity_name_font
    for size in range(110, 38, -2):
        font = capacity_name_font.font_variant(size=size)
        if max(map(font.getlength, lines), default=0) <= ABILITY_NAME_WIDTH:
            break
    return font


def fit_description(text: str, top: int) -> tuple[list[str], ImageFont.FreeTypeFont, int]:
    """Wrap the description, shrinking it only when it would run out of the ability box."""
    for size in range(75, 38, -2):
        spacing = round(80 * size / 75)
        lines = [line for part in text.splitlines() for line in wrap_evenly(part, 32 * 75 // size)]
        if top + spacing * len(lines) <= DESCRIPTION_BOTTOM:
            break
    return lines, capacity_description_font.font_variant(size=size), spacing


def open_image(image_file: "ImageFieldFile") -> Image.Image:
    """
    Load an image from a model's file field as RGBA, releasing the underlying file descriptor.

    Pillow only takes ownership of the file (and closes it once the image is loaded) when it is
    given a path. Handing it the field file directly makes Pillow treat it as a borrowed file
    object, and the descriptor stays open on the model instance instead. Balls, regimes,
    economies and specials are kept in caches living for the whole lifetime of the bot, so those
    descriptors would never be released, eventually exhausting the process' limit.
    """
    return Image.open(image_file.path).convert("RGBA")


def get_credit_color(image: Image.Image, region: tuple) -> tuple:
    brightness = ImageStat.Stat(image.crop(region).convert("L")).mean[0]
    return (0, 0, 0, 255) if brightness > 100 else (255, 255, 255, 255)


def get_artwork(ball_instance: "BallInstance") -> "ImageFieldFile":
    """Return the art for the card, using the one made for its special event if there is one."""
    if not ball_instance.cached_variant:
        if art := kaijudex.get_special_art(ball_instance.countryball, ball_instance.specialcard):
            return art
    return ball_instance.collection_card


def draw_card_blackscreen(ball_instance: "BallInstance") -> tuple[Image.Image, dict[str, Any]]:
    image = Image.new(mode="RGB", size=(200, 200))
    return image, {"format": "webp"}


def draw_card_fullart(ball_instance: "BallInstance") -> tuple[Image.Image, dict[str, Any]]:
    ball = ball_instance.countryball

    artwork = open_image(get_artwork(ball_instance))
    image = ImageOps.fit(artwork, CARD_SIZE)
    artwork.close()
    cache_key = f"variant-{ball_instance.cached_variant.pk}" if ball_instance.cached_variant else ball.country
    return put_card_info(ball_instance, image, cache_key)


def draw_card_default(ball_instance: "BallInstance") -> tuple[Image.Image, dict[str, Any]]:
    ball = ball_instance.countryball
    cache_key = ball.cached_regime.name

    if special_image := ball_instance.special_card:
        image = open_image(special_image)
        cache_key = getattr(ball_instance.specialcard, "name", cache_key)
    else:
        image = open_image(ball.cached_regime.background)

    name_box = kaijudex.get_name_box(image)

    artwork = open_image(get_artwork(ball_instance))
    image.paste(ImageOps.fit(artwork, artwork_size), COLLECTION_CARD_CORNERS[0])  # pyright: ignore[reportArgumentType]
    artwork.close()

    if name_box:
        title = ball.short_name or ball.country
        kaijudex.draw_name_box(image, name_box, TITLE_LEFT + fit_title(title, TITLE_RIGHT).getlength(title))

    return put_card_info(ball_instance, image, cache_key)


def put_card_info(
    ball_instance: "BallInstance", image: Image.Image, cache_key: str
) -> tuple[Image.Image, dict[str, Any]]:
    ball = ball_instance.countryball

    ball_credits = ball.credits

    special_credits = ""
    if ball_instance.specialcard and ball_instance.specialcard.credits:
        special_credits += f" • Special Author: {ball_instance.specialcard.credits}"
    if ball_instance.cached_variant and ball_instance.cached_variant.credits:
        special_credits += f" • Variant Author: {ball_instance.cached_variant.credits}"

    economy_icon = open_image(ball.cached_economy.icon) if ball.cached_economy else None

    draw = ImageDraw.Draw(image)

    title = ball.short_name or ball.country
    title_font = fit_title(title, TITLE_RIGHT)
    title_height = -title_font.getbbox("H", anchor="ls")[1]
    draw.text(
        (TITLE_LEFT, TITLE_CENTER + title_height // 2),
        title,
        font=title_font,
        stroke_width=2,
        stroke_fill=(0, 0, 0, 255),
        anchor="ls",
    )

    cap_name = wrap_evenly(ball.capacity_name, 26)
    cap_name_font = fit_ability_name(cap_name)
    cap_name_top = 1050 + round(capacity_name_font.size - cap_name_font.size) // 2

    for i, line in enumerate(cap_name):
        draw.text(
            (ABILITY_CENTER, cap_name_top + 100 * i),
            line,
            font=cap_name_font,
            fill=(230, 230, 230, 255),
            stroke_width=2,
            stroke_fill=(0, 0, 0, 255),
            anchor="ma",
        )

    description_top = 1100 + 100 * len(cap_name)
    description_lines, description_font, description_spacing = fit_description(
        ball.capacity_description, description_top
    )
    if description_lines:
        # center the lines on the middle of the box, but never over the ability name
        _, letter_top, _, letter_bottom = description_font.getbbox("H")
        text_height = description_spacing * (len(description_lines) - 1) + letter_bottom - letter_top
        centered_top = ABILITY_MIDDLE - text_height // 2 - letter_top
        description_top = max(description_top, centered_top)

    for i, line in enumerate(description_lines):
        draw.text(
            (ABILITY_CENTER, description_top + description_spacing * i),
            line,
            font=description_font,
            stroke_width=1,
            stroke_fill=(0, 0, 0, 255),
            anchor="ma",
        )

    kaijudex.draw_rarity_tag(image, ball.rarity)

    bonuses = (
        (ball_instance.health_bonus, settings.max_health_bonus),
        (ball_instance.attack_bonus, settings.max_attack_bonus),
    )
    stats = ((HEALTH_CENTER, ball_instance.health, BALL_HEALTH), (ATTACK_CENTER, ball_instance.attack, BALL_ATTACK))
    all_perfect = all(kaijudex.is_perfect(*bonus) for bonus in bonuses)
    all_worst = all(kaijudex.is_worst(*bonus) for bonus in bonuses)
    for (center, value, color), bonus in zip(stats, bonuses):
        if all_worst:
            kaijudex.draw_wilted_stat(image, center, value, STATS_WIDTH)
        else:
            draw_stat(draw, center, value, kaijudex.PERFECT_COLOR if kaijudex.is_perfect(*bonus) else color)
        if all_perfect:
            kaijudex.draw_sparkles(draw, center)
    if settings.show_rarity:
        draw.text((1200, 50), str(ball.rarity), font=stats_font, stroke_width=2, stroke_fill=(0, 0, 0, 255))
    # look only at the spot the credits are written on, every time, so new backgrounds always get the right color
    credits_color = get_credit_color(image, CREDITS_REGION)
    draw.text(
        (30, 1870),
        # Modifying the line below is breaking the licence as you are removing credits
        # If you don't want to receive a DMCA, just don't
        credits_text := f"Created by El Laggron{special_credits}\nArtwork author: {ball_credits}",
        font=credits_font,
        fill=credits_color,
        stroke_width=0,
        stroke_fill=(255, 255, 255, 255),
    )

    if ball_instance.pk:
        credits_right = draw.textbbox((30, 1870), credits_text, font=credits_font)[2]
        kaijudex.draw_id(image, f"#{ball_instance.pk:0X}", ball_instance.favorite, credits_color, credits_right)

    groups_with_icon = (group for group in ball.cached_groups if group.icon)
    for i, group in enumerate(groups_with_icon):
        icon = open_image(group.icon)
        group_icon = ImageOps.fit(icon, (GROUP_ICON_SIZE, GROUP_ICON_SIZE))
        icon.close()

        upper_left_y = COLLECTION_CARD_CORNERS[1][1] - GROUP_ICON_SIZE // 2
        upper_left_x = COLLECTION_CARD_CORNERS[1][0] - (
            GROUP_ICON_MARGIN // 2 + (i + 1) * GROUP_ICON_SIZE + i * GROUP_ICON_MARGIN
        )

        image.paste(group_icon, (upper_left_x, upper_left_y), mask=group_icon)

    if economy_icon:
        economy_icon = ImageOps.fit(economy_icon, (192, 192))
        image.paste(economy_icon, (1200, 30), mask=economy_icon)
        economy_icon.close()

    # method 2 saves 2 to 3 times faster than the default of 4, for files about 5% bigger
    return image, {"format": "WEBP", "method": 2}
