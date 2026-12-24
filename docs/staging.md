# Staging and releases

Lanecast runs in two places on Render, from the same Docker image:

| | Staging | Production |
|---|---|---|
| Blueprint | `deploy/render-staging.yaml` | `render.yaml` |
| Branch | `main` | `production` |
| Deploys | after CI passes on `main` | after CI passes on `production` |
| `APP_ENV` | `staging` | `production` |
| Payments | sandbox card and bank transfer | bank transfer (real gateways later) |
| Search engines | `X-Robots-Tag: noindex` | indexed |
| In the app | a **Staging** badge next to the logo | no badge |
| Database | its own | its own |

Both use `autoDeployTrigger: checksPass`, so a commit whose CI fails never deploys.

## First setup

1. Render: **New > Blueprint**, pick the repo, Blueprint path `deploy/render-staging.yaml`.
2. Fill in the `sync: false` values in the dashboard:
   - `FRONTEND_URL`: the service's https URL.
   - `ADMIN_URL`: an unlisted path, different from production's.
   - `WEBPUSH_VAPID_PRIVATE_KEY`: run `python manage.py webpush_keys` locally and paste the private key.
     Staging gets its own key; never reuse production's.
   - The SMTP settings, so sign-up codes and invitations arrive.
3. Make a staff account from the service's **Shell** tab with `python manage.py createsuperuser`,
   then turn on two-step verification for it under Account. The admin needs it.
4. Production is the same with `render.yaml`. Create the branch first:
   ```bash
   git push origin main:production
   ```

## A release

1. Merge to `main`. CI runs; when it passes, staging deploys by itself.
2. Try the change on staging, in English and Urdu or Arabic, on a phone as well as a laptop.
   Checkout works with the sandbox card there.
3. Promote exactly the commit you tried. A fast-forward keeps production identical to staging:
   ```bash
   git fetch origin && git push origin <commit>:production
   ```
4. Watch `/api/health` and Sentry (filter `environment:production`) for a few minutes.

To roll back, push the previous good commit to `production` (`git push --force-with-lease`
is needed only for that). Migrations run when the container starts. Write them so the previous
release still works with the new schema: add columns first, remove them a release later.

## Rules for staging data

- It is a test copy: no real customer data, no real payments. The sandbox gateway is refused
  in production by `check --deploy` (`billing.E001`).
- Render deletes free databases after 30 days. Re-create it from the blueprint when it goes.
- An unknown `APP_ENV` (a typo such as `prod`) stops the app at startup (`lanecast.E001`), so
  production can't quietly lose the rules that only production applies.
