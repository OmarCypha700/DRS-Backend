from django.urls import path

from .views import InitializePaymentView, PaystackWebhookView, VerifyPaymentView

urlpatterns = [
    path("payments/initialize/", InitializePaymentView.as_view(), name="payment-initialize"),
    path("payments/verify/<str:reference>/", VerifyPaymentView.as_view(), name="payment-verify"),
    path("payments/webhook/", PaystackWebhookView.as_view(), name="payment-webhook"),
]
