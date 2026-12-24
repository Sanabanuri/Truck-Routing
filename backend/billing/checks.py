from django.conf import settings
from django.core.checks import Error, Warning, register


@register()
def billing_settings(app_configs, **kwargs):
    problems = []
    live = not settings.DEBUG and settings.APP_ENV != "test"
    # Staging may use the sandbox, so the whole checkout can be tried there; production never.
    if live and settings.APP_ENV != "staging" and "sandbox" in settings.BILLING_GATEWAYS:
        problems.append(
            Error(
                "The sandbox payment gateway is on outside development and staging: anyone could mark invoices paid.",
                hint="Remove sandbox from BILLING_GATEWAYS.",
                id="billing.E001",
            )
        )
    if "sandbox" in settings.BILLING_GATEWAYS and len(settings.BILLING_SANDBOX_SECRET) < 16:
        problems.append(Error("BILLING_SANDBOX_SECRET must be at least 16 characters.", id="billing.E002"))
    if live and "bank_transfer" in settings.BILLING_GATEWAYS and not settings.BILLING_BANK_DETAILS:
        problems.append(
            Warning(
                "Bank transfer is offered without bank details.",
                hint="Set BILLING_BANK_DETAILS (account title, IBAN, bank).",
                id="billing.W001",
            )
        )
    return problems
