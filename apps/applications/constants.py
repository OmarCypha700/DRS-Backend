from django.db import models


class ApplicationStatus(models.TextChoices):
    # Internal-only pre-payment state — a real DB row is needed while the
    # applicant is building the request and so Paystack has a stable
    # Payment row to reconcile against. Never shown to registry, never a
    # user-facing status filter option, and applications never return to it
    # once submitted. Applicant-visible statuses are exactly the other four.
    DRAFT = "draft", "Draft"
    SUBMITTED = "submitted", "Submitted"
    UNDER_REVIEW = "under_review", "Under Review"
    READY = "ready", "Ready"
    REJECTED = "rejected", "Rejected"


class PaymentStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    PAID = "paid", "Paid"
    FAILED = "failed", "Failed"
    REFUNDED = "refunded", "Refunded"


class DeliveryMethod(models.TextChoices):
    EMAIL = "email", "Email"
    PHYSICAL_COLLECTION = "physical_collection", "Physical Collection"


# Statuses an applicant may still delete from — once registry starts working
# an application (under_review and beyond), only registry can change it.
# Deletion is a hard delete (see ApplicationViewSet.destroy), not a status.
APPLICANT_DELETABLE_STATUSES = {ApplicationStatus.DRAFT, ApplicationStatus.SUBMITTED}
