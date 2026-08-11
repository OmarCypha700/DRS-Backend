from rest_framework.views import exception_handler as drf_exception_handler


def custom_exception_handler(exc, context):
    """Wraps DRF's default handler to return a consistent error envelope:

    { "success": false, "error": { "code": str, "message": str, "details": ... } }
    """
    response = drf_exception_handler(exc, context)

    if response is None:
        return None

    detail = response.data
    message = "Request failed."
    if isinstance(detail, dict) and "detail" in detail:
        message = str(detail["detail"])
    elif isinstance(detail, list) and detail:
        message = str(detail[0])
    elif isinstance(detail, dict):
        first_key = next(iter(detail), None)
        if first_key is not None:
            first_val = detail[first_key]
            message = str(first_val[0]) if isinstance(first_val, list) else str(first_val)

    response.data = {
        "success": False,
        "error": {
            "code": exc.__class__.__name__,
            "message": message,
            "details": detail,
        },
    }
    return response
