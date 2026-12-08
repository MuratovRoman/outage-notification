from __future__ import annotations

import json
from datetime import date, timedelta

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright


DEFAULT_URL = "https://www.dtek-krem.com.ua/ua/shutdowns"


class ScheduleFetchError(RuntimeError):
    is_schedule_fetch_error = True


def fetch_payload(url: str, queue: str, today_date: str, timeout_ms: int = 30000) -> dict:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(locale="uk-UA", timezone_id="Europe/Kyiv")
        page = context.new_page()
        try:
            response = page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            if response is None:
                raise ScheduleFetchError("The schedule page did not return a response")
            if response.status >= 400:
                raise ScheduleFetchError(f"The schedule page returned HTTP {response.status}")
            page.wait_for_timeout(min(timeout_ms, 5000))
            html = page.content()
        except PlaywrightTimeoutError as exc:
            raise ScheduleFetchError("Timed out while loading the schedule page") from exc
        finally:
            browser.close()

    fact = extract_assignment(html, "fact")
    preset = extract_assignment(html, "preset")
    if fact is None or preset is None:
        if "Incapsula" in html or "_Incapsula_Resource" in html:
            raise ScheduleFetchError("DTEK returned a protection challenge")
        raise ScheduleFetchError("Could not find DisconSchedule fact/preset")

    fact_data = fact.get("data", {})
    today_epoch = str(fact.get("today", ""))
    today_row = fact_data.get(today_epoch)
    if today_row is None and len(fact_data) == 1:
        today_row = next(iter(fact_data.values()))
    if not isinstance(today_row, dict) or queue not in today_row:
        raise ScheduleFetchError(f"Could not find queue {queue}")

    today_intervals = hourly_statuses_to_intervals(today_row[queue])

    tomorrow_intervals: tuple[str, ...] | None = None
    try:
        tomorrow = date.fromisoformat(today_date) + timedelta(days=1)
        weekday = str(tomorrow.isoweekday())
        preset_row = preset.get("data", {}).get(queue, {}).get(weekday)
        if isinstance(preset_row, dict):
            tomorrow_intervals = hourly_statuses_to_intervals(preset_row)
    except ValueError:
        pass

    return {
        "today": today_intervals,
        "tomorrow": tomorrow_intervals or (),
    }


def extract_assignment(html: str, name: str) -> dict | None:
    marker = f"DisconSchedule.{name} ="
    start = html.find(marker)
    if start < 0:
        return None
    start += len(marker)
    while start < len(html) and html[start].isspace():
        start += 1
    try:
        payload, _ = json.JSONDecoder().raw_decode(html[start:])
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


def hourly_statuses_to_intervals(hour_statuses: dict) -> tuple[str, ...]:
    slots: list[str] = []
    for hour in range(1, 25):
        status = hour_statuses.get(str(hour))
        try:
            slots.extend(expand_status(status))
        except KeyError:
            raise ScheduleFetchError(f"Unsupported schedule status: {status!r}")
    return tuple(slots)


def expand_status(status: str) -> list[str]:
    return {
        "yes": ["ON", "ON"],
        "no": ["OFF_CONFIRMED", "OFF_CONFIRMED"],
        "first": ["OFF_CONFIRMED", "ON"],
        "second": ["ON", "OFF_CONFIRMED"],
        "maybe": ["OFF_POSSIBLE", "OFF_POSSIBLE"],
        "mfirst": ["OFF_POSSIBLE", "ON"],
        "msecond": ["ON", "OFF_POSSIBLE"],
    }[status]
