import json
import unittest
from unittest.mock import Mock, patch

from src.draw_ring import HOUR_COUNT, draw_ring
from src.outage_monitor import (
    OFF_CONFIRMED,
    OFF_POSSIBLE,
    ON,
    SLOT_COUNT,
    add_source_note,
    has_reportable_tomorrow,
    merge_changes,
    normalize_intervals,
    build_caption,
    send_telegram_photo,
    time_to_slot,
)
from src.site_scraper import (
    ScheduleFetchError,
    expand_status,
    extract_assignment,
    fact_epoch_date,
    fetch_payload,
    find_next_fact_entry,
    response_diagnostics,
)


class ModelTests(unittest.TestCase):
    def test_normalize_to_48_slots(self):
        schedule = normalize_intervals(
            "2026-12-08",
            [{"start": "06:00", "end": "08:00", "state": OFF_CONFIRMED}],
        )
        self.assertEqual(len(schedule.slots), SLOT_COUNT)
        self.assertEqual(schedule.slots[12:16], (OFF_CONFIRMED,) * 4)

    def test_possible_and_confirmed_are_distinct(self):
        schedule = normalize_intervals(
            "2026-12-08",
            [
                {"start": "00:30", "end": "02:00", "state": OFF_POSSIBLE},
                {"start": "11:00", "end": "13:30", "state": OFF_CONFIRMED},
            ],
        )
        self.assertEqual(schedule.slots[1], OFF_POSSIBLE)
        self.assertEqual(schedule.slots[22], OFF_CONFIRMED)

    def test_time_boundaries(self):
        self.assertEqual(time_to_slot("00:00"), 0)
        self.assertEqual(time_to_slot("23:30"), 47)
        self.assertEqual(time_to_slot("24:00"), 48)

    def test_possible_only_tomorrow_is_not_reportable(self):
        possible_only = (OFF_POSSIBLE,) * SLOT_COUNT
        self.assertFalse(has_reportable_tomorrow(possible_only))

    def test_possible_with_partial_confirmed_on_is_not_reportable(self):
        mixed = (OFF_POSSIBLE,) * SLOT_COUNT
        mixed = mixed[:10] + (ON,) + mixed[11:]
        self.assertFalse(has_reportable_tomorrow(mixed))

    def test_all_confirmed_on_is_reportable(self):
        all_on = (ON,) * SLOT_COUNT
        self.assertTrue(has_reportable_tomorrow(all_on))

    def test_confirmed_outage_is_reportable(self):
        mixed = (OFF_POSSIBLE,) * SLOT_COUNT
        mixed = mixed[:10] + (OFF_CONFIRMED,) + mixed[11:]
        self.assertTrue(has_reportable_tomorrow(mixed))

    def test_real_slot_change_is_reported(self):
        before = (ON,) * SLOT_COUNT
        after = list(before)
        after[12:16] = (OFF_CONFIRMED,) * 4
        changes = merge_changes(before, tuple(after))
        self.assertEqual(changes, [(12, 16, ON, OFF_CONFIRMED)])

    def test_caption_without_previous_data_has_no_was_fields(self):
        slots = list((ON,) * SLOT_COUNT)
        slots[24:39] = (OFF_CONFIRMED,) * 15
        caption = build_caption("GPV4.1", "2026-12-08", tuple(slots), None, False)

        self.assertIn("Черга: 4.1", caption)
        self.assertNotIn("GPV", caption)
        self.assertIn("⚫️ Без світла:", caption)
        self.assertIn("• 12:00 – 19:30", caption)
        self.assertIn("Разом без світла: 7 год 30 хв", caption)
        self.assertNotIn("Було:", caption)
        self.assertNotIn("було", caption)

    def test_caption_with_previous_data_without_outages_lists_was_zero(self):
        slots = (ON,) * SLOT_COUNT
        caption = build_caption("GPV4.1", "2026-12-08", slots, slots, False)

        self.assertIn("Було: відключень немає", caption)
        self.assertIn("Разом без світла: 0 хв (було 0 хв)", caption)

    def test_caption_with_previous_data_lists_was_and_new_duration(self):
        before = list((ON,) * SLOT_COUNT)
        before[24:39] = (OFF_CONFIRMED,) * 15
        before[46:48] = (OFF_CONFIRMED,) * 2

        slots = list((ON,) * SLOT_COUNT)
        slots[24:38] = (OFF_CONFIRMED,) * 14
        slots[44:48] = (OFF_CONFIRMED,) * 4

        caption = build_caption("GPV4.1", "2026-12-08", tuple(slots), tuple(before), False)

        self.assertIn("⚫️ Без світла:", caption)
        self.assertIn("• 12:00 – 19:00", caption)
        self.assertIn("• 22:00 – 24:00", caption)
        self.assertIn("Було: 12:00 – 19:30, 23:00 – 24:00", caption)
        self.assertIn("Разом без світла: 9 год (було 8 год 30 хв)", caption)

    def test_source_note_is_only_added_for_fallback_data(self):
        caption = "Графік на завтра\nДата: 2026-12-08"

        self.assertEqual(add_source_note(caption, "official"), caption)
        self.assertEqual(
            add_source_note(caption, "fallback"),
            f"{caption}\n\nℹ️ Дані отримано з альтернативного джерела.",
        )


class DisconScheduleTests(unittest.TestCase):
    def test_extract_inline_assignment(self):
        html = 'text\nDisconSchedule.fact = {"today":1796680800,"data":{}};\ntext'
        payload = extract_assignment(html, "fact")
        self.assertEqual(payload["today"], 1796680800)

    @patch("src.site_scraper._fetch_text_http")
    @patch("src.site_scraper._fetch_html_playwright")
    def test_fetch_payload_marks_alternative_source(self, html_mock, fallback_mock):
        fact = {
            "today": 1796680800,
            "data": {
                "1796680800": {
                    "GPV4.1": {str(hour): "yes" for hour in range(1, 25)}
                }
            },
        }
        html_mock.side_effect = ScheduleFetchError("blocked")
        fallback_mock.return_value = json.dumps({"fact": fact})

        payload = fetch_payload(
            "https://example.test/shutdowns",
            "GPV4.1",
            fallback_json_url="https://example.test/fallback.json",
        )

        self.assertEqual(payload["source"], "fallback")
        html_mock.assert_called_once()
        fallback_mock.assert_called_once()

    def test_response_diagnostics_report_block_page_without_query_string(self):
        details = response_diagnostics(
            403,
            "https://www.dtek-krem.com.ua/ua/shutdowns?secret=value",
            {"content-type": "text/html", "server": "nginx"},
            "<html>Incapsula Request unsuccessful</html>",
        )

        self.assertIn("status=403", details)
        self.assertIn("host=www.dtek-krem.com.ua", details)
        self.assertIn("path=/ua/shutdowns", details)
        self.assertIn("server=nginx", details)
        self.assertIn("markers=Incapsula, Request unsuccessful", details)
        self.assertNotIn("secret", details)

    def test_finds_next_fact_entry_without_weekly_preset(self):
        fact_data = {
            "1796680800": {"GPV4.1": {"1": "no"}},
            "1796767200": {"GPV4.1": {"1": "yes"}},
        }

        entry = find_next_fact_entry(fact_data, "1796680800")

        self.assertEqual(entry, ("1796767200", {"GPV4.1": {"1": "yes"}}))

    def test_converts_fact_epochs_to_kyiv_calendar_dates(self):
        self.assertEqual(fact_epoch_date("1796680800"), "2026-12-08")
        self.assertEqual(fact_epoch_date("1796767200"), "2026-12-09")

    def test_status_expansion(self):
        self.assertEqual(expand_status("yes"), [ON, ON])
        self.assertEqual(expand_status("no"), [OFF_CONFIRMED, OFF_CONFIRMED])
        self.assertEqual(expand_status("maybe"), [OFF_POSSIBLE, OFF_POSSIBLE])
        self.assertEqual(expand_status("first"), [OFF_CONFIRMED, ON])
        self.assertEqual(expand_status("second"), [ON, OFF_CONFIRMED])

    def test_ring_uses_24_hour_sectors(self):
        self.assertEqual(HOUR_COUNT, 24)

    def test_png_is_generated_in_memory(self):
        png = draw_ring("GPV4.1", "2026-12-08", (ON,) * 48, (OFF_CONFIRMED,) * 48)
        self.assertTrue(png.startswith(b"\x89PNG"))
        self.assertGreater(len(png), 1000)

    @patch("src.outage_monitor.requests.post")
    def test_send_photo_targets_channel_id(self, post_mock):
        response = Mock()
        response.ok = True
        response.json.return_value = {"ok": True}
        post_mock.return_value = response

        send_telegram_photo("test-token", "-1001234567890", "Тест", b"png")

        post_mock.assert_called_once()
        call = post_mock.call_args
        self.assertEqual(call.kwargs["data"]["chat_id"], "-1001234567890")
        self.assertEqual(call.kwargs["data"]["caption"], "Тест")


if __name__ == "__main__":
    unittest.main()
