import logging

from django.conf import settings
from django.core.cache import cache
from django.db import connection
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from . import borders, calibration, closures, heatmap, planner, regions, stops, time_windows
from .providers import ProviderError, geocode, registry
from .serializers import HeatmapSerializer, LocationQuerySerializer, PlanSerializer, StopsSerializer

log = logging.getLogger(__name__)


# UserRateThrottle keys signed-in callers by user and everyone else by IP, so
# an account can't sidestep the limits that apply to anonymous use.
class PlanThrottle(UserRateThrottle):
    scope = "plan"  # each plan fans out to the routing and weather APIs


class GeocodeThrottle(UserRateThrottle):
    scope = "geocode"  # proxies a shared public geocoder; typing fires several per second


class StopsThrottle(UserRateThrottle):
    scope = "stops"  # proxies the shared Overpass server


def _region(code: str | None, origin: tuple[float, float]) -> regions.RiskProfile:
    return calibration.resolve(regions.get(code) if code else regions.detect(origin))


def provider_error_response(exc: ProviderError) -> Response:
    log.warning("provider error: %s", exc)
    return Response({"detail": str(exc)}, status=exc.status)


def _database_status() -> str:
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        return "ok"
    except Exception:  # any driver error means "down"; details go to the log
        log.exception("health: database check failed")
        return "error"


def _cache_status() -> str:
    try:
        cache.set("health:ping", "1", 10)
        return "ok" if cache.get("health:ping") == "1" else "error"
    except Exception:
        log.exception("health: cache check failed")
        return "error"


@api_view(["GET"])
@permission_classes([AllowAny])
def health(request):
    """Liveness + readiness for load balancers and uptime checks. 503 when a dependency is down."""
    database = _database_status()
    cache_state = _cache_status()
    ok = database == "ok" and cache_state == "ok"
    body = {
        "ok": ok,
        "service": "lanecast",
        "version": settings.APP_VERSION,
        "environment": settings.APP_ENV,
        "database": database,
        "cache": cache_state,
        "providers": {
            "routing": [p.name for p in registry.routing_providers()],
            "weather": settings.WEATHER_PROVIDER,
            "geocoding": settings.GEOCODING_PROVIDER,
        },
    }
    return Response(body, status=200 if ok else 503)


@api_view(["GET"])
@permission_classes([AllowAny])
def regions_view(request):
    """Region profiles for the client, and the one detected at ?lat=&lon= when given."""
    profiles = [calibration.resolve(p).as_dict() for p in regions.PROFILES.values()]
    body = {"default": regions.DEFAULT.code, "profiles": profiles}
    if "lat" in request.query_params or "lon" in request.query_params:
        q = LocationQuerySerializer(data=request.query_params)
        q.is_valid(raise_exception=True)
        body["detected"] = regions.detect((q.validated_data["lon"], q.validated_data["lat"])).code
    return Response(body)


@api_view(["GET"])
@permission_classes([AllowAny])
@throttle_classes([GeocodeThrottle])
def geocode_view(request):
    q = request.query_params.get("q", "").strip()
    if len(q) < 2:
        return Response({"results": []})
    try:
        return Response({"results": geocode.search(q[:120])})
    except ProviderError as exc:
        return provider_error_response(exc)


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([PlanThrottle])
def plan_view(request):
    s = PlanSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    d = s.validated_data
    origin = (d["origin"]["lon"], d["origin"]["lat"])
    req = planner.TripRequest(
        origin=origin,
        destination=(d["destination"]["lon"], d["destination"]["lat"]),
        departure=d["departure"],
        vehicle=d["vehicle"],
        interval_km=float(d["interval_km"]),
        profile=_region(d.get("region"), origin),
        rest_stops=d["rest_stops"],
        closures=closures.for_trip(origin, (d["destination"]["lon"], d["destination"]["lat"]), d["departure"]),
        time_windows=time_windows.for_trip(origin, (d["destination"]["lon"], d["destination"]["lat"])),
        borders=borders.for_trip(origin, (d["destination"]["lon"], d["destination"]["lat"])),
    )
    try:
        return Response(planner.plan(req))
    except ProviderError as exc:
        return provider_error_response(exc)


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([PlanThrottle])
def heatmap_view(request):
    s = HeatmapSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    d = s.validated_data
    corridors = d["corridors"]
    profile = _region(d.get("region"), corridors[0][0])
    try:
        return Response(heatmap.build(corridors, d["departure"], d["gross_weight_t"], profile))
    except ProviderError as exc:
        return provider_error_response(exc)


@api_view(["GET"])
@permission_classes([AllowAny])
def closures_view(request):
    """Closures in force now or in the next two days, for the map. Public road information."""
    from .models import RoadClosure

    now = timezone.now()
    rows = RoadClosure.objects.in_force_between(now, now + closures.UPCOMING)[: closures.MAX_PER_PLAN]
    return Response(
        {
            "results": [
                {
                    **{k: v for k, v in row.as_closure().public(0).items() if k != "km"},
                    "lat": row.lat,
                    "lon": row.lon,
                    "radius_km": row.radius_km,
                    "starts_at": row.starts_at.isoformat().replace("+00:00", "Z"),
                }
                for row in rows
            ]
        }
    )


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([StopsThrottle])
def stops_view(request):
    """Fuel stations, rest areas and weighbridges along one route line ([[lon, lat], ...])."""
    s = StopsSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    try:
        return Response(stops.along(s.validated_data["line"]))
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=400)
    except ProviderError as exc:
        return provider_error_response(exc)
