from __future__ import annotations

from io import BytesIO
import math

from PIL import Image, ImageDraw, ImageFont


ON = "ON"
OFF_CONFIRMED = "OFF_CONFIRMED"
OFF_POSSIBLE = "OFF_POSSIBLE"
HOUR_COUNT = 24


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

    def slot_color(old_state: str, new_state: str) -> str:
        if old_state == new_state:
            return {
                ON: "#77A86B",
                OFF_CONFIRMED: "#9E3A42",
                OFF_POSSIBLE: "#F1C75B",
            }[new_state]
        if new_state == OFF_CONFIRMED:
            return "#D86A70"
        if old_state == OFF_CONFIRMED:
            return "#71A45F"
        if new_state == OFF_POSSIBLE:
            return "#F1C75B"
        return "#71A45F"

    for hour in range(HOUR_COUNT):
        sector_start = -90 + hour * 15
        for half in range(2):
            slot_index = hour * 2 + half
            draw.pieslice(
                (center - outer, center - outer, center + outer, center + outer),
                start=sector_start + half * 7.5,
                end=sector_start + (half + 1) * 7.5,
                fill=slot_color(old[slot_index], after[slot_index]),
            )

        hour_angle = math.radians(sector_start + 7.5)
        label_radius = (outer + inner) / 2
        label_x = center + label_radius * math.cos(hour_angle)
        label_y = center + label_radius * math.sin(hour_angle)
        draw.text(
            (label_x, label_y),
            f"{hour:02d}",
            fill="#403F3A",
            font=_font(18),
            anchor="mm",
            stroke_width=2,
            stroke_fill="#F7F5F0",
        )

    for hour in range(HOUR_COUNT):
        angle = math.radians(-90 + hour * 15)
        inner_x = center + inner * math.cos(angle)
        inner_y = center + inner * math.sin(angle)
        outer_x = center + outer * math.cos(angle)
        outer_y = center + outer * math.sin(angle)
        draw.line((inner_x, inner_y, outer_x, outer_y), fill="#F7F5F0", width=3)

    draw.ellipse(
        (center - inner, center - inner, center + inner, center + inner),
        fill="#F7F5F0",
        outline="#D8D4CA",
        width=4,
    )

    before_confirmed = sum(state == OFF_CONFIRMED for state in old) * 30
    before_possible = sum(state == OFF_POSSIBLE for state in old) * 30
    after_confirmed = sum(state == OFF_CONFIRMED for state in after) * 30
    after_possible = sum(state == OFF_POSSIBLE for state in after) * 30
    before_text = format_ring_minutes(before_confirmed + before_possible)
    after_text = format_ring_minutes(after_confirmed + after_possible)

    draw.text((center, center - 82), schedule_date, fill="#403F3A", font=_font(34), anchor="mm")
    queue_label = queue[3:] if queue.upper().startswith("GPV") else queue
    draw.text((center, center - 34), f"Черга {queue_label}", fill="#403F3A", font=_font(26), anchor="mm")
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
