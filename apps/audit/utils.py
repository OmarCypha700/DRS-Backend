from apps.core.utils import get_client_ip

from .models import AuditLog


def log_action(*, request=None, user=None, institution=None, action, obj=None, changes=None):
    """Writes one AuditLog row. Pass `request` when available so the actor's
    IP is captured; `user`/`institution` can be passed explicitly for
    system-initiated actions (e.g. the Paystack webhook, which has no
    authenticated request user).
    """
    request_user = getattr(request, "user", None)
    if request_user is not None and not request_user.is_authenticated:
        request_user = None

    AuditLog.objects.create(
        institution=institution or getattr(request_user, "institution", None),
        user=user or request_user,
        action=action,
        model_name=obj.__class__.__name__ if obj is not None else "",
        object_id=str(getattr(obj, "id", "")) if obj is not None else "",
        changes=changes or {},
        ip_address=get_client_ip(request) if request else None,
    )
