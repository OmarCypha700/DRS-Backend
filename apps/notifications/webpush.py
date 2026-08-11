import json
import logging

from django.conf import settings
from pywebpush import WebPushException, webpush

from .models import PushSubscription

logger = logging.getLogger(__name__)


def send_web_push(*, user, title, body, url="/", badge_count=0):
    """Fans a push message out to every subscription the user has
    registered (one per browser/device). A dead subscription (the push
    service returns 404/410 — the user uninstalled, cleared storage, etc.)
    is deleted so it isn't retried forever; any other failure is logged and
    otherwise ignored, since a push delivery problem must never break
    notification creation itself.
    """
    if not settings.VAPID_PRIVATE_KEY:
        return

    payload = json.dumps({"title": title, "body": body, "url": url, "badgeCount": badge_count})
    subscriptions = PushSubscription.objects.filter(user=user)

    for subscription in subscriptions:
        try:
            webpush(
                subscription_info={
                    "endpoint": subscription.endpoint,
                    "keys": {"p256dh": subscription.p256dh, "auth": subscription.auth},
                },
                data=payload,
                vapid_private_key=settings.VAPID_PRIVATE_KEY,
                vapid_claims={"sub": f"mailto:{settings.VAPID_ADMIN_EMAIL}"},
            )
        except WebPushException as exc:
            status_code = getattr(exc.response, "status_code", None)
            if status_code in (404, 410):
                subscription.delete()
            else:
                logger.warning("Web push failed for %s: %s", subscription.endpoint, exc)
