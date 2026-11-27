"""Regression tests for the Nov 2026 code-review fixes."""
import json, unittest
from datetime import datetime
from unittest import mock
from zoneinfo import ZoneInfo
from projects import build_feeds

TZ = ZoneInfo("America/Phoenix")


def jsonld_page(*events):
    return '<script type="application/ld+json">' + json.dumps(list(events)) + "</script>"


def ev(name, start, end=None):
    e = {"@type": "Event", "name": name, "startDate": start,
         "location": {"name": "Temple", "address": {"addressLocality": "Phoenix"}}}
    if end: e["endDate"] = end
    return e


class FestivalKeywordTests(unittest.TestCase):
    def test_common_festivals_are_kept_and_holiday_is_not(self):
        for title in ["Sri Krishna Janmashtami", "Ganesh Chaturthi", "Sri Rama Navami",
                      "Hanuman Jayanti", "Holi Celebration", "Makar Sankranti", "Guru Purnima"]:
            self.assertTrue(build_feeds.is_special_temple_event(title), title)
        self.assertFalse(build_feeds.is_special_temple_event("Temple closed for holiday"))
        self.assertNotIn("kar thika", build_feeds.SPECIAL)

    def test_skipped_titles_are_reported(self):
        page = jsonld_page(ev("Yoga Class", "2026-12-01"), ev("Ganesh Chaturthi", "2026-12-02"))
        skipped = []
        with mock.patch.object(build_feeds, "fetch", return_value=page):
            out = build_feeds.auto_from_jsonld("https://t.example/e", "phoenix-temples", skipped)
        self.assertEqual([e["title"] for e in out], ["Ganesh Chaturthi"])
        self.assertEqual(skipped[0]["title"], "Yoga Class")


class MissingEndTimeTests(unittest.TestCase):
    def test_timed_event_without_end_gets_labeled_hour(self):
        page = jsonld_page(ev("Rama Navami Kalyanam", "2026-12-05T18:00:00-07:00"))
        with mock.patch.object(build_feeds, "fetch", return_value=page):
            out = build_feeds.auto_from_jsonld("https://t.example/e", "phoenix-temples", [])
        self.assertEqual(len(out), 1)
        self.assertEqual((out[0]["end"] - out[0]["start"]).seconds, 3600)
        self.assertIn("End time not published", out[0]["description"])


class YearRolloverTests(unittest.TestCase):
    def test_december_page_announcing_january_uses_next_year(self):
        page = "<p>2026 Panchangam</p><p>Jan 3 - Ayyappa Mandala Puja</p>"
        now = datetime(2026, 12, 20, 9, 0, tzinfo=TZ)
        with mock.patch.object(build_feeds, "fetch", return_value=page):
            out = build_feeds.auto_from_ganapati("https://www.ganapati.org/upcoming-events", now)
        self.assertEqual([e["start"].isoformat() for e in out], ["2027-01-03"])


if __name__ == "__main__":
    unittest.main()
