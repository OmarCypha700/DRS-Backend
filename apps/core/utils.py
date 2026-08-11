import random
import string


def generate_reference_number(prefix: str, length: int = 8) -> str:
    """Generates a human-readable unique-ish reference, e.g. 'TRX-4F8A21C9'.

    Callers that require guaranteed uniqueness (e.g. Application.application_number)
    must still retry on IntegrityError against the DB unique constraint.
    """
    suffix = "".join(random.choices(string.ascii_uppercase + string.digits, k=length))
    return f"{prefix}-{suffix}"


def get_client_ip(request) -> str | None:
    forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")
