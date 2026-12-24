# ADR-0008: Morning digest, driver reports, truck bans, PDF, API and webhooks, help

- Status: Accepted
- Date: 2026-12-24

## Context

After the Must items, the plan's Should list was still open: a morning corridor digest, incident
reports from drivers, city truck time windows, a PDF report, a public API with webhooks, and a help
centre. Each touches data that belongs to one company, and two of them (the API and webhooks) open new
ways in and out of the system.

## Decision

1. **Morning digest.** A Celery beat task runs hourly and sends each company's digest when its local
   clock reaches `DIGEST_HOUR`. A `Digest` row per company per day is created *before* sending, under a
   unique constraint, so two workers or a retry can't send it twice. Trips not yet checked are listed
   as such rather than shown as low risk. Each person can turn it off (`AlertPreference.digest`).
2. **Driver reports.** Only the trip's driver (or a dispatcher) can report, only while the trip is in
   progress, rate-limited per person. Notes are plain text with a length cap. A report is *not* a
   closure: staff publish one as a 12-hour `RoadClosure` from the admin after checking it, so a single
   mistaken tap can't reroute the fleet.
3. **City truck bans.** `TruckTimeWindow` rows are staff-only and require a `source`. None are bundled:
   the rules change and a wrong one would send trucks into a fine. A route is checked against windows
   within reach of its bounding box; a hit adds a notice with the time the truck would be inside. It
   does not change the ranking: the time can usually be moved, the road usually can't.
4. **PDF report.** reportlab with core fonts (no font files to ship), every value escaped, rows capped
   at 500, same permission, plan feature and throttle as the CSV. Pillow arrives with reportlab; we
   never open uploaded images, so GHSA-rr9w-vmjp-9cg9 (ImageMath) doesn't reach us and is ignored in
   CI with that reason until a fixed release exists.
5. **API keys.** `lc_<prefix>_<secret>`, shown once, stored as SHA-256 (a random 32-byte secret needs
   no slow hash). Read or write access. The public API (`/api/v1/`) accepts *only* keys, never the
   session cookie, so it needs no CSRF and a browser tab can't be used against it. Every query is
   filtered by the key's company. Revoking is immediate. The plan feature is checked on every request.
6. **Webhooks.** Outbound requests are the SSRF risk:
   - https only, port 443 or 8443, no credentials in the URL, no IP literals, no local hostnames;
   - every resolved address must be public; the connection then goes to that exact IP with SNI and
     certificate checks for the hostname, so DNS can't change between check and connect;
   - no redirects, 5 s connect / 10 s read, at most 16 KB of the reply read;
   - checked when saved and again before every delivery.
   Payloads are signed (`t=…,v1=HMAC-SHA256("t." + body)`) so receivers can verify and reject replays.
   Events are queued after the database commit; failures back off for about an hour; 15 in a row
   switch the webhook off so a dead endpoint doesn't cost workers forever.
7. **Help.** Static articles bundled with the app in all three languages: nothing to host, works for
   signed-out visitors, and stays in step with releases.

## Consequences

- Owners can connect a TMS or ERP without sharing a password, and see each key's last use.
- New staff work: entering truck-ban rules and reviewing driver reports.
- Digest and alert emails are still English only.
- Not done from the Could list: fuel stations and rest areas, border wait times.
