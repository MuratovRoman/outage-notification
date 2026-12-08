import unittest

from src.draw_ring import draw_ring
from src.outage_monitor import (
    OFF_CONFIRMED,
    OFF_POSSIBLE,
    ON,
    SLOT_COUNT,
    has_reportable_tomorrow,
    merge_changes,
    normalize_intervals,
    time_to_slot,
)
from src.site_scraper import expand_status, extract_assignment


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


class DisconScheduleTests(unittest.TestCase):
    def test_extract_inline_assignment(self):
        html = 'text\nDisconSchedule.fact = {"today":1796680800,"data":{}};\ntext'
        payload = extract_assignment(html, "fact")
        self.assertEqual(payload["today"], 1796680800)

    def test_status_expansion(self):
        self.assertEqual(expand_status("yes"), [ON, ON])
        self.assertEqual(expand_status("no"), [OFF_CONFIRMED, OFF_CONFIRMED])
        self.assertEqual(expand_status("maybe"), [OFF_POSSIBLE, OFF_POSSIBLE])
        self.assertEqual(expand_status("first"), [OFF_CONFIRMED, ON])
        self.assertEqual(expand_status("second"), [ON, OFF_CONFIRMED])

    def test_png_is_generated_in_memory(self):
        png = draw_ring("GPV4.1", "2026-12-08", (ON,) * 48, (OFF_CONFIRMED,) * 48)
        self.assertTrue(png.startswith(b"\x89PNG"))
        self.assertGreater(len(png), 1000)


if __name__ == "__main__":
    unittest.main()
