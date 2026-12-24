"""The plan catalog: what each plan allows and what it costs.

Prices are per active truck per month, in minor units (paisa, fils, halala, cents). They are the
pricing hypothesis from the product plan, to be validated with pilot customers; change them here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class Feature(StrEnum):
    ALERTS = "alerts"  # hourly re-checks, in-app and email alerts
    DRIVER_APP = "driver_app"  # drivers as members, the /driver screen
    WHATSAPP = "whatsapp"  # WhatsApp alerts to drivers
    APPROVALS = "approvals"  # safety sign-off for high-risk trips
    REPORTS = "reports"  # summaries and CSV export
    AUDIT = "audit"  # reading the activity log (it is always written)
    API = "api"  # API keys and webhooks


class Limit(StrEnum):
    VEHICLES = "vehicles"  # active vehicles
    MEMBERS = "members"  # members plus open invitations
    TRIP_PLANS = "trip_plans"  # plans someone asked for, per calendar month (UTC)


# Currency billed in each region. A company's region sets its currency.
CURRENCY_BY_REGION = {"pk": "PKR", "ae": "AED", "sa": "SAR", "intl": "USD"}
CURRENCIES = ("PKR", "AED", "SAR", "USD")


@dataclass(frozen=True)
class Plan:
    code: str
    name: str
    limits: dict[Limit, int | None]  # None: no limit
    features: frozenset[Feature]
    prices: dict[str, int] = field(default_factory=dict)  # per truck per month, minor units
    self_serve: bool = True  # can be bought in the app (Enterprise is agreed by contract)

    def limit(self, kind: Limit) -> int | None:
        return self.limits.get(kind)


_STARTER = frozenset({Feature.ALERTS, Feature.DRIVER_APP})
_BUSINESS = _STARTER | {Feature.WHATSAPP, Feature.APPROVALS, Feature.REPORTS, Feature.AUDIT, Feature.API}

FREE = Plan(
    code="free",
    name="Free",
    limits={Limit.VEHICLES: 2, Limit.MEMBERS: 1, Limit.TRIP_PLANS: 20},
    features=frozenset(),
    self_serve=False,  # where a lapsed subscription lands; nothing to buy
)
STARTER = Plan(
    code="starter",
    name="Starter",
    limits={Limit.VEHICLES: 20, Limit.MEMBERS: 30, Limit.TRIP_PLANS: 1_000},
    features=_STARTER,
    prices={"PKR": 150_000, "AED": 3_500, "SAR": 3_500, "USD": 900},
)
BUSINESS = Plan(
    code="business",
    name="Business",
    limits={Limit.VEHICLES: 200, Limit.MEMBERS: 300, Limit.TRIP_PLANS: 10_000},
    features=_BUSINESS,
    prices={"PKR": 250_000, "AED": 6_000, "SAR": 6_000, "USD": 1_600},
)
ENTERPRISE = Plan(
    code="enterprise",
    name="Enterprise",
    limits={Limit.VEHICLES: None, Limit.MEMBERS: None, Limit.TRIP_PLANS: None},
    features=frozenset(Feature),
    self_serve=False,
)

PLANS: dict[str, Plan] = {p.code: p for p in (FREE, STARTER, BUSINESS, ENTERPRISE)}
PLAN_CHOICES = [(p.code, p.name) for p in PLANS.values()]
TRIAL_PLAN = BUSINESS  # new companies try everything they could buy


def get(code: str) -> Plan:
    return PLANS.get(code, FREE)
