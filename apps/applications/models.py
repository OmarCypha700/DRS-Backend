from decimal import Decimal

from django.db import models
from django.utils import timezone

from apps.core.models import BaseModel, InstitutionOwnedModel

from .constants import ApplicationStatus, DeliveryMethod, PaymentStatus


class Application(InstitutionOwnedModel):
    # The account holder / requester — may or may not be the person whose
    # documents are being requested (a family member or friend can submit
    # on someone else's behalf). Who the documents are actually FOR is
    # captured separately below as subject_* — registry always reviews
    # against those fields, never assumes applicant == subject.
    applicant = models.ForeignKey(
        "accounts.User", on_delete=models.PROTECT, related_name="applications"
    )
    application_number = models.CharField(max_length=32, unique=True, editable=False)

    is_self_request = models.BooleanField(
        default=True, help_text="Whether the applicant is requesting documents for themselves."
    )
    subject_full_name = models.CharField(max_length=255, blank=True)
    subject_index_number = models.CharField(max_length=64, blank=True)
    subject_program = models.CharField(max_length=255, blank=True)
    subject_year_started = models.PositiveIntegerField(null=True, blank=True)
    subject_year_completed = models.PositiveIntegerField(null=True, blank=True)
    subject_phone = models.CharField(max_length=32, blank=True)
    subject_address = models.TextField(blank=True)

    delivery_method = models.CharField(max_length=32, choices=DeliveryMethod.choices)
    status = models.CharField(max_length=20, choices=ApplicationStatus.choices, default=ApplicationStatus.DRAFT)
    # Denormalized from Payment (added in a later phase) for quick display —
    # Payment remains the source of truth once it exists.
    payment_status = models.CharField(max_length=20, choices=PaymentStatus.choices, default=PaymentStatus.PENDING)

    total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    remarks = models.TextField(blank=True)

    submitted_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    estimated_completion_date = models.DateField(null=True, blank=True)

    class Meta(InstitutionOwnedModel.Meta):
        verbose_name = "Application"
        verbose_name_plural = "Applications"

    def __str__(self):
        return self.application_number

    @staticmethod
    def generate_application_number(institution):
        # Based on the highest existing sequence number, not a row count —
        # a count collides with an already-used number as soon as any
        # application in the sequence has been deleted (e.g. a cancelled
        # draft), since the count then undercounts what's actually taken.
        # The zero-padded suffix sorts correctly lexicographically, so the
        # lexicographic max is also the numeric max within a prefix+year.
        prefix = (institution.slug or "APP")[:8].upper()
        year = timezone.now().year
        last_number = (
            Application.objects.filter(institution=institution, created_at__year=year)
            .order_by("-application_number")
            .values_list("application_number", flat=True)
            .first()
        )
        next_seq = int(last_number.rsplit("-", 1)[-1]) + 1 if last_number else 1
        return f"{prefix}-{year}-{next_seq:06d}"

    def recalculate_total(self):
        total = self.items.aggregate(total=models.Sum(models.F("price") * models.F("quantity")))["total"]
        self.total_amount = total or Decimal("0.00")
        self.save(update_fields=["total_amount"])

    def record_status_change(self, *, to_status, changed_by=None, remarks=""):
        StatusHistory.objects.create(
            application=self,
            from_status=self.status,
            to_status=to_status,
            changed_by=changed_by,
            remarks=remarks,
        )
        self.status = to_status


class ApplicationItem(BaseModel):
    """No status of its own — workflow status belongs only to Application."""

    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="items")
    document_type = models.ForeignKey("documents.DocumentType", on_delete=models.PROTECT, related_name="+")
    # Snapshotted from DocumentType.price at creation time — later price
    # changes must never retroactively alter an already-requested item.
    price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveIntegerField(default=1)

    class Meta(BaseModel.Meta):
        verbose_name = "Application Item"
        verbose_name_plural = "Application Items"

    def __str__(self):
        return f"{self.document_type.name} x{self.quantity}"

    @property
    def subtotal(self):
        return self.price * self.quantity


class StatusHistory(BaseModel):
    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="status_history")
    from_status = models.CharField(max_length=20, choices=ApplicationStatus.choices, blank=True)
    to_status = models.CharField(max_length=20, choices=ApplicationStatus.choices)
    changed_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    remarks = models.TextField(blank=True)

    class Meta(BaseModel.Meta):
        verbose_name = "Status History"
        verbose_name_plural = "Status Histories"

    def __str__(self):
        return f"{self.application.application_number}: {self.from_status} -> {self.to_status}"
