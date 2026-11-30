"""Telugu review queue: skip photo galleries; keep only Arizona events from national orgs."""
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from projects.source_audits import audit_telugu, GALLERY_PATH, ARIZONA
from projects.temple_extraction import asset_candidates

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=ZoneInfo("America/Phoenix"))
SITE = "https://www.azteluguassociation.org/"


class GalleryTests(unittest.TestCase):
    def test_gallery_images_are_not_scanned(self):
        items = [
            ("image", SITE + "images/gallery/sankranthi-2025/487747039_n.jpg", "AZTA Sankranthi event"),
            ("image", "https://www.mytelanganaus.org/storage/gallery/TTA_Events-2025_thumb.png", "TTA event"),
            ("image", SITE + "uploads/events/ram-miriyala-2026.png", "Telugu event concert"),
        ]
        kept = [url for url, _ in asset_candidates(items, SITE, "www.azteluguassociation.org",
                                                   skip_path=GALLERY_PATH)]
        self.assertEqual(kept, [SITE + "uploads/events/ram-miriyala-2026.png"])

    def test_without_filter_behaviour_is_unchanged(self):
        items = [("image", SITE + "images/gallery/x/event.jpg", "Telugu event flyer")]
        self.assertEqual(len(asset_candidates(items, SITE, "www.azteluguassociation.org")), 1)

    def test_scanner_receives_gallery_filter(self):
        seen = {}
        def scan(src, now, topic_pattern=None, skip_path=None):
            seen["skip"] = skip_path
            return {"name": src["name"], "status": "no_verified_events", "candidates": []}
        audit_telugu([{"name": "AZTA", "url": SITE}], NOW, scanner=scan)
        self.assertIs(seen["skip"], GALLERY_PATH)


class NationalScopeTests(unittest.TestCase):
    def run_audit(self, scope, titles):
        def scan(src, now, topic_pattern=None, skip_path=None):
            return {"name": src["name"], "status": "review_needed",
                    "candidates": [{"date": "2026-12-05", "title": t, "auto_publish": False} for t in titles],
                    "candidate_count": len(titles)}
        src = {"name": "TANA Events", "url": "https://events.tana.org/"}
        if scope:
            src["scope"] = scope
        return audit_telugu([src], NOW, scanner=scan)

    def test_national_source_keeps_only_arizona_events(self):
        report = self.run_audit("national", ["TANA Mid-Atlantic Youth Food Drive 2026 Dec 05, 2026 @",
                                             "TANA Arizona Sankranthi Sambaralu"])
        row = report["source_audits"][0]
        self.assertEqual([c["title"] for c in report["candidates"]], ["TANA Arizona Sankranthi Sambaralu"])
        self.assertEqual(row["non_arizona_candidates_dropped"], 1)
        self.assertEqual(row["status"], "review_needed")

    def test_all_dropped_becomes_no_verified_events(self):
        report = self.run_audit("national", ["TANA Mid-Atlantic Youth Food Drive"])
        self.assertEqual(report["candidate_count"], 0)
        self.assertEqual(report["source_audits"][0]["status"], "no_verified_events")

    def test_local_sources_are_not_filtered(self):
        report = self.run_audit(None, ["TANA Mid-Atlantic Youth Food Drive"])
        self.assertEqual(report["candidate_count"], 1)

    def test_arizona_pattern_does_not_match_org_acronyms(self):
        self.assertFalse(ARIZONA.search("AZTA Diwali"))
        self.assertTrue(ARIZONA.search("Diwali at Phoenix Convention Center"))
        self.assertTrue(ARIZONA.search("Ugadi, Chandler AZ"))


if __name__ == "__main__":
    unittest.main()
