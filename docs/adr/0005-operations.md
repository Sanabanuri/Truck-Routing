# ADR-0005: Operations: activity log, safety approval, road closures, staff admin

- Status: Accepted
- Date: 2026-12-24

## Context

Phase 4 turns the planner into something a fleet runs its day on. A safety manager has to show who
changed a trip and who let a risky one leave. Dispatch needs one screen for the day. Roads close for fog
or protests in ways no forecast shows. We need a way to enter those closures without giving staff
database access. Each choice below either holds customer data or controls what the planner recommends,
so each one fails closed.

## Decision

1. **An append-only activity log, written by the views.** `audit.AuditEvent` (one table, scoped to a company
   like every tenant model) records the actor, an action such as `trip.approved`, the target and the fields
   that changed, before and after. Viewsets inherit `AuditedMixin`, which records inside the same
   transaction as the change, so a rolled-back save leaves no entry. Phone numbers, emails and WhatsApp
   consent are logged as `["", "changed"]`, never copied, so the log isn't a second store of personal
   data. There is no API to edit or delete entries, and the admin shows them read-only. Owners and safety
   officers can read it. The caller's IP is taken from the same trusted-proxy rule as throttling.
2. **Safety approval as a company setting, re-decided on every plan.** `approval_from` is off, High or
   Severe. After each plan, a trip whose risk ahead reaches that level becomes `pending` unless an
   approval already covers it. An approval holds while the risk stays at or below the level it was given
   for. A worse forecast asks again; a better one drops a pending request. A refusal holds on re-planning
   until dispatch changes the time, route or vehicle, which clears the plan and the decision. With
   approvals on, a trip can't start without a current plan. The rule is enforced on the server, in both
   the progress action and a status PATCH. Only owners and safety officers decide, so whoever schedules a
   trip can't also sign it off, and a refusal needs a reason.
3. **Road closures are data the planner is given, not data it fetches.** Staff enter a point, a radius
   (0.1–50 km), a kind (closed, restricted, incident) and a time window. The view loads the closures near
   the trip and in its window, and passes them to the planner as immutable values. The planner stays
   pure and its tests need no database. A closure counts only if the truck reaches it while the closure
   is in force. A closed road is the first ranking key, ahead of all weather: a route through it ranks
   last, and if every route is closed there is no recommendation. Restrictions and incidents show as
   warnings and don't change the ranking.
4. **A staff admin behind the product's own sign-in.** Django's admin is mounted at `ADMIN_URL` with a
   custom site. Only active staff get in, and in production only with two-step verification. Its login
   page redirects to the app's sign-in (`?server=1` makes the app finish with a full page load). That way
   staff use the same throttled, 2FA-checked flow, and the admin has no password form of its own to
   attack. Add and delete are off for users and companies; `is_staff`/`is_superuser` can only be changed
   by a superuser. System checks warn when a deployment uses the well-known `/admin/` path or turns
   2FA off.
5. **Overview and reports are read models.** The overview is computed per request from at most 500
   active trips (the map's limit; larger fleets filter the trip list). Reports cut by departure date in
   the caller's time zone, up to 366 days. The CSV is streamed with a byte-order mark for Excel. Any cell
   starting with `=`, `+`, `-`, `@`, tab or CR is prefixed with `'` so a spreadsheet won't run it as a
   formula.

## Consequences

- The activity log grows by a row per change, and there is no retention job yet. At pilot scale that's
  small. A retention policy (and an export for the customer) is a Phase 5 item.
- Closures are only as good as the staff who enter them. Drivers can't report incidents yet. A feed
  (e.g. NHMP advisories) would plug in where the admin writes today.
- Approval adds a step before departure for High-risk trips. Companies choose the level, and it's off
  by default so the pilot isn't slowed until they want it.

## Alternatives considered

- **Signals or a generic audit library (django-simple-history, auditlog).** These record every save,
  including the planner's frequent summary updates, which would bury what people changed. They also
  copy personal fields as-is. Explicit records in the views say who did what, in words we translate.
- **Approve every trip.** Safer on paper, but dispatchers would click through dozens of Low trips a day,
  and the sign-off would mean nothing.
- **Closures as soft weather (a risk level).** Simpler, but a closed road isn't a risk you can drive
  carefully through. Ranking it apart keeps the reason clear on the card.
- **A separate admin login.** Another password page to throttle, protect and audit, with no 2FA unless
  built twice.
