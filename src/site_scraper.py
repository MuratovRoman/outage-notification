from __future__ import annotations

import json
from datetime import datetime, timezone
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright


DEFAULT_URL = "https://www.dtek-krem.com.ua/ua/shutdowns"


class ScheduleFetchError(RuntimeError):
    is_schedule_fetch_error = True


def fetch_payload(url: str, queue: str, timeout_ms: int = 30000) -> dict:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(locale="uk-UA", timezone_id="Europe/Kyiv")
        page = context.new_page()
        try:
            response = page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            if response is None:
                raise ScheduleFetchError("The schedule page did not return a response")
            if response.status >= 400:
                html = page.content()
                raise ScheduleFetchError(
                    f"The schedule page returned HTTP {response.status} "
                    f"({response_diagnostics(response.status, response.url, response.headers, html)})"
                )
            page.wait_for_timeout(min(timeout_ms, 5000))
            html = page.content()
        except PlaywrightTimeoutError as exc:
            raise ScheduleFetchError("Timed out while loading the schedule page") from exc
        finally:
            browser.close()

    fact = extract_assignment(html, "fact")
    if fact is None:
        diagnostics = response_diagnostics(response.status, response.url, response.headers, html)
        if "incapsula" in html.lower() or "_incapsula_resource" in html.lower():
            raise ScheduleFetchError(f"DTEK returned a protection challenge ({diagnostics})")
        raise ScheduleFetchError(f"Could not find DisconSchedule fact ({diagnostics})")

    fact_data = fact.get("data", {})
    today_epoch = str(fact.get("today", ""))
    today_row = fact_data.get(today_epoch)
    if today_row is None and len(fact_data) == 1:
        today_epoch, today_row = next(iter(fact_data.items()))
    if not isinstance(today_row, dict) or queue not in today_row:
        raise ScheduleFetchError(f"Could not find queue {queue}")

    today_date = fact_epoch_date(today_epoch)
    today_intervals = hourly_statuses_to_intervals(today_row[queue])

    tomorrow_date = None
    tomorrow_intervals: tuple[str, ...] = ()
    tomorrow_entry = find_next_fact_entry(fact_data, today_epoch)
    if tomorrow_entry is not None:
        tomorrow_epoch, fact_tomorrow_row = tomorrow_entry
        if queue in fact_tomorrow_row:
            tomorrow_date = fact_epoch_date(tomorrow_epoch)
            tomorrow_intervals = hourly_statuses_to_intervals(fact_tomorrow_row[queue])

    return {
        "today_date": today_date,
        "today": today_intervals,
        "tomorrow_date": tomorrow_date,
        "tomorrow": tomorrow_intervals,
    }


def response_diagnostics(status: int, url: str, headers: dict[str, str], html: str) -> str:
    parsed_url = urlsplit(url)
    markers = (
        ("Incapsula", "incapsula"),
        ("_Incapsula_Resource", "_incapsula_resource"),
        ("Cloudflare", "cloudflare"),
        ("Access Denied", "access denied"),
        ("Request unsuccessful", "request unsuccessful"),
    )
    found_markers = [label for label, marker in markers if marker in html.lower()]
    content_type = headers.get("content-type", "unknown")
    server = headers.get("server", "unknown")
    marker_text = ", ".join(found_markers) if found_markers else "none"
    return (
        f"status={status}, host={parsed_url.hostname or 'unknown'}, "
        f"path={parsed_url.path or '/'}, content-type={content_type}, "
        f"server={server}, body-size={len(html)}, markers={marker_text}"
    )


def fact_epoch_date(epoch: str) -> str:
    try:
        timestamp = int(epoch)
        instant = datetime.fromtimestamp(timestamp, timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError) as exc:
        raise ScheduleFetchError(f"Invalid DTEK fact timestamp: {epoch!r}") from exc

    return instant.astimezone(ZoneInfo("Europe/Kyiv")).date().isoformat()


def find_next_fact_entry(fact_data: dict, today_epoch: str) -> tuple[str, dict] | None:
    try:
        base_epoch = int(today_epoch)
        later_epochs = sorted(int(epoch) for epoch in fact_data if int(epoch) > base_epoch)
    except (TypeError, ValueError, OverflowError):
        return None

    for epoch in later_epochs:
        row = fact_data.get(str(epoch))
        if isinstance(row, dict):
            return str(epoch), row
    return None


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
