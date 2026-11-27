"""Rolling calendar entries for a temple's published *regular* weekly schedule.

Each schedule in project.json ``regular_schedules`` repeats what the temple's
own website states as an ongoing service (for example "Every Tuesday 7:00 PM").
Entries are expanded into concrete dates over a short rolling horizon, are
always marked TENTATIVE, and say plainly that they come from the usual weekly
schedule, not from a dated announcement. Dated announcements are published
alongside them; a regular service is never hidden because a festival is listed.
"""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/Phoenix")
HORIZON_DAYS = 56
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def _nth_weekday_of_month(day):
    return (day.day - 1) // 7 + 1


def _parse_time(value):
    hour, minute = (int(x) for x in value.split(":"))
    return time(hour, minute)


def build_regular_events(schedules, now, *, horizon_days=HORIZON_DAYS):
    """Expand regular schedules into raw event dicts for ``normalize``."""
    today = now.date() if isinstance(now, datetime) else now
    last = today + timedelta(days=horizon_days)
    out = []
    for sched in schedules:
        weekday = WEEKDAYS.index(sched["weekday"].lower())
        weeks = set(sched.get("weeks_of_month", []))
        day = today + timedelta(days=(weekday - today.weekday()) % 7)
        while day <= last:
            if not weeks or _nth_weekday_of_month(day) in weeks:
                out.append(_entry(sched, day))
            day += timedelta(days=7)
    return out


def _entry(sched, day):
    note = (f"Regular weekly service from the temple's published schedule "
            f"({sched['schedule_text']}). Not a dated announcement; holidays or "
            f"special programs can change it.")
    raw = {
        "title": sched["title"] + " (weekly schedule)",
        "location": sched["location"],
        "url": sched["url"],
        "source": sched["source"] + " — regular weekly schedule",
        "tentative": True,
    }
    if sched.get("start_time"):
        start = datetime.combine(day, _parse_time(sched["start_time"]), TZ)
        raw["start"] = start.isoformat()
        if sched.get("end_time"):
            raw["end"] = datetime.combine(day, _parse_time(sched["end_time"]), TZ).isoformat()
            note += " Start and end times are from the temple."
        else:
            minutes = int(sched.get("display_minutes", 60))
            raw["end"] = (start + timedelta(minutes=minutes)).isoformat()
            note += (f" Start time is from the temple; the {minutes}-minute length is a "
                     f"calendar display window only, not a confirmed end time.")
    else:
        raw["start"] = day.isoformat()
        raw["end"] = (day + timedelta(days=1)).isoformat()
        note += " The temple does not publish a time for this service; check before attending."
    raw["description"] = note
    return raw
