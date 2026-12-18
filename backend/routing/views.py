import logging

from django.conf import settings
from django.core.cache import cache
from django.db import connection
from rest_framework.decorators import api_view, throttle_classes
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from . import heatmap, planner
from .providers import ProviderError, geocode, registry
from .serializers import HeatmapSerializer, PlanSerializer

log = logging.getLogger(__name__)


class PlanThrottle(AnonRateThrottle):
    rate = "20/min"  # each plan fans out to the free routing/weather APIs


def _provider_error(exc: ProviderError) -> Response:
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
def geocode_view(request):
    q = request.query_params.get("q", "").strip()
    if len(q) < 2:
        return Response({"results": []})
    try:
        return Response({"results": geocode.search(q[:120])})
    except ProviderError as exc:
        return _provider_error(exc)


@api_view(["POST"])
@throttle_classes([PlanThrottle])
def plan_view(request):
    s = PlanSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    d = s.validated_data
    req = planner.TripRequest(
        origin=(d["origin"]["lon"], d["origin"]["lat"]),
        destination=(d["destination"]["lon"], d["destination"]["lat"]),
        departure=d["departure"],
        load_lb=d["load_lb"],
        interval_mi=float(d["interval_mi"]),
        hos=d["hos"],
    )
    try:
        return Response(planner.plan(req))
    except ProviderError as exc:
        return _provider_error(exc)


@api_view(["POST"])
@throttle_classes([PlanThrottle])
def heatmap_view(request):
    s = HeatmapSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    d = s.validated_data
    corridors = [[(p[0], p[1]) for p in line] for line in d["corridors"]]
    try:
        return Response(heatmap.build(corridors, d["departure"], d["load_lb"]))
    except ProviderError as exc:
        return _provider_error(exc)
