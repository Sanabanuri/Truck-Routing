# ADR-0004: Hourly trip monitoring and change-based alerts

- Status: Accepted
- Date: 2026-12-24

## Context

A trip planned on Monday for Wednesday is scored on Monday's forecast. Fog over the motorway or a
dust storm often appears in the forecast only 12–24 hours ahead. Phase 3's gate is that an alert
reaches people within 15 minutes of a trip's risk changing. Three questions follow: when to re-check,
what counts as a change, and how to tell people without training them to ignore us.

## Decision

1. **Re-check hourly, near the trip.** Celery beat runs `alerts.recheck_due_trips` every hour. A trip is
   due when it is planned and leaves within 48 h, or is on the road (up to 23 h after departure), and was
   last checked over an hour ago. Each trip is re-planned by its own task (rate-limited, one at a time
   per trip by a cache lock), so one slow provider can't hold the others.
2. **Watch the road ahead, not the whole trip.** A plan's summary now holds `watch`: the worst checkpoint
   still ahead of now on the chosen route, with its km, time, zone and hazards. Rain that already passed
   behind a moving truck is not news.
3. **Alert on a change of level, not on a level.** An alert is raised when the risk ahead rises to
   Moderate or worse, or when it falls from High or worse to below High. The first plan of a trip raises
   nothing (the planner already showed it). The same kind and level is not repeated within 3 hours.
4. **Channels by role.** Owners, dispatchers and safety officers get an in-app notification (bell and
   Alerts page) for every alert, and email when it reaches their chosen level (default High). Drivers get
   WhatsApp (High or worse, and "eased"), only with recorded consent; see [whatsapp.md](../whatsapp.md).
   Email and WhatsApp are sent by retried tasks after the database commit, each recorded as a `Delivery`.
5. **Driver screen as an installable web app.** `/driver` shows a driver's own trips, the risk ahead in
   plain advice, and big Start / Arrived buttons. It keeps a copy of its last trip list for weak signal.
   A service worker caches only the app shell and hashed assets, never `/api/` responses.

## Consequences

- Alerts arrive at most about an hour after the forecast changes (beat interval), plus planning time.
  Shortening the interval is a setting, at the cost of more weather and routing calls.
- Every re-check is a full re-plan: on the free Open-Meteo tier a fleet of a few hundred active trips
  is the practical ceiling before rate limits; caching per 0.1° cell softens it.
- Without a beat process (e.g. Render's free plan) nothing re-checks by itself; run
  `python manage.py recheck_trips` from a cron job instead.

## Alternatives considered

- **Alert on any High trip, every hour.** Simple, but a week of fog would send dozens of identical
  messages; people mute that.
- **Push notifications (Web Push) now.** Worth adding, but iOS needs the app installed to the home
  screen first and the VAPID setup adds keys to manage. In-app, email and WhatsApp cover the pilot.
- **SMS instead of WhatsApp.** Costlier per message in Pakistan and the Gulf, and drivers already use
  WhatsApp all day.
