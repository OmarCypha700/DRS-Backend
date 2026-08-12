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
    # samesite must match what the cookie was actually set with. Django's
    # delete_cookie() only marks the deletion Set-Cookie as Secure when
    # samesite="none" is passed explicitly — omitting it (the default) syncs
    # to samesite=None/no-Secure, and a cross-site response (this API and
    # the frontend are on different domains) with anything less than
    # SameSite=None; Secure gets silently dropped by the browser instead of
    # actually clearing the cookie. Without this, logout looks like it
    # worked client-side (the API call succeeds, local state clears) while
    # the real access/refresh cookies are left completely untouched — a
    # refresh just re-authenticates off them like nothing happened.
    response.delete_cookie(
        settings.AUTH_COOKIE_ACCESS, path=settings.AUTH_COOKIE_PATH, samesite=settings.AUTH_COOKIE_SAMESITE
    )
    response.delete_cookie(
        settings.AUTH_COOKIE_REFRESH, path=settings.AUTH_COOKIE_PATH, samesite=settings.AUTH_COOKIE_SAMESITE
    )
    return response
