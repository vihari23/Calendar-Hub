"""Build four source-backed ICS calendars. Python standard library only."""
import argparse
from datetime import datetime, date, timedelta, timezone
from html.parser import HTMLParser
from html import unescape
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

TZ=ZoneInfo("America/Phoenix")
UTC=timezone.utc
ROOT=Path(__file__).resolve().parent
SLUGS=("arizona-telugu","phoenix-temples","workday-releases","phoenix-road-closures")
MAX_BYTES=1_500_000
CITIES=("arizona","phoenix","tempe","glendale","peoria","scottsdale","chandler","mesa","gilbert","surprise","goodyear","avondale","queen creek")
TELUGU=("telugu","telangana","bathukamma","ugadi","sankranti","tollywood","sri rama kalyan","ram miriyala")
SPECIAL=("ugadi","kalyanam","kalyanotsavam","brahmotsavam","rathotsavam","navaratri","navratri","shivarathri","shivaratri","vaikunta","dussehra","vijayadashami","deepavali","diwali","chandi homam","maharudram","karthika","kartik","anniversary celebrations",
       "janmashtami","janmastami","krishnashtami","gokulashtami","ganesh chaturthi","ganesha chaturthi",
       "vinayaka chaturthi","vinayaka chavithi","rama navami","ram navami","sri rama navami",
       "hanuman jayanti","hanuman jayanthi","hanumath jayanthi","sankranti","pongal","lohri",
       "guru purnima","guru poornima","shivaratri","skanda sasti","skanda shashti","tulasi vivah",
       "annakut","govardhan","onam","bonalu","bathukamma","raksha bandhan","akshaya tritiya",
       "mahotsav","utsavam","jayanti","jayanthi")

def fetch(url):
    parsed=urlsplit(url)
    if parsed.scheme!="https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Only HTTPS source URLs are allowed")
    req=Request(url,headers={"User-Agent":"Mozilla/5.0 (compatible; VihariCalendarHub/1.0)","Accept":"text/html,application/ld+json,*/*"})
    with urlopen(req,timeout=15) as response:
        data=response.read(MAX_BYTES+1)
    if len(data)>MAX_BYTES:
        raise ValueError("Source exceeds size limit")
    text=data.decode("utf-8","replace")
    from projects.challenge import is_bot_challenge
    if is_bot_challenge(text):
        raise ValueError("blocked: site served an anti-bot verification page instead of content")
    return text

class Collector(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.scripts=[]
        self._json=None
        self.lines=[]
        self.links=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=="script" and "ld+json" in a.get("type","").lower():
            self._json=[]
        if tag in ("p","li","br","h1","h2","h3"):
            self.lines.append("\n")
        if tag=="a" and a.get("href"):
            self.links.append(a["href"])
    def handle_data(self,data):
        if self._json is not None:
            self._json.append(data)
        else:
            self.lines.append(data)
    def handle_endtag(self,tag):
        if tag=="script" and self._json is not None:
            self.scripts.append("".join(self._json))
            self._json=None
        if tag in ("p","li","h1","h2","h3"):
            self.lines.append("\n")

def walk_events(obj):
    if isinstance(obj,list):
        for value in obj: yield from walk_events(value)
    elif isinstance(obj,dict):
        types=obj.get("@type",[])
        types=[types] if isinstance(types,str) else types
        if any(t.lower().endswith("event") for t in types if isinstance(t,str)):
            yield obj
        for k,v in obj.items():
            if isinstance(v,(dict,list)):
                yield from walk_events(v)

def read_iso(value):
    if not isinstance(value,str) or not value:
        raise ValueError("Missing start or end time")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}",value):
        return date.fromisoformat(value), True
    dt=datetime.fromisoformat(value.replace("Z","+00:00"))
    if dt.tzinfo is None:
        dt=dt.replace(tzinfo=TZ)
    return dt.astimezone(TZ), False

def normalize(event):
    title=str(event["title"]).strip()
    start,all_day=read_iso(event["start"])
    end_value=event.get("end")
    if not end_value:
        if all_day:
            end=start+timedelta(days=1)
        else:
            raise ValueError("Timed event without verified end")
    else:
        end,end_day=read_iso(end_value)
        if end_day!=all_day:
            raise ValueError("Mismatched start/end type")
    if end<=start:
        raise ValueError("Event must end after it starts")
    link=str(event.get("url",""))
    if link and urlsplit(link).scheme!="https":
        raise ValueError("Event source must be HTTPS")
    return dict(title=title,start=start,end=end,all_day=all_day,
                location=str(event.get("location","")),url=link,
                description=str(event.get("description","")),source=str(event.get("source","")),tentative=bool(event.get("tentative",False)))

def is_special_temple_event(corpus):
    corpus=corpus.lower()
    # "holi" is matched as a whole word so "holiday" closures never qualify.
    return any(k in corpus for k in SPECIAL) or re.search(r"\bholi\b",corpus) is not None


def auto_from_jsonld(url,kind,skipped=None):
    """Import JSON-LD events. Titles excluded by filters or invalid data are
    appended to ``skipped`` (when given) so coverage gaps stay visible."""
    parser=Collector()
    parser.feed(fetch(url))
    output=[]
    for raw in parser.scripts:
        try: data=json.loads(unescape(raw))
        except (ValueError,TypeError): continue
        for item in walk_events(data):
            try:
                title=str(item["name"])
                desc=str(item.get("description",""))
                loc=item.get("location",{})
                if isinstance(loc,list): loc=loc[0] if loc else {}
                if isinstance(loc,dict):
                    a=loc.get("address",{})
                    where=" ".join(str(v) for v in a.values()) if isinstance(a,dict) else str(a)
                    where=(str(loc.get("name",""))+" "+where).strip()
                else: where=str(loc)
                if not any(city in (where+" "+title).lower() for city in CITIES):
                    continue
                corpus=(title+" "+desc+" "+str(item.get("organizer",""))).lower()
                if kind=="arizona-telugu" and not any(k in corpus for k in TELUGU):
                    continue
                if kind=="phoenix-temples" and not is_special_temple_event(corpus):
                    if skipped is not None: skipped.append({"title":title[:120],"reason":"not a recognized festival/special event"})
                    continue
                end=item.get("endDate")
                if not end and not re.fullmatch(r"\d{4}-\d{2}-\d{2}",str(item["startDate"])):
                    # Organizer gave a start time but no end: use a labeled 1-hour window.
                    start,_=read_iso(item["startDate"])
                    end=(start+timedelta(hours=1)).isoformat()
                    desc=(desc[:600]+" End time not published; 1-hour calendar window only.").strip()
                event={"title":title,"start":item["startDate"],"end":end,
                       "location":where,"url":str(item.get("url",url)),"description":desc[:700],
                       "source":url}
                output.append(normalize(event))
            except (ValueError,TypeError,KeyError,OverflowError) as exc:
                if skipped is not None:
                    skipped.append({"title":str(item.get("name",""))[:120],"reason":"invalid event data: "+str(exc)[:80]})
                continue
    return output


def auto_from_ganapati(url,now):
    """Parse the official temple's 'Nov 21 - Event' announcements conservatively."""
    html=fetch(url)
    parser=Collector();parser.feed(html)
    content="\n".join(parser.lines)
    # The announcements omit years, so only use them while the page explicitly
    # identifies the same-year temple Panchangam; never roll stale events forward.
    if not re.search(r"\b"+str(now.year)+r"\s+Panchangam\b",content,re.I):
        raise ValueError("Cannot confirm calendar year from temple page")
    patterns=[
        ("Siva Annabhishekam","Maha Ganapati Temple — Siva Annabhishekam"),
        ("Samuhika Satyanarayana Vratha & Tulasi Kota Puja",
         "Maha Ganapati Temple — Samuhika Satyanarayana Vratha & Tulasi Kota Puja"),
        ("Ayyappa Mandala Puja","Maha Ganapati Temple — Ayyappa Mandala Puja")
    ]
    output=[]
    for event_text,title in patterns:
        # Exclude page's general service list; require explicit month and day.
        pattern=r"\b([A-Za-z]{3})\s+(\d{1,2})\s*[-–]\s*"+re.escape(event_text)
        for match in re.finditer(pattern,content,re.I):
            try:
                month=datetime.strptime(match.group(1),"%b").month
                year=now.year+1 if now.month==12 and month<now.month else now.year
                when=date(year,month,int(match.group(2)))
                if not now.date()<=when<=now.date()+timedelta(days=60):
                    continue
                output.append(normalize({
                    "title":title,"start":when.isoformat(),
                    "end":(when+timedelta(days=1)).isoformat(),
                    "location":"Maha Ganapati Temple of Arizona, 51293 W Teel Rd, Maricopa, AZ 85139",
                    "url":url,"description":"Date confirmed on temple's official events page. Time unpublished; verify before visiting. Maricopa City is outer metro.",
                    "source":"Maha Ganapati Temple of Arizona"}))
            except ValueError:
                continue
    return output

def parse_adot(news_page,now):
    homepage=Collector();homepage.feed(news_page)
    path=next((h for h in homepage.links if "/news/adots-weekend-freeway-travel-advisory-" in h.lower()),None)
    if not path:
        return [],"No current ADOT weekend advisory link found"
    url=urljoin("https://azdot.gov",path)
    if urlsplit(url).hostname!="azdot.gov":
        raise ValueError("ADOT link outside official domain")
    article=Collector(); article.feed(fetch(url))
    raw=" ".join("".join(article.lines).split())
    # Find the advisory date range in the official article, not the system clock.
    title_match=re.search(r"advisory\s*\(\s*([A-Za-z]{3,9})\.?\s*(\d{1,2})\s*[-–]\s*(\d{1,2})\s*\)",raw,re.I)
    if not title_match:
        raise ValueError("ADOT advisory date range not found; refusing guessed dates")
    month=datetime.strptime(title_match.group(1)[:3],"%b").month
    d1=int(title_match.group(2))
    year=now.year
    # Year transition: a December page can be checked in January.
    if now.month==1 and month==12: year-=1
    if now.month==12 and month==1: year+=1
    first=date(year,month,d1)
    day_by_name={}
    for i in range(5):
        d=first+timedelta(days=i)
        day_by_name[d.strftime("%a").lower()]=d
    time_re=re.compile(r"(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)\s*(Fri|Sat|Sun|Mon|Tue|Wed|Thu)\b",re.I)
    output=[]
    for line in "".join(article.lines).splitlines():
        s=" ".join(line.split())
        if not re.search(r"\bclosed\b",s,re.I):
            continue
        matches=list(time_re.finditer(s))
        if len(matches)<2:
            continue
        def convert(m):
            day=day_by_name.get(m.group(4).lower())
            if day is None: raise ValueError("Weekday not in advisory")
            hour=int(m.group(1))%12+(12 if m.group(3).lower().startswith("p") else 0)
            return datetime(day.year,day.month,day.day,hour,int(m.group(2) or 0),tzinfo=TZ)
        try:
            start=convert(matches[0]);end=convert(matches[1])
            if end<=start: continue
        except (ValueError,OverflowError):
            continue
        head=s[:matches[0].start()].strip(" :-,.;")
        if not re.search(r"\b(?:I-\d+|Loop\s+\d+|SR\s+\d+|US\s+\d+)\b",head,re.I):
            continue
        output.append(normalize({"title":"ADOT closure: "+head[:140],
            "start":start.isoformat(),"end":end.isoformat(),"location":"Phoenix metro, Arizona",
            "url":url,"description":s[:950]+" | Dates/times may change; check ADOT/AZ511 before travel.",
            "source":"Arizona Department of Transportation"}))
    if not output:
        return [],"Advisory found but no precisely timed full closures parsed"
    return output,f"{len(output)} timed closures extracted from {url}"

def auto_from_wzdx(now):
    """Read official AZ511 WZDx public data, accepting only verified nearby closures."""
    url="https://az511.com/api/wzdx"
    req=Request(url,headers={"User-Agent":"VihariCalendarHub/1.0","Accept":"application/json"})
    with urlopen(req,timeout=25) as response:
        blob=response.read(20000001)
    if len(blob)>20000000: raise ValueError("AZ511 data exceeds 20MB")
    data=json.loads(blob)
    if data.get("type")!="FeatureCollection": raise ValueError("Unexpected AZ511 data format")
    results=[]
    for feature in data.get("features",[]):
        try:
            props=feature["properties"];core=props.get("core_details") or {}
            if not isinstance(core,dict):continue
            # WZDx v4 date/verification fields are feature properties;
            # older deployments may nest them under core_details.
            a=props.get("start_date") or core.get("start_date")
            b=props.get("end_date") or core.get("end_date")
            if not a or not b:continue
            start,day1=read_iso(a);end,day2=read_iso(b)
            if day1 or day2 or end<=start or end<now-timedelta(hours=12) or start>now+timedelta(days=35) or end-start>timedelta(days=7):continue
            start_verified=props.get("is_start_date_verified",core.get("is_start_date_verified",False))
            end_verified=props.get("is_end_date_verified",core.get("is_end_date_verified",False))
            if start_verified is not True or end_verified is not True:continue
            roads=core.get("road_names") or props.get("road_names") or []
            name="; ".join(str(x) for x in roads[:2]) if isinstance(roads,list) else str(roads)
            desc=str(core.get("description") or props.get("description") or "")
            impact=props.get("vehicle_impact",core.get("vehicle_impact",""))
            if impact!="all-lanes-closed" and "full closure" not in (name+" "+desc).lower():continue
            if not re.search(r"\b(?:I-\d+|Loop\s+\d+|SR\s+\d+|US\s+\d+)\b",name+" "+desc,re.I):continue
            def coords(value):
                if isinstance(value,list):
                    if len(value)>1 and isinstance(value[0],(int,float)) and isinstance(value[1],(int,float)):
                        yield value[0],value[1]
                    else:
                        for node in value:yield from coords(node)
            if not any(-113.1<=lon<=-111 and 32.8<=lat<=34 for lon,lat in coords((feature.get("geometry") or {}).get("coordinates",[]))):continue
            results.append(normalize({"title":"AZ511 closure: "+name[:130],"start":start.isoformat(),"end":end.isoformat(),"location":name+", Phoenix metro, AZ","url":"https://az511.gov/","description":desc[:800]+" Verify with AZ511 before travel.","source":url}))
        except (KeyError,TypeError,ValueError,OverflowError):continue
    return results

def esc(text):
    return str(text).replace("\\","\\\\").replace("\n","\\n").replace(",","\\,").replace(";","\\;").replace("\r","")

def fold(line):
    parts=[];cur=""
    for ch in line:
        candidate=cur+ch
        if len(candidate.encode("utf-8"))> (74 if parts else 75):
            parts.append(cur)
            cur=" "+ch
        else:
            cur=candidate
    parts.append(cur)
    return "\r\n".join(parts)+"\r\n"

def ics(name,slug,events,now):
    lines=["BEGIN:VCALENDAR","VERSION:2.0","PRODID:-//Vihari Calendar Hub//Verified Events//EN",
           "CALSCALE:GREGORIAN","METHOD:PUBLISH","X-WR-CALNAME:"+esc(name),
           "X-WR-TIMEZONE:America/Phoenix","X-VIHARI-GENERATED-UTC:"+now.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ"),"REFRESH-INTERVAL;VALUE=DURATION:PT12H"]
    unique={}
    for e in events:
        key=(e["title"].casefold(),str(e["start"]))
        if key not in unique: unique[key]=e
    for e in sorted(unique.values(),key=lambda e:str(e["start"])):
        ident=hashlib.sha256((slug+"|"+e["title"].casefold()+"|"+str(e["start"])).encode()).hexdigest()[:24]
        if e["all_day"]:
            start="DTSTART;VALUE=DATE:"+e["start"].strftime("%Y%m%d")
            end="DTEND;VALUE=DATE:"+e["end"].strftime("%Y%m%d")
        else:
            start="DTSTART:"+e["start"].astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
            end="DTEND:"+e["end"].astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
        lines.extend(["BEGIN:VEVENT","UID:"+ident+"@vihari-calendar-hub",
          "DTSTAMP:"+now.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ"),
          "SUMMARY:"+esc(e["title"]),start,end,
          "DESCRIPTION:"+esc((e.get("description","")+" Source: "+e.get("source","")).strip()),
          "LOCATION:"+esc(e.get("location","")),
          "URL:"+e.get("url",""),"STATUS:"+("TENTATIVE" if e.get("tentative") else "CONFIRMED"),"END:VEVENT"])
    lines.append("END:VCALENDAR")
    return "".join(fold(line) for line in lines).encode("utf-8")

def build(out,now=None,network=True):
    now=now or datetime.now(TZ)
    out=Path(out); out.mkdir(parents=True,exist_ok=True)
    report={}
    for slug in SLUGS:
        manifest=json.loads((ROOT/slug/"project.json").read_text(encoding="utf-8"))
        events=[]
        for event in manifest["events"]:
            events.append(normalize(event))
        discovered=0; errors=[]; attempted=0; accessible=0
        temple_audit=[]; temple_review=[]
        telugu_audit=None; workday_audit=None; road_checks=[]; known_blocked=[]
        if network and slug=="arizona-telugu":
            from projects.source_audits import audit_telugu
            telugu_audit=audit_telugu(manifest["sources"],now)
            (out/"telugu-review.json").write_text(
                json.dumps(telugu_audit,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
            for x in telugu_audit["source_audits"]:
                if x["status"] in ("error","blocked","partial"):
                    errors.append("Telugu "+x["name"]+": "+("; ".join(x["warnings"]) or x["status"])[:150])
        if network and slug=="workday-releases":
            from projects.source_audits import audit_workday
            workday_audit=audit_workday(manifest["sources"],manifest["events"],now)
            (out/"workday-review.json").write_text(
                json.dumps(workday_audit,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
            for x in workday_audit["source_audits"]:
                if x["status"] not in ("accessible",):
                    errors.append("Workday "+x["name"]+": "+("; ".join(x["warnings"]) or x["status"])[:150])
            if workday_audit["date_differences"]:
                errors.append("Workday institutional milestone dates differ from curated calendar; human review required")
        if network and slug=="phoenix-temples":
            from projects.temple_extraction import scan_source
            for src in manifest["sources"]:
                audit=scan_source(src,now)
                temple_audit.append(audit)
                temple_review.extend(audit.get("candidates",[]))
                if audit["status"] in ("blocked","error","partial") and not src.get("optional",False):
                    errors.append("Temple source "+src["name"]+": "+
                                  ("; ".join(audit.get("warnings",[])) or audit["status"])[:180])
        if network and slug in ("arizona-telugu","phoenix-temples"):
            for source in manifest["sources"]:
                importer=source.get("import")
                if importer not in ("jsonld","ganapati_html","ekta_html","hanuman_html","lalitha_html"):
                    continue
                attempted+=1
                try:
                    if importer in ("hanuman_html","lalitha_html") and slug=="phoenix-temples":
                        from projects.dated_temple_events import import_dated_temple
                        result=import_dated_temple(source,now)
                        newer=result["events"]
                        # Record source-level parser assessment; do not call an
                        # empty but stale schedule a successful event import.
                        audit_row=next((x for x in temple_audit if x["name"]==source["name"]),None)
                        if audit_row is not None:
                            audit_row["dated_schedule_status"]=result["status"]
                            audit_row["latest_explicit_event_date"]=result["latest_date"]
                            audit_row["dated_entries_found"]=result["dated_count"]
                            audit_row["auto_published"]=len(newer)
                            audit_row["warnings"].extend(result["warnings"])
                            if result["status"] in ("outdated_schedule","no_dated_events"):
                                audit_row["status"]="outdated" if result["status"]=="outdated_schedule" else "incomplete"
                        for warning in result["warnings"]:
                            errors.append("Temple dated schedule "+source["name"]+": "+warning)
                    elif importer=="ganapati_html" and slug=="phoenix-temples":
                        newer=auto_from_ganapati(source["url"],now)
                    elif importer=="ekta_html" and slug=="phoenix-temples":
                        from projects.ekta_events import auto_from_ekta
                        newer=auto_from_ekta(source["url"],now,fetch)
                    elif importer=="jsonld":
                        skipped=[]
                        newer=auto_from_jsonld(source["url"],slug,skipped)
                        audit_row=next((x for x in temple_audit if x["name"]==source["name"]),None)
                        if audit_row is not None:
                            audit_row["structured_events_imported"]=len(newer)
                            audit_row["structured_events_skipped"]=skipped[:40]
                    else:
                        continue
                    events.extend(newer);discovered+=len(newer);accessible+=1
                except Exception as exc:
                    errors.append(source["url"]+": "+str(exc)[:100])
                    if slug=="phoenix-temples" and importer in ("hanuman_html","lalitha_html"):
                        audit_row=next((x for x in temple_audit if x["name"]==source["name"]),None)
                        if audit_row is not None:
                            audit_row["status"]="blocked" if "403" in str(exc) else "error"
                            audit_row["dated_schedule_status"]="import_failed"
                            audit_row["warnings"].append("Dedicated event importer failed: "+str(exc)[:150])
        if network and slug=="phoenix-road-closures":
            attempted+=1
            try:
                newer=auto_from_wzdx(now)
                accessible+=1
                events.extend(newer);discovered+=len(newer)
                road_checks.append({"name":"AZ511 WZDx open data","url":"https://az511.com/api/wzdx",
                                    "status":"accessible","eligible_closures":len(newer)})
                if not newer: errors.append("AZ511: no independently verified new full freeway closures")
            except Exception as exc:
                road_checks.append({"name":"AZ511 WZDx open data","url":"https://az511.com/api/wzdx",
                                    "status":"blocked" if "403" in str(exc) else "error",
                                    "warning":str(exc)[:150]})
                errors.append("AZ511 WZDx: "+str(exc)[:160])
            # AZ511 developer Events API: richer than WZDx, needs the
            # AZ511_API_KEY secret. Missing key is a note, not a warning.
            from projects.az511_events import auto_from_az511, NotConfigured, API_URL as AZ511_API
            attempted+=1
            try:
                newer,checked=auto_from_az511(now,normalize)
                accessible+=1
                events.extend(newer);discovered+=len(newer)
                road_checks.append({"name":"AZ511 Events API (developer key)","url":AZ511_API,
                                    "status":"accessible","records_checked":checked,
                                    "eligible_closures":len(newer)})
                az511_api_state="active"
            except NotConfigured:
                road_checks.append({"name":"AZ511 Events API (developer key)","url":AZ511_API,
                                    "status":"not_configured",
                                    "note":"Add the AZ511_API_KEY repository secret to enable."})
                az511_api_state="not_configured"
            except Exception as exc:
                road_checks.append({"name":"AZ511 Events API (developer key)","url":AZ511_API,
                                    "status":"blocked" if "401" in str(exc) or "403" in str(exc) else "error",
                                    "warning":str(exc)[:150]})
                errors.append("AZ511 Events API: "+str(exc)[:160])
                az511_api_state="error"
            attempted+=1
            try:
                news=fetch("https://azdot.gov/adot-news")
                accessible+=1
                newer,info=parse_adot(news,now)
                events.extend(newer);discovered+=len(newer)
                road_checks.append({"name":"ADOT weekend advisory","url":"https://azdot.gov/adot-news",
                                    "status":"accessible","eligible_closures":len(newer),
                                    "note":info})
                if not newer: errors.append(info)
            except Exception as exc:
                road_checks.append({"name":"ADOT weekend advisory","url":"https://azdot.gov/adot-news",
                                    "status":"blocked" if "403" in str(exc) else "error",
                                    "warning":str(exc)[:150]})
                if "403" in str(exc):
                    known_blocked.append("ADOT weekend advisory")
                else:
                    errors.append("ADOT advisory: "+str(exc)[:130])
            # Register the official SR 51 restrictions page as a third
            # independently checked source, even when ADOT blocks automated fetches.
            attempted+=1
            sr51_url="https://azdot.gov/current-and-upcoming-sr-51-closures-and-restrictions"
            try:
                page=fetch(sr51_url)
                accessible+=1
                road_checks.append({"name":"ADOT SR 51 restrictions","url":sr51_url,
                                    "status":"accessible","candidate_page_bytes":len(page),
                                    "note":"Reference-only verification; no event dates inferred"})
            except Exception as exc:
                road_checks.append({"name":"ADOT SR 51 restrictions","url":sr51_url,
                                    "status":"blocked" if "403" in str(exc) or "429" in str(exc) else "error",
                                    "warning":str(exc)[:150]})
                if "403" in str(exc):
                    known_blocked.append("ADOT SR 51 restrictions")
                else:
                    errors.append("ADOT SR 51 reference: "+str(exc)[:130])
            (out/"road-audit.json").write_text(json.dumps({
                "generated_utc":now.astimezone(UTC).isoformat(),
                "source_audits":road_checks,"registered_sources":len(manifest["sources"]),
                "checked_sources":len(road_checks),
                "warnings":errors,
                "notes":[("AZ511 Events API (developer key) is active alongside keyless WZDx."
                          if az511_api_state=="active" else
                          "AZ511 Events API needs the AZ511_API_KEY secret; keyless WZDx is the automatic source."),
                         "A valid calendar does not prove road data completeness. Check AZ511 before driving."],
                "automatic_events_found":discovered,
            },indent=2)+"\n",encoding="utf-8")
        if slug=="workday-releases":
            from projects.workday_recurrences import build_workday_events
            calendar_checkpoints=build_workday_events(manifest["events"],now)
            events.extend(normalize(item) for item in calendar_checkpoints)
            notes_for_workday=f"{len(calendar_checkpoints)} source-labeled schedule checks and planning milestones generated"
        if slug=="phoenix-temples" and manifest.get("regular_schedules"):
            from projects.temple_recurrences import build_regular_events
            regular=build_regular_events(manifest["regular_schedules"],now)
            events.extend(normalize(item) for item in regular)
        # Published subscriptions contain current or future events only. Historical
        # audit records remain in project.json, not on subscribers' calendars.
        def still_relevant(event):
            finish=(datetime.combine(event["end"],datetime.min.time(),tzinfo=TZ)
                    if event["all_day"] else event["end"])
            return finish>now-timedelta(hours=1)
        events=[e for e in events if still_relevant(e)]
        pre_dedup_events=list(events)
        unique={(e["title"].casefold(),str(e["start"])):e for e in events}
        events=list(unique.values())
        notes=[]
        if not events:
            notes.append("No verified current or upcoming events; an empty ICS is intentional.")
        if slug=="workday-releases":
            notes.append(notes_for_workday)
            notes.append("Wednesday/Friday entries are recurring CHECK reminders, not verified publications or refreshes.")
            notes.append("Preview milestone estimates use a five-week planning window; tenant Community verification is still required.")
            notes.append("Future Workday milestones remain tentative; official authenticated Workday Community verification is not available.")
            if workday_audit:
                notes.append("Institution-published release dates cross-checked; differences appear in workday-review.json.")
        discovery=sum(x.get("import")=="discovery" for x in manifest["sources"])
        if discovery and slug=="phoenix-temples":
            notes.append(str(discovery)+" directory sources are manual discovery references, not automatically extracted.")
        if telugu_audit:
            notes.append("All registered Telugu source pages checked with bounded HTML/PDF/flyer extraction; candidates require verification.")
        if road_checks:
            notes.append("Road source status is in road-audit.json; keyless AZ511 WZDx is the automatic fallback.")
        if known_blocked:
            notes.append("Known block: ADOT refuses automated requests from GitHub (HTTP 403) for "+
                         ", ".join(known_blocked)+"; still retried daily, and AZ511 WZDx is the active source.")
        if network and slug in ("arizona-telugu","phoenix-temples") and not discovered:
            notes.append("Accessible event pages yielded no new qualifying structured events.")
        if slug=="phoenix-temples" and network:
            notes.append("PDF, image and HTML review candidates are not auto-published without organizer corroboration.")
        content=ics(manifest["name"],slug,events,now)
        (out/(slug+".ics")).write_bytes(content)
        reconciliation=None
        if slug=="phoenix-temples":
            from projects.temple_reconciliation import reconcile
            reconciliation=reconcile(
                manifest,content,now,
                source_audits=temple_audit if network else [],
                input_events=pre_dedup_events)
            (out/"temple-reconciliation.json").write_text(
                json.dumps(reconciliation,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
            if network and not reconciliation["verified_passed"]:
                errors.append("Temple verified-source reconciliation FAILED: "+
                              str(reconciliation["verified_failures"])+
                              " missing, duplicate or time-conflicting events")
        if slug=="phoenix-temples":
            (out/"temple-review.json").write_text(json.dumps({
                "generated_utc":now.astimezone(UTC).isoformat(),
                "requires_human_review":True,
                "note":"OCR, PDF and unstructured HTML may misassociate dates. Nothing in this file was auto-published to ICS.",
                "registered_sources":len(manifest["sources"]),
                "source_audits":temple_audit,
                "reconciliation_report":"temple-reconciliation.json",
                "verified_reconciliation_passed":reconciliation["verified_passed"],
                "verified_reconciliation_failures":reconciliation["verified_failures"],
                "candidates":temple_review[:120]
            },ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        extended=(telugu_audit or workday_audit or None)
        source_rows=(temple_audit if slug=="phoenix-temples" else
                     extended["source_audits"] if extended else road_checks)
        processed=(len(source_rows) if network and source_rows else attempted)
        reachable=(sum(r["status"] not in ("blocked","error","unverified","incomplete","not_configured") for r in source_rows)
                   if network and source_rows else accessible)
        pdf_count=sum(r.get("pdf_scanned",0) for r in source_rows)
        pdf_ocr=sum(r.get("pdf_pages_ocr",0) for r in source_rows)
        flyer_ocr=sum(r.get("images_ocr",0) for r in source_rows)
        review_count=(len(telugu_audit["candidates"]) if telugu_audit else
                      len(temple_review) if slug=="phoenix-temples" else
                      len(workday_audit["date_differences"]) if workday_audit else 0)
        report[slug]={"events":content.count(b"BEGIN:VEVENT"),"auto_discovered":discovered,
            "source_checks":processed,
            "sources_accessible":reachable,
            "source_registry_total":len(manifest["sources"]),
            "pdf_files_extracted":pdf_count,
            "pdf_pages_ocr":pdf_ocr,
            "flyer_images_ocr":flyer_ocr,
            "review_candidates":review_count,
            "verified_reconciliation_passed":reconciliation["verified_passed"] if reconciliation else None,
            "verified_reconciliation_failures":reconciliation["verified_failures"] if reconciliation else None,
            "manual_discovery_sources":(0 if telugu_audit or workday_audit else discovery),
            "warnings":errors,"notes":notes,
            "generated_utc":now.astimezone(UTC).isoformat()}
        print(slug,report[slug])
    # Fifth independent source-backed feed; other four generators are unchanged.
    from projects.stadium_events import build as build_stadium
    report["state-farm-stadium"]=build_stadium(out, ROOT/"state-farm-stadium"/"project.json", now=now, network=network)
    (out/"source-status.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    return report

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--out",default="dist/feeds")
    p.add_argument("--offline",action="store_true")
    args=p.parse_args()
    build(args.out,network=not args.offline)
