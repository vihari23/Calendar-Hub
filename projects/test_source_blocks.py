"""Anti-bot interstitials and known ADOT blocks are reported, not hidden."""
import unittest
from datetime import datetime
from unittest import mock
from zoneinfo import ZoneInfo

from projects.challenge import is_bot_challenge
from projects import build_feeds
from projects.temple_extraction import scan_source

NOW = datetime(2026, 11, 27, 10, 0, tzinfo=ZoneInfo("America/Phoenix"))
CHALLENGE = (b"<html><head><title>One moment, please...</title></head><body>"
             b"<p>Please wait while your request is being verified...</p></body></html>")


class ChallengeTests(unittest.TestCase):
    def test_detects_known_interstitials_only(self):
        self.assertTrue(is_bot_challenge(CHALLENGE))
        self.assertTrue(is_bot_challenge("<title>Just a moment...</title><div id='challenge-platform'>"))
        self.assertFalse(is_bot_challenge("<title>Events</title><p>Contact form protected by reCAPTCHA</p>"))

    def test_scan_marks_challenge_as_blocked(self):
        report = scan_source({"name": "ATA", "url": "https://www.azteluguassociation.org/"}, NOW,
                             fetcher=lambda url, limit: (CHALLENGE, "text/html"))
        self.assertEqual(report["status"], "blocked")
        self.assertIn("anti-bot", report["warnings"][0])

    def test_jsonld_fetch_raises_on_challenge(self):
        class Resp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self, n): return CHALLENGE
        with mock.patch.object(build_feeds, "urlopen", return_value=Resp()):
            with self.assertRaisesRegex(ValueError, "anti-bot"):
                build_feeds.fetch("https://www.azteluguassociation.org/")


class AdotKnownBlockTests(unittest.TestCase):
    def test_adot_403_is_a_note_not_a_warning(self):
        def fetch(url):
            raise ValueError("HTTP Error 403: Forbidden")
        with mock.patch.object(build_feeds, "fetch", side_effect=fetch), \
             mock.patch.object(build_feeds, "auto_from_wzdx", return_value=[]):
            import tempfile
            with tempfile.TemporaryDirectory() as d:
                with mock.patch("projects.temple_extraction.scan_source",
                                return_value={"name": "x", "status": "no_verified_events", "candidates": [], "warnings": []}), \
                     mock.patch("projects.source_audits.audit_telugu",
                                return_value={"source_audits": [], "candidates": []}), \
                     mock.patch("projects.source_audits.audit_workday",
                                return_value={"source_audits": [], "date_differences": []}), \
                     mock.patch("projects.dated_temple_events.import_dated_temple",
                                return_value={"events": [], "status": "no_dated_events", "latest_date": None, "dated_count": 0, "warnings": []}), \
                     mock.patch("projects.ekta_events.auto_from_ekta", return_value=[]), \
                     mock.patch.object(build_feeds, "auto_from_ganapati", return_value=[]), \
                     mock.patch.object(build_feeds, "auto_from_jsonld", return_value=[]), \
                     mock.patch("projects.stadium_events.build", return_value={}):
                    report = build_feeds.build(d, NOW, network=True)
        road = report["phoenix-road-closures"]
        self.assertFalse(any("ADOT" in w for w in road["warnings"]))
        self.assertTrue(any("Known block: ADOT" in n for n in road["notes"]))


if __name__ == "__main__":
    unittest.main()
