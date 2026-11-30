"""AZ511 developer Events API importer (needs a free developer key).

Endpoint and fields follow https://az511.com/help/endpoint/event:
GET https://az511.com/api/v2/get/event?key=...&format=json returns a JSON
array of events with Unix-time StartDate/PlannedEndDate, IsFullClosure,
EventType (roadwork, closures, accidentsAndIncidents), RoadwayName,
DirectionOfTravel, Description, Latitude and Longitude.

Only planned full closures on Phoenix-metro freeways are published, using the
same time window as the keyless WZDx importer. The key is never written to
logs, errors or output files.
"""
from datetime import datetime, timedelta, timezone
import json
import os
import re
from urllib.parse import urlencode
from urllib.request import Request, urlopen

API_URL = "https://az511.com/api/v2/get/event"
PUBLIC_URL = "https://az511.com/"
KEY_ENV = "AZ511_API_KEY"
MAX_BYTES = 20_000_000
PLANNED_TYPES = ("roadwork", "closures")
HIGHWAY = re.compile(r"\b(?:I-\d+|Loop\s+\d+|L-?\d{3}|SR[-\s]?\d+|US[-\s]?\d+)\b", re.I)


class NotConfigured(Exception):
    """No developer key is available in the environment."""


def api_key():
    key = (os.environ.get(KEY_ENV) or "").strip()
    if not key:
        raise NotConfigured(KEY_ENV + " is not set")
    return key


def _redact(text, key):
    return str(text).replace(key, "***") if key else str(text)


def _download(key):
    url = API_URL + "?" + urlencode({"key": key, "format": "json"})
    req = Request(url, headers={"User-Agent": "VihariCalendarHub/1.0", "Accept": "application/json"})
    with urlopen(req, timeout=25) as response:
        blob = response.read(MAX_BYTES + 1)
    if len(blob) > MAX_BYTES:
        raise ValueError("AZ511 events exceed 20MB")
    return blob


def _epoch(value, tz):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        raise ValueError("missing Unix time")
    if value > 1e11:  # tolerate milliseconds
        value = value / 1000
    return datetime.fromtimestamp(value, timezone.utc).astimezone(tz)


def parse_events(data, now, normalize):
    """Return (events, records_checked) from a decoded AZ511 events payload."""
    if not isinstance(data, list):
        raise ValueError("Unexpected AZ511 events format")
    results = []
    for item in data:
        try:
            if not isinstance(item, dict):
                continue
            if item.get("IsFullClosure") is not True:
                continue
            if str(item.get("EventType", "")).strip().lower() not in PLANNED_TYPES:
                continue
            start = _epoch(item.get("StartDate"), now.tzinfo)
            end = _epoch(item.get("PlannedEndDate"), now.tzinfo)
            if (end <= start or end < now - timedelta(hours=12)
                    or start > now + timedelta(days=35) or end - start > timedelta(days=7)):
                continue
            lat, lon = float(item.get("Latitude")), float(item.get("Longitude"))
            if not (-113.1 <= lon <= -111 and 32.8 <= lat <= 34):
                continue
            road = str(item.get("RoadwayName") or "").strip()
            desc = str(item.get("Description") or "").strip()
            if not road or not HIGHWAY.search(road + " " + desc):
                continue
            direction = str(item.get("DirectionOfTravel") or "").strip()
            if direction.lower() in ("", "unknown"):
                direction = ""
            label = (road + " " + direction).strip()
            results.append(normalize({
                "title": "AZ511 closure: " + label[:130],
                "start": start.isoformat(),
                "end": end.isoformat(),
                "location": road + ", Phoenix metro, AZ",
                "url": PUBLIC_URL,
                "description": desc[:800] + " Verify with AZ511 before travel.",
                "source": "AZ511 Events API",
            }))
        except (KeyError, TypeError, ValueError, OverflowError, OSError):
            continue
    return results, len(data)


def auto_from_az511(now, normalize, key=None, download=_download):
    """Fetch and filter AZ511 events. Raises NotConfigured when no key is set."""
    key = key or api_key()
    try:
        data = json.loads(download(key))
        return parse_events(data, now, normalize)
    except NotConfigured:
        raise
    except Exception as exc:  # re-raise without the key in the message
        raise ValueError(_redact(exc, key)[:200]) from None
