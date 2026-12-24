"""Builders shared by the accounts, orgs and fleet tests."""

from __future__ import annotations

from datetime import timedelta

from allauth.account.models import EmailAddress
from django.utils import timezone

from accounts.models import User
from fleet.models import Driver, Trip, Vehicle
from orgs import services
from orgs.models import Membership, Organization

PASSWORD = "Correct-horse-battery-9"


def make_user(email: str, *, verified: bool = True, password: str = PASSWORD, **extra) -> User:
    user = User.objects.create_user(email, password, **extra)
    EmailAddress.objects.create(user=user, email=user.email, primary=True, verified=verified)
    return user


def make_org(owner: User, name: str = "Indus Freight", region: str = "pk") -> Organization:
    return services.create_organization(owner, name=name, region=region).organization


def add_member(org: Organization, email: str, role: str) -> User:
    user = make_user(email)
    Membership.objects.create(organization=org, user=user, role=role)
    return user


def make_vehicle(org: Organization, registration: str = "LES-1234", **over) -> Vehicle:
    data = {"name": "Hino 500", "registration": registration, "gross_weight_t": 25, "height_m": 4.0}
    data.update(over)
    return Vehicle.objects.create(organization=org, **data)


def make_driver(org: Organization, name: str = "Asif Khan", **over) -> Driver:
    return Driver.objects.create(organization=org, name=name, phone="+923001234567", **over)


def make_trip(org: Organization, vehicle: Vehicle, **over) -> Trip:
    data = {
        "origin_label": "Karachi",
        "origin_lat": 24.86,
        "origin_lon": 67.0,
        "destination_label": "Lahore",
        "destination_lat": 31.55,
        "destination_lon": 74.35,
        "departure": timezone.now() + timedelta(hours=6),
        "vehicle": vehicle,
    }
    data.update(over)
    return Trip.objects.create(organization=org, **data)


def point(lat: float, lon: float, label: str) -> dict:
    return {"lat": lat, "lon": lon, "label": label}


def trip_body(vehicle_id, **over) -> dict:
    body = {
        "origin": point(24.86, 67.0, "Karachi"),
        "destination": point(31.55, 74.35, "Lahore"),
        "departure": (timezone.now() + timedelta(hours=6)).isoformat(),
        "vehicle": str(vehicle_id),
        "interval_km": 25,
    }
    body.update(over)
    return body
