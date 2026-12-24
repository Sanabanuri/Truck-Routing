# ADR-0006: Plans, usage limits and billing behind a gateway interface

- Status: Accepted
- Date: 2026-12-24

## Context

Phase 5 gets Lanecast ready to charge. The product plan prices it per active truck per month, in PKR
for Pakistan and in AED or SAR for the Gulf. It has a free tier and a trial. Stripe isn't available to
Pakistani merchants. The gateways that are (Safepay, PayFast, JazzCash, Easypaisa, and Tap or PayTabs
in the Gulf) each need a merchant account that we don't have yet, and many fleet customers will pay by
bank transfer against an invoice. Whatever we build has to work today without a gateway contract, and
take a real gateway later without rewriting the rules.

A plan check is also a security boundary. A plan that leaks features, or a webhook that can be forged,
gives the product away. So each choice below fails closed.

## Decision

1. **The plan catalog is code.** `billing/plans.py` defines Free, Starter, Business and Enterprise.
   Each plan has its limits (active vehicles, people including open invitations, user-initiated trip
   plans per calendar month) and its features (alerts and monitoring, driver app, WhatsApp, safety
   approval, reports, activity log). It also has per-truck prices in minor units for PKR, AED, SAR and
   USD; a company's region sets its currency. The prices are the plan's hypothesis, kept in one place
   so pilot feedback changes one file.
2. **One subscription per company, with a state computed from dates.** A new company starts a 14-day
   Business trial (`BILLING_TRIAL_DAYS`). `Subscription.state()` gives `trial`, `active`, `grace`
   (7 days after a paid period ends, `BILLING_GRACE_DAYS`) or `expired`. When it expires, the
   effective plan is Free. A cancelled plan runs to the end of what was paid, with no grace period.
   Nothing has to run on a schedule for a plan to lapse on time.
3. **Rules are enforced on the server at each entry point, as HTTP 402.** The rules are:
   - Vehicle create and restore need a free vehicle place.
   - An invitation needs a free member place, and accepting one needs a place too.
   - A trip plan needs a free plan in this month's allowance.
   - Turning on safety approval needs the approvals feature.
   - Reports and reading the activity log need their features.
   - WhatsApp delivery needs the WhatsApp feature.

   The hourly monitoring re-checks only companies whose plan has alerts. A re-check is metered, never
   blocked: it is safety work. A plan that loses approvals also stops holding trips back. Limit
   checks lock the company row inside the write's transaction, so two parallel requests can't both
   take the last free place. The 402 body carries `code: plan_limit` and the limit or feature, and the
   app translates it. Staff can switch a feature on or off for one company
   (`Subscription.feature_overrides`, validated in the admin) or for every company (`FEATURES_OFF`,
   a kill switch).
4. **Payments go through a gateway interface; settlement lives in one function.** A gateway
   (`billing/gateways/`) does two things: it turns an invoice into a checkout (a redirect,
   instructions or a sandbox), and it verifies its own webhooks. Two gateways ship:
   - **Bank transfer.** Checkout shows the bank details. Staff mark the invoice paid in the admin.
   - **Sandbox.** It is for development only, and system check `billing.E001` refuses it anywhere
     else. Its webhooks are signed like Stripe's: HMAC-SHA256 over `timestamp.body`, compared in
     constant time and refused after 5 minutes.

   Every gateway settles through `services.settle_event`, which works in three steps:
   - It records each `(gateway, event_id)` once, so a replayed or retried webhook is a no-op.
   - It ignores anything but a success.
   - It takes the amount and currency from our own invoice. A message for another amount is logged
     and does not count as payment.

   `mark_paid` locks the invoice, so it settles once, then moves the subscription and writes
   `billing.paid` to the activity log. A new checkout voids the company's last unpaid invoice, so a
   company never has two open bills.
5. **Owners only.** A new `billing.manage` permission belongs to the owner role alone. Other members
   see the plan name and the trial end, but no prices or invoices.
6. **Data export and retention.**
   - Owners can download everything the company has stored as one JSON file. The download is
     throttled and logged.
   - A daily Celery task, `purge_old_data` (also a management command with `--dry-run`), deletes
     alerts after 400 days, activity after 730 days and gateway messages after 400 days
     (`RETENTION_*`).
   - Invoices, trips and vehicles are kept: they are the company's records and tax evidence.
7. **Load testing without touching public services.** The `stub` routing and weather providers return
   plausible routes and a week of varied weather after `STUB_LATENCY_MS`. They have no network access.
   `manage.py loadtest_plans` creates a throwaway company and sends every plan at once against a
   running server, then reports p50, p95 and max and deletes the company. System check
   `routing.E005` refuses the stubs outside development, tests and `APP_ENV=loadtest`.

## Consequences

- Adding Safepay, PayFast or Tap means adding one class in `billing/gateways/`: a checkout redirect
  plus webhook verification to that gateway's spec. Plans, limits and settlement don't change.
- A company is billed for the active trucks it has at checkout. Trucks added mid-period are not
  charged until the next payment. A true-up (prorated upgrades, or billing the period's peak) must
  be built before self-serve card payments go live.
- Free allows one person. A company that lapses keeps the members it has but can't invite more.
  Existing driver accounts keep their screen, but new driver invitations need a paid plan.
- The 402s count trip plans after a plan succeeds. Under heavy concurrency a company can pass its
  monthly allowance by a few plans; nothing more than that leaks.
- Load test on this machine, with SQLite and stub providers at 300 ms (full results in the README):
  - All 100 plans succeeded.
  - The planner costs about 0.24 s of CPU per plan.
  - p95 was 9.6 s with 4 workers and SQLite in WAL mode. Throughput is capped by SQLite's single
    writer.
  - The p95 < 8 s gate still has to be measured on PostgreSQL (`docker compose`), which has no
    single-writer cap.

## Alternatives considered

- **Stripe Billing.** It has the best tooling, but Pakistani companies can't open an account, and it
  would put our plan rules in someone else's dashboard.
- **Plans in the database, edited in the admin.** That is flexible, but a typo could give a plan
  away. Code review is the right gate while prices are still being decided. Per-company overrides
  cover the exceptions.
- **A scheduled job that downgrades expired companies.** The state would be wrong whenever the job
  is late. Computing the state from dates on each request costs one indexed row per request.
