from rest_framework import serializers

from . import gateways, plans
from .models import Invoice


class InvoiceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Invoice
        fields = [
            "number", "plan", "quantity", "unit_amount", "amount", "currency", "period_start", "period_end",
            "status", "gateway", "created_at", "paid_at",
        ]  # fmt: skip
        read_only_fields = fields


class CheckoutSerializer(serializers.Serializer):
    plan = serializers.ChoiceField(choices=[p.code for p in plans.PLANS.values() if p.self_serve])
    gateway = serializers.CharField(max_length=24)

    def validate_gateway(self, value: str) -> str:
        if gateways.get(value) is None:
            raise serializers.ValidationError("This payment method isn't available.")
        return value
