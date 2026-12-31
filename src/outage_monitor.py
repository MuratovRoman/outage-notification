from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import requests

ON = "ON"
OFF_CONFIRMED = "OFF_CONFIRMED"
OFF_POSSIBLE = "OFF_POSSIBLE"
SLOT_COUNT = 48


class ScheduleError(RuntimeError):
    pass


@dataclass(frozen=True)
class DaySchedule:
    schedule_date: str
    slots: tuple[str, ...]

    def __post_init__(self) -> None:
        if len(self.slots) != SLOT_COUNT:
            raise ScheduleError(f"{self.schedule_date}: expected 48 slots")


def normalize_intervals(schedule_date: str, intervals: Iterable[dict]) -> DaySchedule:
    slots = [ON] * SLOT_COUNT
    for interval in intervals:
        start = time_to_slot(interval["start"])
        end = time_to_slot(interval["end"])
        state = interval["state"]
        if start >= end:
            raise ScheduleError(f"Invalid interval: {interval}")
        if state not in (OFF_CONFIRMED, OFF_POSSIBLE):
            raise ScheduleError(f"Invalid state: {state}")
        for index in range(start, end):
            if slots[index] != ON:
                raise ScheduleError(f"Overlapping intervals at slot {index}")
            slots[index] = state
    return DaySchedule(schedule_date, tuple(slots))


def time_to_slot(value: str) -> int:
    if value == "24:00":
        return 48
    hour_text, minute_text = value.split(":")
    hour = int(hour_text)
    minute = int(minute_text)
    if hour > 23 or minute not in (0, 30):
        raise ScheduleError(f"Invalid time: {value}")
    return hour * 2 + minute // 30


def slot_to_time(slot: int) -> str:
    if slot == 48:
        return "24:00"
    hour, half = divmod(slot, 2)
    return f"{hour:02d}:{'30' if half else '00'}"


def duration_text(slots: tuple[str, ...]) -> str:
    confirmed = sum(state == OFF_CONFIRMED for state in slots) * 30
    possible = sum(state == OFF_POSSIBLE for state in slots) * 30

    def format_duration(minutes: int) -> str:
        hours, rest = divmod(minutes, 60)
        if rest:
            return f"{hours} год {rest} хв" if hours else f"{rest} хв"
        return f"{hours} год" if hours else "0 хв"

    if confirmed and possible:
        return f"{format_duration(confirmed)} точно + до {format_duration(possible)} можливих"
    if confirmed:
        return f"{format_duration(confirmed)} точно"
    if possible:
        return f"до {format_duration(possible)} можливих"
    return "відключень немає"


def has_reportable_tomorrow(slots: tuple[str, ...]) -> bool:
    if len(slots) != SLOT_COUNT:
        return False
    if all(state == ON for state in slots):
        return True
    return OFF_CONFIRMED in slots


def merge_changes(before: tuple[str, ...] | None, after: tuple[str, ...]) -> list[tuple[int, int, str, str]]:
    if before is None:
        intervals: list[tuple[int, int, str, str]] = []
        index = 0
        while index < SLOT_COUNT:
            if after[index] == ON:
                index += 1
                continue
            start = index
            state = after[index]
            index += 1
            while index < SLOT_COUNT and after[index] == state:
                index += 1
            intervals.append((start, index, ON, state))
        return intervals

    intervals = []
    index = 0
    while index < SLOT_COUNT:
        if before[index] == after[index]:
            index += 1
            continue
        start = index
        old_state = before[index]
        new_state = after[index]
        index += 1
        while index < SLOT_COUNT:
            if before[index] == after[index]:
                break
            if before[index] == old_state and after[index] == new_state:
                index += 1
            else:
                break
        intervals.append((start, index, old_state, new_state))
    return intervals


def state_name(state: str) -> str:
    return {
        ON: "світло є",
        OFF_CONFIRMED: "точне відключення",
        OFF_POSSIBLE: "можливе відключення",
    }[state]


def format_duration(minutes: int) -> str:
    hours, rest = divmod(minutes, 60)
    if rest:
        return f"{hours} год {rest} хв" if hours else f"{rest} хв"
    return f"{hours} год" if hours else "0 хв"


def state_intervals(slots: tuple[str, ...], state: str) -> list[tuple[int, int]]:
    intervals = []
    index = 0
    while index < SLOT_COUNT:
        if slots[index] != state:
            index += 1
            continue
        start = index
        index += 1
        while index < SLOT_COUNT and slots[index] == state:
            index += 1
        intervals.append((start, index))
    return intervals


def format_intervals(intervals: list[tuple[int, int]]) -> str:
    return ", ".join(f"{slot_to_time(start)} – {slot_to_time(end)}" for start, end in intervals)


def build_caption(queue: str, schedule_date: str, slots: tuple[str, ...], before: tuple[str, ...] | None, is_tomorrow: bool) -> str:
    prefix = "Графік на завтра" if is_tomorrow else ("Перший графік на сьогодні" if before is None else "Зміна графіка")
    confirmed_intervals = state_intervals(slots, OFF_CONFIRMED)
    possible_intervals = state_intervals(slots, OFF_POSSIBLE)
    confirmed_minutes = sum(end - start for start, end in confirmed_intervals) * 30
    possible_minutes = sum(end - start for start, end in possible_intervals) * 30

    queue_label = queue[3:] if queue.upper().startswith("GPV") else queue
    lines = [prefix, f"Дата: {schedule_date}", f"Черга: {queue_label}"]

    if confirmed_intervals:
        lines.extend(["", "⚫️ Без світла:"])
        lines.extend(f"• {format_intervals([(start, end)])}" for start, end in confirmed_intervals)

    if possible_intervals:
        lines.extend(["", "🟡 Можливе відключення:"])
        lines.extend(f"• {format_intervals([(start, end)])}" for start, end in possible_intervals)

    if before is not None:
        before_confirmed = state_intervals(before, OFF_CONFIRMED)
        before_possible = state_intervals(before, OFF_POSSIBLE)
        if before_confirmed:
            lines.extend(["", f"Було: {format_intervals(before_confirmed)}"])
        elif before_possible:
            lines.extend(["", f"Було можливе: {format_intervals(before_possible)}"])
        else:
            lines.extend(["", "Було: відключень немає"])

    total_minutes = confirmed_minutes
    if possible_minutes:
        total_text = f"{format_duration(confirmed_minutes)} точно + до {format_duration(possible_minutes)} можливих"
    else:
        total_text = format_duration(confirmed_minutes)

    if before is not None:
        before_confirmed_minutes = sum(end - start for start, end in state_intervals(before, OFF_CONFIRMED)) * 30
        before_possible_minutes = sum(end - start for start, end in state_intervals(before, OFF_POSSIBLE)) * 30
        if before_confirmed_minutes:
            before_text = format_duration(before_confirmed_minutes)
            if before_possible_minutes:
                before_text = f"{before_text} точно + до {format_duration(before_possible_minutes)} можливих"
        elif before_possible_minutes:
            before_text = f"до {format_duration(before_possible_minutes)} можливих"
        else:
            before_text = "0 хв"
        lines.extend(["", f"Разом без світла: {total_text} (було {before_text})"])
    else:
        lines.extend(["", f"Разом без світла: {total_text}"])

    return "\n".join(lines)


def add_source_note(caption: str, source: str) -> str:
    if source == "fallback":
        return f"{caption}\n\nℹ️ Дані отримано з альтернативного джерела."
    return caption


def load_state(path: Path) -> dict:
    if not path.exists():
        return {"version": 1, "days": {}, "consecutive_failures": 0}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ScheduleError(f"Invalid state JSON: {exc}") from exc


def save_state(path: Path, state: dict) -> None:
    path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def record_fetch_failure(path: Path, message: str, dry_run: bool) -> None:
    state = load_state(path)
    state["consecutive_failures"] = state.get("consecutive_failures", 0) + 1
    state["last_fetch_error"] = message
    if not dry_run:
        save_state(path, state)


def send_telegram_photo(token: str, channel_id: str, text: str, image: bytes) -> None:
    response = requests.post(
        f"https://api.telegram.org/bot{token}/sendPhoto",
        data={"chat_id": channel_id, "caption": text},
        files={"photo": ("schedule.png", image, "image/png")},
        timeout=30,
    )
    if not response.ok:
        raise ScheduleError(f"Telegram HTTP {response.status_code}")
    payload = response.json()
    if not payload.get("ok"):
        raise ScheduleError(f"Telegram API error: {payload.get('description', 'unknown')}")


def main() -> None:
    parser = argparse.ArgumentParser(description="DTEK outage schedule monitor")
    parser.add_argument("--queue", default="GPV4.1")
    parser.add_argument("--state", type=Path, default=Path("schedule-state.json"))
    parser.add_argument("--notify", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--url", default="https://www.dtek-krem.com.ua/ua/shutdowns")
    args = parser.parse_args()

    try:
        try:
            try:
                from .site_scraper import fetch_payload
            except ImportError:
                from site_scraper import fetch_payload
            payload = fetch_payload(args.url, args.queue)
        except ImportError:
            raise ScheduleError("Missing site_scraper module")
        except Exception as exc:
            if hasattr(exc, "is_schedule_fetch_error"):
                record_fetch_failure(args.state, str(exc), args.dry_run)
            print(f"Schedule fetch error: {exc}")
            raise SystemExit(2) from None

        today_date = payload["today_date"]
        today = payload["today"]
        tomorrow_date = payload["tomorrow_date"]
        tomorrow = payload["tomorrow"]

        state = load_state(args.state)
        days = state.setdefault("days", {})

        today_before = tuple(days[today_date]["slots"]) if today_date in days else None
        tomorrow_before = (
            tuple(days[tomorrow_date]["slots"])
            if tomorrow_date is not None and tomorrow_date in days
            else None
        )

        notifications = []
        today_changes = merge_changes(today_before, today)
        if today_before is None or today_changes:
            notifications.append((
                add_source_note(
                    build_caption(args.queue, today_date, today, today_before, False),
                    payload.get("source", "official"),
                ),
                today_date,
                today_before,
                today,
            ))

        if tomorrow and tomorrow_date is not None and has_reportable_tomorrow(tomorrow):
            tomorrow_changes = merge_changes(tomorrow_before, tomorrow)
            if tomorrow_before is None or tomorrow_changes:
                notifications.append((
                    add_source_note(
                        build_caption(args.queue, tomorrow_date, tomorrow, tomorrow_before, True),
                        payload.get("source", "official"),
                    ),
                    tomorrow_date,
                    tomorrow_before,
                    tomorrow,
                ))

        if notifications:
            for caption, _, _, _ in notifications:
                print(caption)
        else:
            print("Зміни графіка відсутні")

        if args.notify:
            token = os.getenv("TELEGRAM_BOT_TOKEN")
            channel_id = os.getenv("TELEGRAM_CHANNEL_ID")
            if not token or not channel_id:
                print("Telegram channel environment variables missing")
                raise SystemExit(3)
            if notifications:
                try:
                    from .draw_ring import draw_ring
                except ImportError:
                    from draw_ring import draw_ring
                for caption, schedule_date, before, after in notifications:
                    image = draw_ring(args.queue, schedule_date, before, after)
                    send_telegram_photo(token, channel_id, caption, image)
            else:
                print("Telegram: сповіщення не надсилалось, змін немає")

        days[today_date] = {"slots": list(today)}
        if tomorrow and tomorrow_date is not None:
            days[tomorrow_date] = {"slots": list(tomorrow)}
        state["consecutive_failures"] = 0
        if not args.dry_run:
            save_state(args.state, state)
    except ScheduleError as exc:
        print(f"Schedule error: {exc}")
        raise SystemExit(2) from None


if __name__ == "__main__":
    main()
