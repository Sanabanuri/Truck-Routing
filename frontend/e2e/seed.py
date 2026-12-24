# One verified fleet owner for the end-to-end tests (fed to `manage.py shell`).
from allauth.account.models import EmailAddress
from django.contrib.auth import get_user_model

from orgs.services import create_organization

EMAIL, PASSWORD = "owner@e2e.test", "e2e-Lanecast-pass-1"
User = get_user_model()
user = User.objects.filter(email=EMAIL).first()
if user is None:
    user = User.objects.create_user(EMAIL, PASSWORD)
    EmailAddress.objects.create(user=user, email=EMAIL, verified=True, primary=True)
    create_organization(user, name="E2E Haulage", region="pk")
