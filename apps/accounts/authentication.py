from django.conf import settings
from rest_framework import exceptions
from rest_framework.authentication import CSRFCheck
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken


def enforce_csrf(request):
    """Runs DRF's CSRF check against the current request, raising
    PermissionDenied on failure.

    Shared by CookieJWTAuthentication (below) and by any view whose
    state-changing action is reachable without a validated access-token
    cookie — e.g. RefreshView and LogoutView, which read the refresh-token
    cookie directly and so never go through CookieJWTAuthentication's own
    enforcement. Those views must call this explicitly.
    """
    check = CSRFCheck(lambda r: None)
    check.process_request(request)
    reason = check.process_view(request, None, (), {})
    if reason:
        raise exceptions.PermissionDenied(f"CSRF Failed: {reason}")


class CookieJWTAuthentication(JWTAuthentication):
    """Reads the access token from an HttpOnly cookie instead of the
    Authorization header. Tokens are never exposed to frontend JavaScript.

    Because authentication rides on an ambient cookie rather than a header
    the caller must attach explicitly, this is exactly the situation CSRF
    targets — so unsafe methods must also present a valid X-CSRFToken.
    SameSite=Lax already blocks the classic cross-site POST, but the CSRF
    token is kept as the defense-in-depth layer the spec requires.
    """

    def authenticate(self, request):
        raw_token = request.COOKIES.get(settings.AUTH_COOKIE_ACCESS)
        if raw_token is None:
            return None
        try:
            validated_token = self.get_validated_token(raw_token)
            user = self.get_user(validated_token)
        except (InvalidToken, exceptions.AuthenticationFailed):
            # A structurally valid but orphaned token (its user was deleted
            # or deactivated after the token was issued) must be treated the
            # same as an expired one — "not authenticated", not a hard
            # error. get_user() raises AuthenticationFailed for exactly that
            # case, which — left uncaught — turns into a 401 on every single
            # request this cookie is attached to, including ones the
            # frontend treats as fine to fail (see lib/api/client.js's
            # isMeEndpoint/isAuthEndpoint carve-outs). Since the cookie is
            # HttpOnly, the client can never clear it itself, so an
            # unrecognized 401 here becomes an unrecoverable reload loop —
            # not just a bad UX, an unrecoverable one.
            return None
        enforce_csrf(request)
        return user, validated_token
