"""Independent State Farm Stadium public events feed. No Cardinals games.

Source-aware, failure-tolerant and deliberately conservative: only the official
stadium index and detail pages; ambiguous or media-only dates stay in review.
No third-party dependencies. The ledger survives temporary source failures.
"""
from datetime import date,datetime,time,timedelta,timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin,urlsplit
from urllib.request import Request,urlopen
from zoneinfo import ZoneInfo
import hashlib,json,re
from time import sleep

TZ=ZoneInfo("America/Phoenix")
INDEX="https://www.statefarmstadium.com/events"
HOST="www.statefarmstadium.com"
VENUE="State Farm Stadium, 1 Cardinals Drive, Glendale, AZ 85305, USA"
NAME="State Farm Stadium Events (No Cardinals Games)"
DETAIL=re.compile(r"^https://www\.statefarmstadium\.com/events/detail/[a-zA-Z0-9_-]+/?$")
DATE=re.compile(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2})(?:\s*[-–]\s*(\d{1,2}))?\b",re.I)
YEAR=re.compile(r"\b20(?:2[6-9]|3[0-5])\b")
WD="(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)"
MONTH={m.lower():i for i,m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(),1)}

def excluded(title):
    s=" ".join(title.casefold().split())
    fixture=(r"\bcardinals\b\s+(?:vs\.?|versus|v\.?|game|football|preseason)\b"
             r"|\b(?:vs\.?|versus|v\.?|at)\s+(?:arizona\s+)?cardinals\b")
    ancillary=r"\b(?:parking|tailgating|tailgate|stadium tour|behind the scenes tour)\b"
    return bool(re.search(fixture,s) or re.search(ancillary,s))

class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip=0;self.parts=[];self.links=[];self.title="";self.h1=False;self.heading=[]
    def handle_starttag(self,tag,attrs):
        if self.skip:
            self.skip+=1;return
        if tag in ("script","style","noscript","nav","footer","svg"):
            self.skip=1;return
        attrs=dict(attrs)
        if tag=="a" and attrs.get("href"):self.links.append(attrs["href"])
        if tag=="h1":self.h1=True;self.heading=[]
        if tag in ("h1","h2","h3","p","li","br","dd"):self.parts.append("\n")
    def handle_endtag(self,tag):
        if self.skip:self.skip-=1;return
        if tag=="h1":
            candidate=" ".join("".join(self.heading).split())
            if candidate and not self.title:self.title=candidate
            self.h1=False
        if tag in ("h1","h2","h3","p","li","dd"):self.parts.append("\n")
    def handle_data(self,data):
        if self.skip:return
        if self.h1:self.heading.append(data)
        self.parts.append(data)
    def flat(self):return " ".join("".join(self.parts).split())

def fetch(url):
    if url!=INDEX and not DETAIL.fullmatch(url):
        raise ValueError("Unapproved stadium source URL")
    last=None
    for attempt in range(2):
        try:
            req=Request(url,headers={"User-Agent":"Mozilla/5.0 (VihariCalendarHub/1.0)",
                                     "Accept":"text/html,*/*"})
            with urlopen(req,timeout=18) as response:
                content=response.read(1_500_001)
            if len(content)>1_500_000:raise ValueError("Official page exceeded size limit")
            return content.decode("utf-8","replace")
        except Exception as exc:
            last=exc
            if attempt==0:sleep(2)
    raise RuntimeError(str(last))

def parse_detail(html,url,now):
    p=Page();p.feed(html)
    if not p.title or excluded(p.title):return [],"excluded or no event headline"
    text=p.flat();anchor=text.find(p.title)
    if anchor<0:return [],"headline not found"
    section=text[anchor:anchor+3000]
    date_match=DATE.search(section[:210])
    if not date_match:return [],"no explicit date close to headline"
    years={int(x) for x in YEAR.findall(section[:1900])}
    if len(years)!=1:return [],"missing or ambiguous event year"
    year=years.pop();month=MONTH[date_match.group(1)[:3].lower()]
    first=int(date_match.group(2));last=int(date_match.group(3) or first)
    if last<first or last-first>6:return [],"ambiguous date range"
    records=[]
    for day in range(first,last+1):
        try:when=date(year,month,day)
        except ValueError:return [],"invalid official date"
        if not now.astimezone(TZ).date()-timedelta(days=1)<=when<=now.astimezone(TZ).date()+timedelta(days=730):
            continue
        month_token=re.escape(date_match.group(1))
        event_date=re.search(r"\b"+month_token+r"\.?\s+"+str(day)+r"\s+("+WD+r")\s+(\d{1,2}(?::\d{2})?)\s*(AM|PM)\b",section,re.I)
        if event_date and event_date.group(1).lower()!=when.strftime("%A").lower():
            return [],"weekday disagrees with official date"
        time_match=event_date
        if not time_match and first==last:
            time_match=re.search(r"\bEvent Starts\s+(\d{1,2}(?::\d{2})?)\s*(AM|PM)\b",section,re.I)
        row={"title":p.title,"date":when.isoformat(),"source":url,
             "note":"Official stadium event listing; check source for changes."}
        if time_match:
            h=2 if event_date else 1
            meridiem=3 if event_date else 2
            raw=time_match.group(h)+" "+time_match.group(meridiem).upper()
            fmt="%I:%M %p" if ":" in time_match.group(h) else "%I %p"
            row["start"]=datetime.strptime(raw,fmt).strftime("%H:%M")
        records.append(row)
    return records,"verified "+str(len(records))+" event dates"

def validate(row):
    if excluded(row["title"]):raise ValueError("Cardinals game or ancillary listing excluded")
    if not DETAIL.fullmatch(row["source"]):raise ValueError("Event URL must be official")
    d=date.fromisoformat(row["date"])
    if row.get("start"):
        time.fromisoformat(row["start"])
        if row.get("end") and time.fromisoformat(row["end"])<=time.fromisoformat(row["start"]):
            raise ValueError("Event end not after start")
    elif row.get("end"):raise ValueError("Event end without start")
    return d

def source_scan(seed,now,downloader=fetch):
    report={"generated_utc":now.astimezone(timezone.utc).isoformat(),
            "source_index":INDEX,"source_checks":[],"warnings":[],"review_candidates":[],
            "media_for_review":[],"index_event_links":0,"detail_pages_checked":0,
            "verified_discoveries":0,"source_registry_total":1}
    unique={(r["source"],r["date"]):dict(r) for r in seed}
    try:
        page=Page();page.feed(downloader(INDEX))
        links=[]
        for href in page.links:
            full=urljoin(INDEX,href);parsed=urlsplit(full)
            normalized="https://"+HOST+parsed.path
            if parsed.hostname==HOST and DETAIL.fullmatch(normalized) and normalized not in links:
                links.append(normalized)
        report["index_event_links"]=len(links)
        report["source_checks"].append({"name":"Official stadium event index","url":INDEX,"status":"accessible",
                                        "detail_links":len(links)})
        if not links:report["warnings"].append("Official index had no usable event detail links")
    except Exception as exc:
        report["source_checks"].append({"name":"Official stadium event index","url":INDEX,"status":"error",
                                        "warning":str(exc)[:150]})
        report["warnings"].append("Official index unavailable; verified ledger retained")
        return list(unique.values()),report
    for url in links[:65]:
        try:
            html=downloader(url);doc=Page();doc.feed(html)
            if excluded(doc.title):continue
            report["detail_pages_checked"]+=1
            for href in doc.links:
                if re.search(r"\.(?:pdf|png|jpe?g)(?:[?#]|$)",href,re.I):
                    candidate=urljoin(url,href)
                    if candidate not in report["media_for_review"]:report["media_for_review"].append(candidate)
            found,reason=parse_detail(html,url,now)
            if not found:report["review_candidates"].append({"url":url,"reason":reason})
            for item in found:
                key=(item["source"],item["date"])
                if key in unique:
                    prev=unique[key]
                    if item.get("start") and item["start"]!=prev.get("start"):
                        report["warnings"].append("Official start time changed: "+url+" "+item["date"])
                        prev["start"]=item["start"]
                        # Never preserve a stale end time if the official start changes.
                        prev.pop("end",None)
                else:unique[key]=item;report["verified_discoveries"]+=1
            report["source_checks"].append({"name":"Stadium detail","url":url,"status":"accessible",
                                            "events_extracted":len(found)})
        except Exception as exc:
            report["source_checks"].append({"name":"Stadium detail","url":url,"status":"error",
                                            "warning":str(exc)[:120]})
            report["warnings"].append("Official detail page unavailable: "+url)
    outside=sorted({r["source"] for r in seed}-set(links))
    report["reconciliation"]={"seeded_sources_not_listed":outside,
                              "checked_detail_links":len(links),
                              "seeded_events":len(seed)}
    if outside:report["warnings"].append(str(len(outside))+" curated event sources missing from index; retained pending review")
    if report["review_candidates"]:report["warnings"].append(str(len(report["review_candidates"]))+" official detail pages require date review")
    if report["media_for_review"]:report["warnings"].append("Official image/PDF links flagged for review; not automatically interpreted")
    if len(links)>65:report["warnings"].append("Index had more than 65 details; only first 65 checked")
    return list(unique.values()),report

def escape(s):
    return str(s).replace("\\","\\\\").replace("\r","").replace("\n","\\n").replace(";","\\;").replace(",","\\,")
def fold(line):
    parts=[];cur=""
    for ch in line:
        if len((cur+ch).encode("utf-8"))>75:
            parts.append(cur);cur=" "+ch
        else:cur+=ch
    return "\r\n".join(parts+[cur])+"\r\n"

def event_uid(url,day):
    return hashlib.sha256((url+"|"+day).encode()).hexdigest()[:24]+"@vihari-stadium"

def missing_ledger_events(raw,manifest):
    """Verified ledger events absent from a feed that were still upcoming when it was generated."""
    text=raw.replace(b"\r\n ",b"").decode("utf-8")
    stamp=re.search(r"X-VIHARI-GENERATED-UTC:(\d{8}T\d{6})Z",text).group(1)
    generated=datetime.strptime(stamp,"%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc)
    today=generated.astimezone(TZ).date().isoformat()
    rows=json.loads(Path(manifest).read_text(encoding="utf-8"))["events"]
    return [r["date"]+" "+r["title"] for r in rows if r["date"]>=today
            and "UID:"+event_uid(r["source"].rstrip("/"),r["date"]) not in text]

def make_ics(events,now):
    stamp=now.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines=["BEGIN:VCALENDAR","VERSION:2.0","PRODID:-//Vihari Calendar Hub//Stadium Events//EN",
           "CALSCALE:GREGORIAN","METHOD:PUBLISH","X-WR-CALNAME:"+escape(NAME),
           "X-WR-TIMEZONE:America/Phoenix","X-VIHARI-GENERATED-UTC:"+stamp,
           "REFRESH-INTERVAL;VALUE=DURATION:PT24H"]
    unique={}
    for event in events:
        d=validate(event)
        key=(event["source"].rstrip("/"),d.isoformat())
        if key in unique and unique[key]!=event:raise ValueError("Conflicting duplicate stadium event")
        unique[key]=event
    for (url,day),e in sorted(unique.items(),key=lambda x:(x[0][1],x[1].get("start",""))):
        d=date.fromisoformat(day)
        uid=event_uid(url,day)
        lines.extend(["BEGIN:VEVENT","UID:"+uid,"DTSTAMP:"+stamp,"SUMMARY:"+escape(e["title"])])
        if e.get("start"):
            start=datetime.combine(d,time.fromisoformat(e["start"]),TZ).astimezone(timezone.utc)
            lines.append("DTSTART:"+start.strftime("%Y%m%dT%H%M%SZ"))
            if e.get("end"):
                finish=datetime.combine(d,time.fromisoformat(e["end"]),TZ).astimezone(timezone.utc)
                lines.append("DTEND:"+finish.strftime("%Y%m%dT%H%M%SZ"))
        else:
            lines.extend(["DTSTART;VALUE=DATE:"+d.strftime("%Y%m%d"),
                          "DTEND;VALUE=DATE:"+(d+timedelta(days=1)).strftime("%Y%m%d")])
        lines.extend(["LOCATION:"+escape(VENUE),
                      "DESCRIPTION:"+escape(e.get("note","")+" | Official: "+url+" | Verify before visiting."),
                      "URL:"+url,"STATUS:CONFIRMED","END:VEVENT"])
    lines.append("END:VCALENDAR")
    return "".join(map(fold,lines)).encode("utf-8")

def build(out,manifest,now=None,network=True,downloader=fetch):
    now=now or datetime.now(timezone.utc)
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    manifest=json.loads(Path(manifest).read_text(encoding="utf-8"))
    rows=[dict(x) for x in manifest["events"]]
    for row in rows:validate(row)
    if network:
        rows,audit=source_scan(rows,now,downloader)
    else:
        audit={"source_checks":[],"warnings":["Offline build; official source coverage not checked"],
               "review_candidates":[],"media_for_review":[],"source_registry_total":1,
               "verified_discoveries":0}
    today=now.astimezone(TZ).date()
    rows=[row for row in rows if date.fromisoformat(row["date"])>=today]
    raw=make_ics(rows,now)
    (out/"state-farm-stadium.ics").write_bytes(raw)
    (out/"stadium-audit.json").write_text(json.dumps(audit,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    errors=audit["warnings"]
    return {"events":raw.count(b"BEGIN:VEVENT"),"auto_discovered":audit.get("verified_discoveries",0),
            "source_checks":len(audit["source_checks"]),
            "sources_accessible":sum(r["status"]=="accessible" for r in audit["source_checks"]),
            "source_registry_total":1,"warnings":errors,
            "notes":["Cardinals games excluded; only official stadium listings used.",
                     "Unknown start times are date-only; unknown finish times not invented.",
                     "See stadium-audit.json for source review and PDF/image references."],
            "generated_utc":now.astimezone(timezone.utc).isoformat()}
