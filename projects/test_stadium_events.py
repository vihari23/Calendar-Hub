"""Offline stadium source/ICS regression tests, run with the Hub's existing tests."""
from datetime import datetime,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import json,unittest
from projects.stadium_events import build,make_ics,excluded,missing_ledger_events,parse_detail,source_scan,TZ

NOW=datetime(2026,11,21,12,tzinfo=TZ)
MANIFEST=Path("projects/state-farm-stadium/project.json")
BASE="https://www.statefarmstadium.com/events/detail/"
def e(title="Monster Jam",day="2027-05-08",start="17:00",slug="monster-jam-may8"):
    row={"title":title,"date":day,"source":BASE+slug}
    if start:row["start"]=start
    return row

class StadiumTests(unittest.TestCase):
    def test_no_cardinals_fixtures_or_ancillary_products(self):
        for title in ("Cardinals vs. Jets","Raiders vs. Cardinals","Rams at Arizona Cardinals",
                      "Cardinals game","Supercross Parking","Stadium Tour"):
            self.assertTrue(excluded(title),title)
        self.assertFalse(excluded("Vrbo Fiesta Bowl"))
        self.assertFalse(excluded("Cardinals Climb charity"))
    def test_all_day_when_time_unknown(self):
        raw=make_ics([e("WWE Royal Rumble","2027-02-06",None,"wwe-rr")],NOW)
        self.assertIn(b"DTSTART;VALUE=DATE:20270206",raw)
        self.assertIn(b"DTEND;VALUE=DATE:20270207",raw)
    def test_no_fabricated_end_time(self):
        raw=make_ics([e()],NOW)
        self.assertIn(b"DTSTART:20270509T000000Z",raw)
        self.assertNotIn(b"DTEND:",raw)
    def test_stable_ids_and_duplicate_removal(self):
        one=e()
        a=make_ics([one,one],NOW)
        b=make_ics([one],datetime(2026,11,22,12,tzinfo=TZ))
        self.assertEqual(a.count(b"BEGIN:VEVENT"),1)
        self.assertEqual(a.split(b"UID:")[1].split(b"\r\n")[0],
                         b.split(b"UID:")[1].split(b"\r\n")[0])
    def test_official_multiday_dates_and_times(self):
        page="<h1>Harry Styles</h1><h2>Apr. 2 - 3</h2><p>April 2 and 3, 2027</p><p>Apr. 2 Friday 7:45 PM</p><p>Apr. 3 Saturday 7:45 PM</p>"
        found,reason=parse_detail(page,BASE+"tgtgtour",NOW)
        self.assertEqual(len(found),2,reason)
        self.assertEqual([x["date"] for x in found],["2027-04-02","2027-04-03"])
        self.assertEqual(found[0]["start"],"19:45")
    def test_never_invent_missing_year(self):
        found,why=parse_detail("<h1>Monster Jam</h1><p>Saturday May 8</p>",
                               BASE+"monster-jam-may8",NOW)
        self.assertFalse(found)
        self.assertIn("year",why)
    def test_index_scan_filters_cardinals(self):
        index='<a href="/events/detail/monster-jam-may8">Monster Jam</a><a href="/events/detail/cardinals-vs-jets">Cardinals</a>'
        pages={"https://www.statefarmstadium.com/events":index,
            BASE+"monster-jam-may8":"<h1>Monster Jam</h1><p>Saturday May 8</p><p>May 8, 2027</p><p>May 8 Saturday 5:00 PM</p>",
            BASE+"cardinals-vs-jets":"<h1>Cardinals vs. Jets</h1><p>January 3, 2027</p>"}
        found,audit=source_scan([],NOW,downloader=lambda u:pages[u])
        self.assertEqual(len(found),1)
        self.assertEqual(audit["index_event_links"],2)
    def test_full_offline_manifest(self):
        with TemporaryDirectory() as d:
            out=Path(d)
            audit=build(out,Path("projects/state-farm-stadium/project.json"),NOW,network=False)
            raw=(out/"state-farm-stadium.ics").read_bytes()
            self.assertEqual(audit["events"],14)
            self.assertEqual(raw.count(b"BEGIN:VEVENT"),14)
            self.assertEqual(raw.count(b"END:VEVENT"),14)
            self.assertTrue(raw.startswith(b"BEGIN:VCALENDAR\r\n"))
            self.assertTrue(raw.endswith(b"END:VCALENDAR\r\n"))
            self.assertTrue(all(len(line)<=75 for line in raw.split(b"\r\n")))
            self.assertNotIn(b"Cardinals vs.",raw)
            self.assertNotIn(b"vs. Cardinals",raw)
            self.assertTrue((out/"stadium-audit.json").exists())
            self.assertEqual(len(json.loads(Path("projects/state-farm-stadium/project.json").read_text())["events"]),14)
    def test_index_without_links_keeps_every_upcoming_verified_event(self):
        # Dec 2026: the stadium site served an index with no event links.
        now=datetime(2026,12,27,14,tzinfo=TZ)
        with TemporaryDirectory() as d:
            build(d,MANIFEST,now,downloader=lambda u:"<h1>Events</h1>")
            raw=(Path(d)/"state-farm-stadium.ics").read_bytes()
        self.assertEqual(raw.count(b"SUMMARY:InBody HYROX Phoenix"),4)
        self.assertEqual(missing_ledger_events(raw,MANIFEST),[])
    def test_completeness_check_ignores_past_events(self):
        # The feed shrinks as events pass; that alone must never fail publishing.
        now=datetime(2027,5,1,12,tzinfo=TZ)
        with TemporaryDirectory() as d:
            audit=build(d,MANIFEST,now,network=False)
            raw=(Path(d)/"state-farm-stadium.ics").read_bytes()
        self.assertEqual(audit["events"],1)
        self.assertEqual(missing_ledger_events(raw,MANIFEST),[])
    def test_completeness_check_reports_dropped_event(self):
        rows=json.loads(MANIFEST.read_text())["events"]
        raw=make_ics([r for r in rows if r["title"]!="Monster Jam"],NOW)
        self.assertEqual(missing_ledger_events(raw,MANIFEST),["2027-05-08 Monster Jam"])

if __name__=="__main__":unittest.main()
