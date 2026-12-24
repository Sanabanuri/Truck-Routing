# ADR-0003: Accounts with django-allauth, and company tenancy by row

- **Status:** Accepted
- **Date:** 2026-12-24
- **Phase:** 2 (Accounts and fleet)

## Context

Phase 2 turns the planner into a multi-company product: people sign up, verify
their email, may turn on two-step verification, belong to one or more
companies with a role, and keep vehicles, drivers, saved routes and trips there.
The plan's gate for this phase is that two companies' data stays fully apart.

Constraints: free and open-source only, one Django backend serving the React app
on the same origin, and a security bar where a forgotten check must not leak data.

## Decision

1. **django-allauth (headless, MIT) for every account flow.** Sign-up, sign-in,
   email verification and password reset by 8-character code, rate-limited
   sign-in, TOTP with recovery codes, and re-authentication before sensitive
   changes. Codes rather than links: nothing to forge or leak, and they work
   when the email is read on another device. Writing these flows ourselves
   would be more code to get wrong for no gain.
2. **Browser sessions, not JWT.** The app and API share one origin, so an
   HttpOnly session cookie plus Django's CSRF token is the simplest safe
   option: no token in JavaScript reach, and sign-out and password change
   invalidate sessions server-side. In production both cookies carry the
   `__Host-` prefix. A mobile app (Phase 3) can use allauth's `app` client
   with tokens without changing this.
3. **Email is the login.** A custom `accounts.User` with a case-insensitive
   unique email, chosen now because swapping the user model later is costly.
   Sign-up never reveals whether an address already has an account.
4. **Tenancy by row, enforced in one place.** Tenant models carry an
   `organization` foreign key. All company APIs live under
   `/api/orgs/<uuid>/...`; `orgs.tenancy` resolves the caller's membership,
   filters every queryset by it, sets it on create, and scopes every related
   id a client sends (`OrgRelatedField`), so a vehicle id from another company
   is "not found". Non-members get 404, never 403. Views must declare their
   read and write permissions: a view that forgets raises an error instead of
   defaulting to "any member" (fail closed).
5. **Roles map to permissions, not the other way round.** Code checks
   permissions (`trips.manage`, `members.view`, ...). Roles (Owner,
   Dispatcher, Safety officer, Viewer, Driver) are fixed sets of them in
   `orgs/roles.py`. A Driver sees only trips assigned to the driver profile
   linked to their login. The last Owner can't leave, be removed or be demoted.
6. **Invitations by emailed token.** The token is created when the email is
   sent, only its SHA-256 hash is stored, it sits in the URL fragment (never in
   server logs or Referer headers), works for 7 days, only for the invited
   address, and a resend invalidates the previous link.
7. **UUID primary keys** for companies and tenant objects, so ids can't be
   enumerated.

## Consequences

- `fleet/tests/test_isolation.py` is the phase gate: it runs each API as a
  member of another company and expects 404s and empty lists, and checks
  that the permission declarations fail closed.
- Row-level tenancy relies on every tenant view using the shared base classes.
  Reviews should reject a tenant view that builds its own queryset from
  `Model.objects`. PostgreSQL row-level security is a possible later layer.
- Accounts need a database in every environment: the Render blueprint now
  includes a (free, 30-day) PostgreSQL instance, and containers migrate on start.
- Email delivery is now on the critical path for sign-up. Development prints
  emails to the console; production needs an SMTP provider and
  `FRONTEND_URL`, and `check --deploy` warns when either is missing.
- Not yet: changing the sign-in email, SSO and social login, audit log (Phase 4),
  and per-plan limits (Phase 5).
