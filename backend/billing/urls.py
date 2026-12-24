from django.urls import path, re_path

from . import views

ORG = r"orgs/(?P<org_id>[0-9a-f-]{36})"

urlpatterns = [
    re_path(rf"^{ORG}/billing$", views.BillingView.as_view()),
    re_path(rf"^{ORG}/billing/checkout$", views.CheckoutView.as_view()),
    re_path(rf"^{ORG}/billing/cancel$", views.CancelView.as_view()),
    re_path(rf"^{ORG}/billing/invoices/(?P<number>LC-\d{{4}}-\d{{6,}})/sandbox-pay$", views.SandboxPayView.as_view()),
    path("billing/webhooks/<slug:gateway>", views.WebhookView.as_view()),
]
