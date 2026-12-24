"""Roles and what each may do inside an organization.

Every API view names the one permission it needs; roles are only ever
checked through `Membership.has()`, so this table is the single source of truth.
"""

from __future__ import annotations

from enum import StrEnum

from django.db import models


class Role(models.TextChoices):
    OWNER = "owner", "Owner"
    DISPATCHER = "dispatcher", "Dispatcher"
    SAFETY = "safety", "Safety"
    DRIVER = "driver", "Driver"
    VIEWER = "viewer", "Viewer"


class Perm(StrEnum):
    ORG_MANAGE = "org.manage"  # rename, default region, delete
    MEMBERS_VIEW = "members.view"
    MEMBERS_MANAGE = "members.manage"  # invite, change roles, remove
    VEHICLES_VIEW = "vehicles.view"
    DRIVERS_VIEW = "drivers.view"  # names and phone numbers: personal data
    FLEET_MANAGE = "fleet.manage"  # vehicles and drivers
    TRIPS_VIEW_ALL = "trips.view_all"  # every trip and template
    TRIPS_VIEW_OWN = "trips.view_own"  # trips assigned to the member as a driver
    TRIPS_MANAGE = "trips.manage"  # create, edit, plan, templates
    TRIPS_DRIVE = "trips.drive"  # start and finish the trips assigned to the member as a driver
    TRIPS_APPROVE = "trips.approve"  # sign off high-risk trips before they start
    AUDIT_VIEW = "audit.view"  # the company's activity log
    REPORTS_VIEW = "reports.view"  # summaries and exports of every trip
    BILLING_MANAGE = "billing.manage"  # the plan, invoices and payment (owners only)


_READ_ALL = frozenset(
    {Perm.MEMBERS_VIEW, Perm.VEHICLES_VIEW, Perm.DRIVERS_VIEW, Perm.TRIPS_VIEW_ALL, Perm.REPORTS_VIEW}
)

ROLE_PERMS: dict[str, frozenset[Perm]] = {
    Role.OWNER: frozenset(Perm),
    Role.DISPATCHER: _READ_ALL | {Perm.FLEET_MANAGE, Perm.TRIPS_MANAGE},
    # Safety signs off risky trips and reads the activity log; a dispatcher can't approve
    # the trips they schedule.
    Role.SAFETY: _READ_ALL | {Perm.TRIPS_APPROVE, Perm.AUDIT_VIEW},
    Role.VIEWER: _READ_ALL,
    Role.DRIVER: frozenset({Perm.VEHICLES_VIEW, Perm.TRIPS_VIEW_OWN, Perm.TRIPS_DRIVE}),
}

# Who hears about every trip's weather alerts. A driver hears only about their own trips.
ALERT_ROLES = frozenset({Role.OWNER, Role.DISPATCHER, Role.SAFETY})


def perms_for(role: str) -> frozenset[Perm]:
    return ROLE_PERMS.get(role, frozenset())
