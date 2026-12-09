from apps.core.utils import get_client_ip

from .models import AuditLog


def log_action(*, request=None, user=None, action, obj=None, changes=None):
    """Writes one AuditLog row. Pass `request` when available so the actor
    and IP are captured; `user` can be passed explicitly for actions with no
    authenticated request user.
    """
    request_user = getattr(request, "user", None)
    if request_user is not None and not request_user.is_authenticated:
        request_user = None

    AuditLog.objects.create(
        user=user or request_user,
        action=action,
        model_name=obj.__class__.__name__ if obj is not None else "",
        object_id=str(getattr(obj, "id", "")) if obj is not None else "",
        changes=changes or {},
        ip_address=get_client_ip(request) if request else None,
    )
