"""AZ511 developer Events API importer: filtering, key handling, build wiring."""
import json
import os
import tempfile
import unittest
from datetime import datetime
from unittest import mock
from zoneinfo import ZoneInfo

from projects import build_feeds
from projects.az511_events import auto_from_az511, parse_events, NotConfigured, KEY_ENV

TZ = ZoneInfo("America/Phoenix")
NOW = datetime(2026, 12, 2, 12, 0, tzinfo=TZ)


def ts(*args):
    return int(datetime(*args, tzinfo=TZ).timestamp())


def event(**over):
    base = {"ID": 1, "RoadwayName": "I-10", "DirectionOfTravel": "Westbound",
            "Description": "I-10 westbound closed between 7th St and I-17 for bridge work.",
            "StartDate": ts(2026, 12, 4, 22), "PlannedEndDate": ts(2026, 12, 7, 5),
            "EventType": "closures", "IsFullClosure": True,
            "Latitude": 33.46, "Longitude": -112.06}
    base.update(over)
    return base


class ParseTests(unittest.TestCase):
    def parse(self, items):
        return parse_events(items, NOW, build_feeds.normalize)

    def test_planned_full_closure_in_phoenix_is_published(self):
        events, checked = self.parse([event()])
        self.assertEqual(checked, 1)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["title"], "AZ511 closure: I-10 Westbound")
        self.assertEqual(events[0]["start"], datetime(2026, 12, 4, 22, tzinfo=TZ))

    def test_rejects_partial_incident_distant_and_out_of_window(self):
        rejected = [
            event(IsFullClosure=False),
            event(EventType="accidentsAndIncidents"),
            event(Latitude=35.2, Longitude=-111.65),           # Flagstaff
            event(StartDate=ts(2027, 2, 1, 22), PlannedEndDate=ts(2027, 2, 2, 5)),
            event(StartDate=ts(2026, 11, 1), PlannedEndDate=ts(2026, 11, 2)),
            event(StartDate=ts(2026, 12, 4), PlannedEndDate=ts(2026, 12, 20)),  # > 7 days
            event(StartDate=None),
            event(RoadwayName="", Description="Local street work"),
            "not an object",
        ]
        events, checked = self.parse(rejected)
        self.assertEqual(events, [])
        self.assertEqual(checked, len(rejected))

    def test_unknown_direction_is_dropped_from_title(self):
        events, _ = self.parse([event(RoadwayName="Loop 202", DirectionOfTravel="Unknown",
                                      Description="Loop 202 full closure")])
        self.assertEqual(events[0]["title"], "AZ511 closure: Loop 202")

    def test_non_list_payload_is_an_error(self):
        with self.assertRaises(ValueError):
            self.parse({"error": "bad key"})


class KeyTests(unittest.TestCase):
    def test_missing_key_is_not_configured(self):
        with mock.patch.dict(os.environ, {KEY_ENV: ""}):
            with self.assertRaises(NotConfigured):
                auto_from_az511(NOW, build_feeds.normalize)

    def test_key_never_appears_in_errors(self):
        secret = "s3cr3t-key-value"
        def download(key):
            raise ValueError("HTTP Error 401 for https://az511.com/api/v2/get/event?key=" + key)
        with self.assertRaises(ValueError) as ctx:
            auto_from_az511(NOW, build_feeds.normalize, key=secret, download=download)
        self.assertNotIn(secret, str(ctx.exception))
        self.assertIn("401", str(ctx.exception))

    def test_download_payload_is_parsed(self):
        events, checked = auto_from_az511(NOW, build_feeds.normalize, key="k",
                                          download=lambda key: json.dumps([event()]).encode())
        self.assertEqual((len(events), checked), (1, 1))


class BuildWiringTests(unittest.TestCase):
    def run_build(self, az511):
        def fetch(url):
            raise ValueError("HTTP Error 403: Forbidden")
        patches = [
            mock.patch.object(build_feeds, "fetch", side_effect=fetch),
            mock.patch.object(build_feeds, "auto_from_wzdx", return_value=[]),
            mock.patch("projects.az511_events.auto_from_az511", **az511),
            mock.patch("projects.temple_extraction.scan_source",
                       return_value={"name": "x", "status": "no_verified_events", "candidates": [], "warnings": []}),
            mock.patch("projects.source_audits.audit_telugu", return_value={"source_audits": [], "candidates": []}),
            mock.patch("projects.source_audits.audit_workday", return_value={"source_audits": [], "date_differences": []}),
            mock.patch("projects.dated_temple_events.import_dated_temple",
                       return_value={"events": [], "status": "no_dated_events", "latest_date": None,
                                     "dated_count": 0, "warnings": []}),
            mock.patch("projects.ekta_events.auto_from_ekta", return_value=[]),
            mock.patch.object(build_feeds, "auto_from_ganapati", return_value=[]),
            mock.patch.object(build_feeds, "auto_from_jsonld", return_value=[]),
            mock.patch("projects.stadium_events.build", return_value={}),
        ]
        with tempfile.TemporaryDirectory() as d:
            for p in patches:
                p.start()
            try:
                report = build_feeds.build(d, NOW, network=True)
                audit = json.loads(open(os.path.join(d, "road-audit.json")).read())
            finally:
                for p in reversed(patches):
                    p.stop()
        return report["phoenix-road-closures"], audit

    def test_missing_key_is_a_note_not_a_warning(self):
        road, audit = self.run_build({"side_effect": NotConfigured("unset")})
        row = next(r for r in audit["source_audits"] if r["name"].startswith("AZ511 Events API"))
        self.assertEqual(row["status"], "not_configured")
        self.assertFalse(any("Events API" in w for w in road["warnings"]))
        self.assertEqual(audit["checked_sources"], audit["registered_sources"], 4)
        self.assertEqual(road["source_checks"], 4)

    def test_api_closures_are_published(self):
        closure = build_feeds.normalize({"title": "AZ511 closure: I-17 Northbound",
                                         "start": "2026-12-04T22:00:00-07:00",
                                         "end": "2026-12-07T05:00:00-07:00"})
        road, audit = self.run_build({"return_value": ([closure], 120)})
        row = next(r for r in audit["source_audits"] if r["name"].startswith("AZ511 Events API"))
        self.assertEqual((row["status"], row["records_checked"], row["eligible_closures"]), ("accessible", 120, 1))
        self.assertEqual(road["events"], 1)
        self.assertIn("active", audit["notes"][0])


if __name__ == "__main__":
    unittest.main()
