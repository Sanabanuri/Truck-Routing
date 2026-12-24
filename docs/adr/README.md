# Architecture Decision Records

Each significant architecture decision gets a short record: context, decision,
consequences and the alternatives considered. Accepted records are not edited;
a later decision supersedes an earlier one with a new record.

| ADR | Title | Status |
| --- | --- | --- |
| [0001](0001-self-hosted-valhalla-osm-routing.md) | Self-hosted Valhalla as the default router, behind provider interfaces | Accepted |
| [0002](0002-region-risk-profiles.md) | Region risk profiles and a metric engine | Accepted |
| [0003](0003-accounts-and-tenancy.md) | Accounts with django-allauth, and company tenancy by row | Accepted |
| [0004](0004-trip-monitoring-and-alerts.md) | Hourly trip monitoring and change-based alerts | Accepted |
| [0005](0005-operations.md) | Operations: activity log, safety approval, road closures, staff admin | Accepted |
| [0006](0006-plans-and-billing.md) | Plans, usage limits and billing behind a gateway interface | Accepted |
| [0007](0007-push-calibration-staging.md) | Browser push, staff risk calibration and a staging environment | Accepted |
| [0008](0008-should-features.md) | Morning digest, driver reports, truck bans, PDF, API and webhooks, help | Accepted |
| [0009](0009-plan-completion.md) | Stops, border waits, forecast confidence, fog, replay and the 15-minute alert gate | Accepted |

New record: copy the structure of 0001 and use the next number.
