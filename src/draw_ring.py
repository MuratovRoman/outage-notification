from __future__ import annotations

from io import BytesIO
import math

from PIL import Image, ImageDraw, ImageFont


ON = "ON"
OFF_CONFIRMED = "OFF_CONFIRMED"
OFF_POSSIBLE = "OFF_POSSIBLE"


def format_ring_minutes(minutes: int) -> str:
    hours, rest = divmod(minutes, 60)
    if rest:
        return f"{hours} год {rest} хв" if hours else f"{rest} хв"
    return f"{hours} год" if hours else "0 хв"


def draw_ring(queue: str, schedule_date: str, before: tuple[str, ...] | None, after: tuple[str, ...]) -> bytes:
    size = 800
    center = size // 2
    outer = 330
    inner = 210
    image = Image.new("RGB", (size, size), "#F7F5F0")
    draw = ImageDraw.Draw(image)
    old = before or (ON,) * 48

    for index, (old_state, new_state) in enumerate(zip(old, after)):
        start_angle = -90 + index * 7.5
        if old_state == new_state:
            color = {
                ON: "#77A86B",
                OFF_CONFIRMED: "#9E3A42",
                OFF_POSSIBLE: "#F1C75B",
            }[new_state]
        elif new_state == OFF_CONFIRMED:
            color = "#D86A70"
        elif old_state == OFF_CONFIRMED:
            color = "#71A45F"
        elif new_state == OFF_POSSIBLE:
            color = "#F1C75B"
        else:
            color = "#71A45F"

        draw.pieslice(
            (center - outer, center - outer, center + outer, center + outer),
            start=start_angle,
            end=start_angle + 7.5,
            fill=color,
            outline="#F7F5F0",
            width=2,
        )

    draw.ellipse(
        (center - inner, center - inner, center + inner, center + inner),
        fill="#F7F5F0",
        outline="#D8D4CA",
        width=4,
    )

    for hour in (0, 6, 12, 18):
        angle = math.radians(-90 + hour * 15)
        radius = outer + 28
        x = center + radius * math.cos(angle)
        y = center + radius * math.sin(angle)
        draw.text((x, y), f"{hour:02d}", fill="#403F3A", font=_font(22), anchor="mm")

    before_confirmed = sum(state == OFF_CONFIRMED for state in old) * 30
    before_possible = sum(state == OFF_POSSIBLE for state in old) * 30
    after_confirmed = sum(state == OFF_CONFIRMED for state in after) * 30
    after_possible = sum(state == OFF_POSSIBLE for state in after) * 30
    before_text = format_ring_minutes(before_confirmed + before_possible)
    after_text = format_ring_minutes(after_confirmed + after_possible)

    draw.text((center, center - 82), schedule_date, fill="#403F3A", font=_font(34), anchor="mm")
    draw.text((center, center - 34), f"Черга {queue}", fill="#403F3A", font=_font(26), anchor="mm")
    draw.text((center, center + 24), f"{before_text} → {after_text}", fill="#403F3A", font=_font(34), anchor="mm")

    output = BytesIO()
    image.save(output, format="PNG", optimize=True)
    return output.getvalue()


def _font(size: int) -> ImageFont.ImageFont:
    candidates = (
        "C:/Windows/Fonts/segoeui.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    )
    for candidate in candidates:
        try:
            return ImageFont.truetype(candidate, size=size)
        except OSError:
            continue
    return ImageFont.load_default()
