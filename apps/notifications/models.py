from django.db import models

from apps.core.models import BaseModel, InstitutionOwnedModel


class NotificationType(models.TextChoices):
    STATUS_CHANGE = "status_change", "Status Change"
    PAYMENT_RECEIVED = "payment_received", "Payment Received"
    NEW_SUBMISSION = "new_submission", "New Submission"


class Notification(InstitutionOwnedModel):
    """Recipient-agnostic — the same model serves applicants and registry
    officers alike, scoped entirely by `recipient`. No role branching needed
    on read; who gets notified is decided at creation time in
    apps.notifications.services.
    """

    recipient = models.ForeignKey("accounts.User", on_delete=models.CASCADE, related_name="notifications")
    application = models.ForeignKey(
        "applications.Application", on_delete=models.CASCADE, null=True, blank=True, related_name="notifications"
    )
    notification_type = models.CharField(max_length=32, choices=NotificationType.choices)
    title = models.CharField(max_length=255)
    message = models.TextField()
    is_read = models.BooleanField(default=False)
    read_at = models.DateTimeField(null=True, blank=True)
    email_sent = models.BooleanField(default=False)

    class Meta(InstitutionOwnedModel.Meta):
        verbose_name = "Notification"
        verbose_name_plural = "Notifications"

    def __str__(self):
        return f"{self.title} -> {self.recipient.email}"


class PushSubscription(BaseModel):
    """One row per browser/device a user has enabled push on — a user can
    have several. Not institution-owned like Notification: a subscription
    belongs to the browser endpoint, not any one institution's data.
    """

    user = models.ForeignKey("accounts.User", on_delete=models.CASCADE, related_name="push_subscriptions")
    endpoint = models.URLField(max_length=500, unique=True)
    p256dh = models.CharField(max_length=255)
    auth = models.CharField(max_length=255)
    user_agent = models.CharField(max_length=255, blank=True)

    class Meta(BaseModel.Meta):
        verbose_name = "Push Subscription"
        verbose_name_plural = "Push Subscriptions"

    def __str__(self):
        return f"Push subscription for {self.user.email}"
