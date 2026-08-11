from django.conf import settings


def _cookie_kwargs(max_age):
    return {
        "max_age": max_age,
        "httponly": settings.AUTH_COOKIE_HTTPONLY,
        "secure": settings.AUTH_COOKIE_SECURE,
        "samesite": settings.AUTH_COOKIE_SAMESITE,
        "path": settings.AUTH_COOKIE_PATH,
    }


def set_auth_cookies(response, access_token: str, refresh_token: str):
    access_lifetime = settings.SIMPLE_JWT["ACCESS_TOKEN_LIFETIME"]
    refresh_lifetime = settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"]

    response.set_cookie(
        settings.AUTH_COOKIE_ACCESS, access_token, **_cookie_kwargs(int(access_lifetime.total_seconds()))
    )
    response.set_cookie(
        settings.AUTH_COOKIE_REFRESH, refresh_token, **_cookie_kwargs(int(refresh_lifetime.total_seconds()))
    )
    return response


def clear_auth_cookies(response):
    response.delete_cookie(settings.AUTH_COOKIE_ACCESS, path=settings.AUTH_COOKIE_PATH)
    response.delete_cookie(settings.AUTH_COOKIE_REFRESH, path=settings.AUTH_COOKIE_PATH)
    return response
