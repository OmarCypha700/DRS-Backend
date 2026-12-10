import logging

from django.conf import settings
from django.core.mail import send_mail

from apps.accounts.models import User, UserRole

from .models import Notification, NotificationType
from .webpush import send_web_push

logger = logging.getLogger(__name__)


def _create(*, recipient, notification_type, title, message, application=None):
    notification = Notification.objects.create(
        recipient=recipient,
        application=application,
        notification_type=notification_type,
        title=title,
        message=message,
    )
    _send_email(notification)
    _send_push(notification)
    return notification


def _send_push(notification):
    url = f"/applications/{notification.application_id}" if notification.application_id else "/notifications"
    if notification.notification_type == NotificationType.STAFF_CHANGE:
        url = "/registry/officers"
    unread_count = Notification.objects.filter(recipient=notification.recipient, is_read=False).count()
    try:
        send_web_push(
            user=notification.recipient,
            title=notification.title,
            body=notification.message,
            url=url,
            badge_count=unread_count,
        )
    except Exception:
        # Same principle as _send_email below — a push delivery problem
        # must never fail the request that triggered the notification.
        logger.exception("Failed to send push notification to %s", notification.recipient.email)


def _send_email(notification):
    try:
        send_mail(
            subject=notification.title,
            message=notification.message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[notification.recipient.email],
            fail_silently=False,
        )
        notification.email_sent = True
        notification.save(update_fields=["email_sent"])
    except Exception:
        # Email is a side effect, not the source of truth — the in-app
        # Notification row already exists regardless of whether the email
        # succeeds, so a mail-server hiccup must never fail the request
        # that triggered it (a status update, a payment).
        logger.exception("Failed to send notification email to %s", notification.recipient.email)


def _changed_by_is_applicant(application, changed_by):
    return changed_by.id == application.applicant_id


def notify_status_change(application, *, changed_by, remarks=""):
    """Applicant-facing. Skipped when the applicant changed their own
    application's status (e.g. self-cancel) — they already know, telling
    them would just be noise.
    """
    if changed_by is not None and _changed_by_is_applicant(application, changed_by):
        return None

    status_label = application.get_status_display()
    message = f"Your application {application.application_number} status changed to {status_label}."
    if remarks:
        message += f"\n\nRemarks: {remarks}"

    return _create(
        recipient=application.applicant,
        notification_type=NotificationType.STATUS_CHANGE,
        title=f"Application {application.application_number}: {status_label}",
        message=message,
        application=application,
    )


def notify_payment_received(payment):
    """Applicant-facing. Fired only on a confirmed successful payment."""
    application = payment.application
    return _create(
        recipient=application.applicant,
        notification_type=NotificationType.PAYMENT_RECEIVED,
        title=f"Payment received for {application.application_number}",
        message=(
            f"We’ve received your payment of {payment.currency} {payment.amount} "
            f"for application {application.application_number}."
        ),
        application=application,
    )


def notify_new_submission(application):
    """Registry-facing — every active registry officer gets one notification."""
    officers = User.objects.filter(role=UserRole.REGISTRY_OFFICER, is_active=True)
    notifications = [
        _create(
            recipient=officer,
            notification_type=NotificationType.NEW_SUBMISSION,
            title=f"New application submitted: {application.application_number}",
            message=(
                f"{application.applicant.full_name} submitted application "
                f"{application.application_number} for review. Total: {application.total_amount}."
            ),
            application=application,
        )
        for officer in officers
    ]
    return notifications


def notify_officer_change(*, title, message, excluding=()):
    """Registry-facing: someone's officer access was given or taken away."""
    officers = User.objects.filter(role=UserRole.REGISTRY_OFFICER, is_active=True).exclude(pk__in=excluding)
    return [
        _create(recipient=officer, notification_type=NotificationType.STAFF_CHANGE, title=title, message=message)
        for officer in officers
    ]
