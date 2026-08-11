import hashlib
import hmac
import json
import uuid

from django.conf import settings
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.applications.constants import ApplicationStatus, PaymentStatus
from apps.applications.models import Application
from apps.audit.utils import log_action
from apps.core.permissions import IsApplicant
from apps.notifications.services import notify_new_submission, notify_payment_received

from .models import Payment
from .paystack_client import PaystackClient, PaystackError, from_subunit
from .serializers import InitializePaymentSerializer, PaymentSerializer


def _generate_reference():
    return f"PAY-{uuid.uuid4().hex[:20].upper()}"


def _apply_paystack_result(payment, data, request=None):
    """Shared by the verify endpoint and the webhook so both paths update
    Payment/Application identically and can't drift out of sync. Safe to
    call twice with the same successful result — the caller is expected to
    skip calling this again once payment.status is already PAID.

    On success this also auto-submits the application if it's still a
    DRAFT — "Pay and Submit" is a single applicant-facing action, and this
    is what makes submission happen automatically once payment clears,
    rather than requiring a separate manual submit call.
    """
    application = payment.application
    amount_matches = from_subunit(data.get("amount", 0)) == float(payment.amount)
    currency_matches = data.get("currency") == payment.currency

    if data.get("status") == "success" and amount_matches and currency_matches:
        payment.status = PaymentStatus.PAID
        payment.paystack_transaction_id = str(data.get("id", ""))
        payment.paid_at = parse_datetime(data.get("paid_at") or "") or timezone.now()
        payment.save(update_fields=["status", "paystack_transaction_id", "paid_at"])

        application.payment_status = PaymentStatus.PAID
        update_fields = ["payment_status"]
        if application.status == ApplicationStatus.DRAFT:
            application.record_status_change(to_status=ApplicationStatus.SUBMITTED)
            application.submitted_at = timezone.now()
            update_fields += ["status", "submitted_at"]
        application.save(update_fields=update_fields)
        if "submitted_at" in update_fields:
            notify_new_submission(application)

        log_action(
            request=request,
            institution=payment.institution,
            action="payment.succeeded",
            obj=payment,
            changes={"reference": payment.reference, "amount": str(payment.amount)},
        )
        notify_payment_received(payment)
    else:
        payment.status = PaymentStatus.FAILED
        payment.save(update_fields=["status"])

        application.payment_status = PaymentStatus.FAILED
        application.save(update_fields=["payment_status"])

        log_action(
            request=request,
            institution=payment.institution,
            action="payment.failed",
            obj=payment,
            changes={"reference": payment.reference, "reason": data.get("gateway_response", "")},
        )


class InitializePaymentView(APIView):
    permission_classes = [IsAuthenticated, IsApplicant]
    throttle_scope = "auth"

    def post(self, request):
        serializer = InitializePaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        application = get_object_or_404(
            Application, id=serializer.validated_data["application_id"], applicant=request.user
        )

        if application.status != ApplicationStatus.DRAFT:
            return Response({"detail": "This application is not currently payable."}, status=status.HTTP_400_BAD_REQUEST)
        if application.payment_status == PaymentStatus.PAID:
            return Response(
                {"detail": "This application has already been paid for."}, status=status.HTTP_400_BAD_REQUEST
            )

        config = getattr(application.institution, "paystack_config", None)
        if config is None:
            return Response(
                {"detail": "Online payment isn't set up for your institution yet."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        # One Payment row per application (existing or new) — each retry
        # gets a fresh reference and re-syncs the amount, in case items on
        # the application changed since a previous failed attempt.
        payment, _ = Payment.objects.get_or_create(
            application=application,
            defaults={"institution": application.institution, "amount": application.total_amount, "currency": config.currency},
        )
        payment.amount = application.total_amount
        payment.currency = config.currency
        payment.reference = _generate_reference()
        payment.status = PaymentStatus.PENDING
        payment.save(update_fields=["amount", "currency", "reference", "status"])

        client = PaystackClient(config.secret_key)
        try:
            result = client.initialize_transaction(
                email=request.user.email,
                amount=payment.amount,
                currency=payment.currency,
                reference=payment.reference,
                callback_url=f"{settings.FRONTEND_URL}/payments/callback",
                metadata={"application_id": str(application.id)},
            )
        except PaystackError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)

        return Response({"authorization_url": result["authorization_url"], "reference": payment.reference})


class VerifyPaymentView(APIView):
    """Called by the frontend after Paystack redirects back — this is the
    real, server-to-server verification. The frontend never decides payment
    success itself; it only relays the reference for us to check.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, reference):
        payment = get_object_or_404(
            Payment.objects.select_related("application", "institution", "institution__paystack_config"),
            reference=reference,
        )
        self._check_access(request.user, payment)

        if payment.status == PaymentStatus.PAID:
            return Response(PaymentSerializer(payment).data)

        config = getattr(payment.institution, "paystack_config", None)
        if config is None:
            return Response(
                {"detail": "Payments are not configured for this institution."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        client = PaystackClient(config.secret_key)
        try:
            result = client.verify_transaction(reference)
        except PaystackError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)

        _apply_paystack_result(payment, result, request=request)
        return Response(PaymentSerializer(payment).data)

    @staticmethod
    def _check_access(user, payment):
        if user.is_applicant and payment.application.applicant_id == user.id:
            return
        if user.is_registry_officer and payment.institution_id == user.institution_id:
            return
        raise PermissionDenied("You do not have access to this payment.")


class PaystackWebhookView(APIView):
    """Paystack calls this directly — no cookies, no CSRF token, no session.
    Authenticity is established entirely by the HMAC signature, verified
    with the institution's own secret key (looked up via the payload's
    reference, since a webhook carries no institution identifier itself).
    """

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        raw_body = request.body
        try:
            payload = json.loads(raw_body)
        except ValueError:
            return Response(status=status.HTTP_400_BAD_REQUEST)

        reference = payload.get("data", {}).get("reference")
        if not reference:
            return Response(status=status.HTTP_200_OK)

        payment = Payment.objects.select_related("institution", "institution__paystack_config", "application").filter(
            reference=reference
        ).first()
        if payment is None:
            return Response(status=status.HTTP_200_OK)

        config = getattr(payment.institution, "paystack_config", None)
        if config is None:
            return Response(status=status.HTTP_200_OK)

        expected_signature = hmac.new(config.secret_key.encode(), raw_body, hashlib.sha512).hexdigest()
        provided_signature = request.headers.get("X-Paystack-Signature", "")
        if not hmac.compare_digest(expected_signature, provided_signature):
            return Response(status=status.HTTP_400_BAD_REQUEST)

        if payload.get("event") == "charge.success" and payment.status != PaymentStatus.PAID:
            _apply_paystack_result(payment, payload.get("data", {}))

        return Response(status=status.HTTP_200_OK)
