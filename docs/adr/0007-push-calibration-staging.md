# ADR-0007: Browser push, staff risk calibration and a staging environment

- Status: Accepted
- Date: 2026-12-24

## Context

Three items marked Must in the plan were still open after Phase 5:

- **Web push alerts.** Alerts reached the team in the app and by email, and drivers on WhatsApp. A
  dispatcher with the tab closed, or a driver whose company has no WhatsApp account, heard nothing.
- **Region thresholds in the admin.** The thresholds lived only in code. Tuning them with pilot
  fleets would have needed a deploy for every change.
- **A staging environment.** There was nowhere production-like to try a change before customers
  saw it.

## Decision

1. **Web push with no third-party push vendor.**
   - The standard Web Push protocol (RFC 8030), VAPID (RFC 8292) and aes128gcm payload encryption
     (RFC 8291). Encryption uses Mozilla's `http-ece`; the VAPID token is signed with
     `cryptography`. `pywebpush` was not used because it pulls in `aiohttp`.
   - The push services (Google, Mozilla, Apple, Microsoft) carry each message but can't read it.
   - A subscription's URL comes from the browser. It is accepted only for known push-service hosts,
     over https, on the default port and with no credentials, and it is checked again before every
     send. Redirects are not followed and replies are size-capped. Without these rules any account
     could point the server at an internal address (SSRF).
   - A subscription belongs to a person. A per-company preference (`AlertPreference.push`) decides
     which companies' alerts reach their devices. Each device stores its language, so a driver's
     phone shows Urdu or Arabic.
   - The push services see no endpoint, key or message text: the endpoint is never sent back to the
     browser and is hidden in the admin.
   - A device that answers 404 or 410 is forgotten. A busy push service is retried like email.
   - A newer alert on the same trip replaces the older one, both at the push service (`Topic`) and on
     screen (`tag`).
   - Each person keeps at most 10 devices.
2. **Calibration is data, defaults stay code.**
   - `RegionCalibration` stores only the edges that differ from `routing/regions.py`, the truck
     speed, and a required reason. Django's admin history records who changed what.
   - Every value is checked in the form, the model and when it is applied. It must be a finite
     number inside a plausible range for its unit, and the edges must keep their order.
   - Planning reads the calibrations through a one-minute cache. Saving or deleting one (including
     the admin's bulk delete) clears that cache once the transaction commits.
   - A row that somehow fails validation is logged and ignored, so planning falls back to the
     defaults instead of failing.
3. **Staging is production with three differences.**
   - `APP_ENV=staging` runs the production settings, with these changes:
     - the app shows a **Staging** badge;
     - every response carries `X-Robots-Tag: noindex`;
     - the sandbox payment gateway is allowed.
   - An `APP_ENV` other than development, test, loadtest, staging or production stops startup.
   - Render deploys `main` to staging and the `production` branch to production. Each deploy runs
     only after its commit's GitHub checks pass.
   - Releasing means pushing the tested commit to `production` (`docs/staging.md`).

## Consequences

- iPhones and iPads get notifications only when Lanecast is added to the Home Screen (iOS 16.4+).
  The app explains that step.
- Changing the VAPID key makes every device turn notifications on again. The key must be kept
  stable and secret like the Django secret key.
- Calibrations apply to new plans. Trips already planned change at their next hourly re-check.
- Staging and production each need their own free Render database, which Render deletes after
  30 days. Production needs a paid database before real customers.

## Alternatives considered

- **Firebase Cloud Messaging or OneSignal.** Each needs an account and an SDK on the page, and sends
  data through a third party. Plain Web Push works in every current browser without one.
- **Thresholds in a settings file or environment variables.** A change would still need a restart,
  and nothing would record who changed what or why.
- **Preview environments per pull request.** They are more useful, but each one needs its own
  database on a paid plan. One staging environment covers the release check for now.
