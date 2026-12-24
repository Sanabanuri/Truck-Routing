from django.urls import path

from . import views

urlpatterns = [path("me/totp-qr.svg", views.totp_qr_view)]
