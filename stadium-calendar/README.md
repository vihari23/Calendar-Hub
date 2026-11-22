# State Farm Stadium events (no Arizona Cardinals games)

**This is a separate preview; the Calendar Hub main branch has not been changed.**

Preview ICS: https://raw.githubusercontent.com/vihari23/Calendar-Hub/stadium-events-preview/stadium-calendar/state-farm-stadium.ics

Official source: https://www.statefarmstadium.com/events. Every event has its official detail URL in events.json. Ten source-listed event entries between November 21, 2026 and May 8, 2027 are included. No Cardinals games, parking-only listings, tailgates or tours.

Safeguards reused from the other calendar projects: source-linked event ledger, exact date and Phoenix timezone, stable UIDs and deduplication by event URL + date, strict exclusion checks, no invented event times, valid CRLF ICS and 75-character folded lines. Unknown starts are date-only reminders; unknown finishes have no DTEND. Review PDF/image flyers instead of guessing information. The independent downloadable development bundle provided in chat contains source auditing and tests.

**Preview is static**, not auto-refreshing yet. The existing Calendar Hub daily workflow can be extended to refresh, reconcile and audit these events only after approval. Nothing was added to the main hub's configured feeds or widgets.
