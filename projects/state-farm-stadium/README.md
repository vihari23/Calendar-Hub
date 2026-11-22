# State Farm Stadium public events calendar

This fifth independent ICS calendar feeds the existing Vihari Calendar Hub without changing any other feed's schedule or parsing logic.

- **Subscribe:** https://vihari23.github.io/Calendar-Hub/feeds/state-farm-stadium.ics
- **Source:** https://www.statefarmstadium.com/events and official detail pages
- **Scope:** live concerts, expos, college football, WWE, Supercross, Monster Jam, family and community events. Arizona Cardinals fixtures, tailgates, stadium tours and parking-only products are excluded.
- **Source-aware refresh:** Existing daily Hub publishing workflow, 09:30 America/Phoenix (16:30 UTC), with also push and manual dispatch. Official source index and detail pages checked with bounded retries; the curated verified ledger remains if websites fail. Structured warnings are exported to feeds/stadium-audit.json.
- **Event quality:** dates and times must come from the official event listing. Unknown starts are marked as date-only (not necessarily all-day events), and unknown finishes have no DTEND. Stable URL+date UIDs prevent duplicates on refresh.
- **Integrity:** official hostname allowlist, year checks, date parsing and weekday consistency, Cardinals exclusion, timezone conversion, RFC5545 CRLF/75-octet folding, tests for the public ICS and event counts.
- **Limits:** official index may hide future events under "Load More"; PDF and image links are flagged for review, not blindly extracted. Inspect audit warnings for missing years, inaccessible details, event corrections and index gaps.
- **Change policy:** updates to dates and times discovered on the official page take precedence for the same URL/date. Manual ledger reconciliations are required for cancellations, reschedules, and source removals that cannot be safely inferred from the index.
