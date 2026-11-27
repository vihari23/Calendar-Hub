import json, unittest
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from projects.temple_recurrences import build_regular_events
from projects.build_feeds import normalize

TZ = ZoneInfo("America/Phoenix")
SCHEDULES = json.loads(Path("projects/phoenix-temples/project.json").read_text())["regular_schedules"]


class RegularScheduleTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 11, 27, 10, 0, tzinfo=TZ)  # Friday
        self.events = [normalize(e) for e in build_regular_events(SCHEDULES, self.now)]

    def test_monday_and_tuesday_services_at_7pm(self):
        han = [e for e in self.events if e["title"].startswith("Sri Bhakta Hanuman Temple")]
        mondays = [e for e in han if "Rudra Abhishekam" in e["title"]]
        self.assertEqual(len([e for e in han if "Krishna Pooja" in e["title"]]), 8)
        tuesdays = [e for e in han if "Vada Mala" in e["title"]]
        self.assertEqual(len(mondays), 8)
        self.assertEqual(len(tuesdays), 8)
        self.assertEqual(mondays[0]["start"], datetime(2026, 11, 30, 19, 0, tzinfo=TZ))
        self.assertTrue(all(e["start"].weekday() == 0 and e["start"].hour == 19 for e in mondays))
        self.assertTrue(all(e["start"].weekday() == 1 for e in tuesdays))

    def test_saturday_specials_follow_week_of_month(self):
        sat = {}
        for e in self.events:
            if e["start"].weekday() == 5 and e["title"].startswith("Sri Bhakta Hanuman"):
                sat.setdefault(e["start"].date(), []).append((e["start"].strftime("%H:%M"), e["title"]))
        def titles(d): return " | ".join(t for _, t in sorted(sat[d]))
        self.assertIn("Sri Hanuman Abhishekam", titles(date(2026, 12, 5)))
        self.assertIn("Venkateswara", titles(date(2026, 12, 12)))
        self.assertIn("Vishnu Sahasranama", titles(date(2026, 12, 12)))
        self.assertNotIn("Sundara Kand", titles(date(2026, 12, 12)))
        self.assertIn("Sudarshana", titles(date(2026, 12, 19)))
        self.assertIn("Hanuman Sahasranama Archana", titles(date(2026, 11, 28)))
        self.assertEqual(sorted(sat[date(2026, 12, 5)])[0][0], "11:00")
        self.assertNotIn(date(2027, 1, 30), sat)  # 5th Saturday has no regular special
        self.assertFalse(any(e["all_day"] for e in self.events if "Hanuman Temple" in e["title"]))

    def test_all_entries_are_tentative_and_labeled(self):
        self.assertTrue(all(e["tentative"] for e in self.events))
        self.assertTrue(all("(weekly schedule)" in e["title"] for e in self.events))
        self.assertTrue(all("Not a dated announcement" in e["description"] for e in self.events))

    def test_all_temples_present_with_source_labels(self):
        temples = {e["source"].split(" — ")[0] for e in self.events}
        self.assertEqual(temples, {
            "Sri Bhakta Hanuman Temple", "Sri Venkata Krishna Kshetra Temple", "Sri Lalitha Temple",
            "Hindu Temple of Arizona", "Sai Dhyan Mandir", "Arizona Shiva Vishnu Temple"})

    def test_published_end_time_is_used(self):
        hta = [e for e in self.events if e["title"].startswith("Hindu Temple of Arizona — Hanuman Ji Puja")]
        self.assertTrue(hta)
        self.assertEqual((hta[0]["start"].hour, hta[0]["end"].hour), (19, 21))
        self.assertIn("Start and end times are from the temple", hta[0]["description"])

    def test_untimed_service_is_all_day(self):
        svk = [e for e in self.events if "Venkata Krishna" in e["title"]]
        self.assertTrue(svk and all(e["all_day"] for e in svk))

if __name__ == "__main__":
    unittest.main()
