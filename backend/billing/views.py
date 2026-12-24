"""Billing API: the company's plan and usage, checkout, and gateway webhooks."""

from __future__ import annotations

import json
import logging
import secrets

from django.conf import settings
from django.http import Http404
from rest_framework import permissions, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle
from rest_framework.views import APIView

from audit.services import record
from orgs.roles import Perm
from orgs.tenancy import OrgScopedMixin

from . import gateways, plans, services
from .gateways import sandbox
from .models import Invoice
from .serializers import CheckoutSerializer, InvoiceSerializer

log = logging.getLogger(__name__)
MAX_WEBHOOK_BYTES = 64 * 1024
INVOICES_SHOWN = 24


class CheckoutThrottle(UserRateThrottle):
    scope = "checkout"


class WebhookThrottle(AnonRateThrottle):
    scope = "webhook"


def _plan_json(org, plan: plans.Plan) -> dict:
    return {
        "code": plan.code,
        "name": plan.name,
        "limits": {k.value: v for k, v in plan.limits.items()},
        "features": sorted(plan.features),
        "self_serve": plan.self_serve,
        "price": services.quote(org, plan) if plan.prices else None,
    }


class BillingView(OrgScopedMixin, APIView):
    """GET: the plan, what's used, what each plan costs here, and recent invoices."""

    read_perm = Perm.BILLING_MANAGE
    write_perm = Perm.BILLING_MANAGE

    def get(self, request, org_id):
        org = self.org
        sub = services.subscription_for(org)
        invoices = Invoice.objects.filter(organization=org).order_by("-created_at")[:INVOICES_SHOWN]
        return Response(
            {
                "subscription": {
                    "plan": sub.plan,
                    "effective_plan": sub.effective_plan().code,
                    "status": sub.status,
                    "state": sub.state(),
                    "trial_ends_at": sub.trial_ends_at,
                    "current_period_end": sub.current_period_end,
                },
                "currency": services.currency_for(org),
                "usage": services.usage(org),
                "features": sorted(services.features_of(org)),
                "plans": [_plan_json(org, p) for p in plans.PLANS.values()],
                "gateways": [{"code": g.code, "name": g.name} for g in gateways.available()],
                "invoices": InvoiceSerializer(invoices, many=True).data,
            }
        )


class CheckoutView(OrgScopedMixin, APIView):
    """POST {plan, gateway}: an invoice for the plan at today's truck count, and how to pay it."""

    read_perm = Perm.BILLING_MANAGE
    write_perm = Perm.BILLING_MANAGE
    throttle_classes = [CheckoutThrottle]

    def post(self, request, org_id):
        s = CheckoutSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        gateway = gateways.get(s.validated_data["gateway"])
        invoice = services.create_invoice(self.org, s.validated_data["plan"], gateway.code, request.user)
        checkout = gateway.checkout(invoice, return_url=f"{settings.FRONTEND_URL}/fleet/billing")
        record(self.org, "billing.invoice_created", target=invoice, label=invoice.number, request=request)
        return Response(
            {
                "invoice": InvoiceSerializer(invoice).data,
                "checkout": {"kind": checkout.kind, "url": checkout.url, "instructions": checkout.instructions},
            },
            status=status.HTTP_201_CREATED,
        )


class CancelView(OrgScopedMixin, APIView):
    """POST: stop renewing. The plan runs to the end of the paid period."""

    read_perm = Perm.BILLING_MANAGE
    write_perm = Perm.BILLING_MANAGE

    def post(self, request, org_id):
        services.cancel(self.org, request=request)
        return Response(status=status.HTTP_204_NO_CONTENT)


def _settle(code: str, body: bytes, headers) -> Response:
    gateway = gateways.get(code)
    if gateway is None:
        raise Http404
    if len(body) > MAX_WEBHOOK_BYTES:
        return Response({"detail": "Too large."}, status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE)
    try:
        event = gateway.parse_webhook(body, headers)
    except gateways.GatewayError as exc:
        log.warning("rejected %s webhook: %s", code, exc)
        return Response({"detail": "Invalid event."}, status=status.HTTP_400_BAD_REQUEST)
    result = services.settle_event(code, event)
    log.info("%s webhook %s for %s: %s", code, event.id, event.invoice_number, result)
    return Response({"result": result})


class WebhookView(APIView):
    """POST /api/billing/webhooks/<gateway>: payment notifications, verified by the gateway's signature."""

    authentication_classes: list = []  # the signature is the authentication; no cookies, no CSRF
    permission_classes = [permissions.AllowAny]
    throttle_classes = [WebhookThrottle]

    def post(self, request, gateway):
        return _settle(gateway, request.body, request.headers)


class SandboxPayView(OrgScopedMixin, APIView):
    """Development only: pay an open invoice with the sandbox's pretend card.

    It sends a signed event through the same webhook code a real gateway uses.
    """

    read_perm = Perm.BILLING_MANAGE
    write_perm = Perm.BILLING_MANAGE
    throttle_classes = [CheckoutThrottle]

    def post(self, request, org_id, number):
        if gateways.get("sandbox") is None:
            raise Http404
        invoice = Invoice.objects.filter(organization=self.org, number=number, gateway="sandbox").first()
        if invoice is None:
            raise Http404
        if invoice.status != Invoice.Status.OPEN:
            raise ValidationError({"detail": "This invoice is not open."})
        body = json.dumps(
            {
                "id": f"evt_{secrets.token_hex(12)}",
                "type": "payment.succeeded",
                "invoice": invoice.number,
                "amount": invoice.amount,
                "currency": invoice.currency,
                "payment": f"pay_{secrets.token_hex(8)}",
            }
        ).encode()
        response = _settle("sandbox", body, {sandbox.HEADER: sandbox.sign(body)})
        invoice.refresh_from_db()
        return Response({"result": response.data.get("result"), "invoice": InvoiceSerializer(invoice).data})
