from django.db import models

from apps.applications.constants import PaymentStatus
from apps.core.models import BaseModel, InstitutionOwnedModel


class PaystackConfig(InstitutionOwnedModel):
    """Institution-owned Paystack credentials — Super Administrator only,
    managed exclusively via Django Admin. Never serialized or exposed
    through any API; only read server-side when calling Paystack.
    """

    institution = models.OneToOneField(
        "institutions.Institution", on_delete=models.CASCADE, related_name="paystack_config"
    )
    public_key = models.CharField(max_length=255)
    secret_key = models.CharField(max_length=255)
    currency = models.CharField(max_length=3, default="GHS")
    is_live = models.BooleanField(default=False)

    class Meta(InstitutionOwnedModel.Meta):
        verbose_name = "Paystack Configuration"
        verbose_name_plural = "Paystack Configurations"

    def __str__(self):
        return f"Paystack config for {self.institution.name}"


class Payment(InstitutionOwnedModel):
    """One payment per application. A failed attempt can be re-initialized —
    reference is regenerated and status returns to PENDING — rather than
    creating a second Payment row, preserving the one-to-one invariant.
    """

    # CASCADE, not PROTECT — applicants can delete a DRAFT with a failed or
    # pending payment attempt (see ApplicationViewSet.destroy). A paid,
    # submitted application is blocked from deletion at the view layer
    # instead, so an already-successful Payment is never actually at risk.
    application = models.OneToOneField(
        "applications.Application", on_delete=models.CASCADE, related_name="payment"
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=3)
    status = models.CharField(max_length=20, choices=PaymentStatus.choices, default=PaymentStatus.PENDING)
    reference = models.CharField(max_length=64, unique=True)
    paystack_transaction_id = models.CharField(max_length=64, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta(InstitutionOwnedModel.Meta):
        verbose_name = "Payment"
        verbose_name_plural = "Payments"

    def __str__(self):
        return f"{self.reference} ({self.status})"
