import hashlib
import hmac
import json
import uuid

from django.conf import settings
from django.db import transaction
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
from apps.applications.serializers import ensure_documents_still_offered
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
    Payment/Application identically and can't drift out of sync.

    Safe under concurrent delivery (Paystack webhook retries, or the webhook
    racing the verify endpoint): the payment is claimed with one conditional
    UPDATE that only matches while it isn't PAID yet, so exactly one caller
    applies a result and the rest are no-ops. That also means a late failed
    result can never downgrade a payment that already succeeded. A
    conditional UPDATE is used rather than select_for_update(), which Django
    silently ignores on SQLite.

    On success this also auto-submits the application if it's still a
    DRAFT — "Pay and Submit" is a single applicant-facing action, and this
    is what makes submission happen automatically once payment clears,
    rather than requiring a separate manual submit call.

    `payment` is refreshed from the database before returning.
    """
    amount_matches = from_subunit(data.get("amount", 0)) == float(payment.amount)
    currency_matches = data.get("currency") == payment.currency
    succeeded = data.get("status") == "success" and amount_matches and currency_matches
    now = timezone.now()
    submitted = False

    with transaction.atomic():
        unpaid = Payment.objects.filter(pk=payment.pk).exclude(status=PaymentStatus.PAID)
        if succeeded:
            claimed = unpaid.update(
                status=PaymentStatus.PAID,
                paystack_transaction_id=str(data.get("id", "")),
                paid_at=parse_datetime(data.get("paid_at") or "") or now,
                updated_at=now,
            )
        else:
            claimed = unpaid.update(status=PaymentStatus.FAILED, updated_at=now)
        payment.refresh_from_db()
        if not claimed:
            return

        application = Application.objects.select_for_update().get(pk=payment.application_id)
        if succeeded:
            application.payment_status = PaymentStatus.PAID
            update_fields = ["payment_status"]
            if application.status == ApplicationStatus.DRAFT:
                application.record_status_change(to_status=ApplicationStatus.SUBMITTED)
                application.submitted_at = now
                update_fields += ["status", "submitted_at"]
                submitted = True
            application.save(update_fields=update_fields)
            log_action(
                request=request,
                action="payment.succeeded",
                obj=payment,
                changes={"reference": payment.reference, "amount": str(payment.amount)},
            )
        else:
            application.payment_status = PaymentStatus.FAILED
            application.save(update_fields=["payment_status"])
            log_action(
                request=request,
                action="payment.failed",
                obj=payment,
                changes={"reference": payment.reference, "reason": data.get("gateway_response", "")},
            )

    # Outside the transaction: notifications send email/push, which must not
    # happen for a claim that ends up rolled back.
    if succeeded:
        if submitted:
            notify_new_submission(application)
        notify_payment_received(payment)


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
        # Only starting a checkout is refused. Money Paystack has already taken
        # is still recorded by the webhook and verification.
        ensure_documents_still_offered(application)

        if not settings.PAYSTACK_SECRET_KEY:
            return Response(
                {"detail": "Online payment isn't set up yet."}, status=status.HTTP_503_SERVICE_UNAVAILABLE
            )

        # One Payment row per application (existing or new) — each retry
        # gets a fresh reference and re-syncs the amount, in case items on
        # the application changed since a previous failed attempt.
        payment, _ = Payment.objects.get_or_create(
            application=application,
            defaults={"amount": application.total_amount, "currency": settings.PAYSTACK_CURRENCY},
        )
        payment.amount = application.total_amount
        payment.currency = settings.PAYSTACK_CURRENCY
        payment.reference = _generate_reference()
        payment.status = PaymentStatus.PENDING
        payment.save(update_fields=["amount", "currency", "reference", "status"])

        client = PaystackClient(settings.PAYSTACK_SECRET_KEY)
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
        payment = get_object_or_404(Payment.objects.select_related("application"), reference=reference)
        self._check_access(request.user, payment)

        if payment.status == PaymentStatus.PAID:
            return Response(PaymentSerializer(payment).data)

        if not settings.PAYSTACK_SECRET_KEY:
            return Response(
                {"detail": "Payments are not configured."}, status=status.HTTP_503_SERVICE_UNAVAILABLE
            )

        client = PaystackClient(settings.PAYSTACK_SECRET_KEY)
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
        if user.is_registry_officer:
            return
        raise PermissionDenied("You do not have access to this payment.")


class PaystackWebhookView(APIView):
    """Paystack calls this directly — no cookies, no CSRF token, no session.
    Authenticity is established entirely by the HMAC-SHA512 signature over
    the raw body, checked before the body is parsed or the database is read.
    """

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        secret = settings.PAYSTACK_SECRET_KEY
        if not secret:
            # Misconfigured deployment. A non-2xx makes Paystack retry later,
            # instead of the payment confirmation being silently dropped.
            return Response(status=status.HTTP_503_SERVICE_UNAVAILABLE)

        raw_body = request.body
        expected_signature = hmac.new(secret.encode(), raw_body, hashlib.sha512).hexdigest().encode()
        # Compared as bytes: compare_digest raises TypeError on non-ASCII str.
        provided_signature = request.headers.get("X-Paystack-Signature", "").encode()
        if not hmac.compare_digest(expected_signature, provided_signature):
            return Response(status=status.HTTP_400_BAD_REQUEST)

        try:
            payload = json.loads(raw_body)
        except ValueError:
            return Response(status=status.HTTP_400_BAD_REQUEST)
        if not isinstance(payload, dict) or payload.get("event") != "charge.success":
            return Response(status=status.HTTP_200_OK)

        data = payload.get("data") or {}
        reference = data.get("reference")
        payment = Payment.objects.select_related("application").filter(reference=reference).first() if reference else None
        # 200 for references this system never issued, so Paystack stops retrying.
        if payment is not None and payment.status != PaymentStatus.PAID:
            _apply_paystack_result(payment, data)

        return Response(status=status.HTTP_200_OK)
