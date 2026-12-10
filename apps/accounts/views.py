import logging

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.middleware.csrf import get_token
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.utils import get_md5_hash_password

from apps.audit.utils import log_action
from apps.core.models import Branding

from .authentication import enforce_csrf
from .cookies import clear_auth_cookies, set_auth_cookies
from .models import User
from .serializers import (
    ApplicantProfileSerializer,
    ChangePasswordSerializer,
    ForgotPasswordSerializer,
    LoginSerializer,
    RegisterSerializer,
    RegistryOfficerProfileSerializer,
    ResetPasswordSerializer,
    UserSerializer,
    UserUpdateSerializer,
)

logger = logging.getLogger(__name__)


class CsrfCookieView(APIView):
    """Sets the (non-HttpOnly) csrftoken cookie AND returns its value in the
    body. The frontend attaches that value as X-CSRFToken on subsequent
    unsafe requests — it can't just read the cookie itself when frontend and
    backend are on different domains (Vercel + PythonAnywhere here), since
    document.cookie can never see a cookie set for a different domain no
    matter what CORS/SameSite allows for request headers. Call once on app
    boot, before login.
    """

    permission_classes = [AllowAny]

    def get(self, request):
        return Response({"csrfToken": get_token(request)})


class LoginView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = "auth"

    def post(self, request):
        serializer = LoginSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]

        refresh = RefreshToken.for_user(user)
        csrf_token = get_token(request)  # rotates the CSRF cookie into this authenticated response too
        response = Response({"user": UserSerializer(user).data, "csrfToken": csrf_token}, status=status.HTTP_200_OK)
        set_auth_cookies(response, str(refresh.access_token), str(refresh))
        return response


class RegisterView(APIView):
    """Applicant self-registration, so this always produces an APPLICANT."""

    permission_classes = [AllowAny]
    throttle_scope = "auth"

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()

        refresh = RefreshToken.for_user(user)
        csrf_token = get_token(request)
        response = Response({"user": UserSerializer(user).data, "csrfToken": csrf_token}, status=status.HTTP_201_CREATED)
        set_auth_cookies(response, str(refresh.access_token), str(refresh))
        return response


def _check_still_valid(refresh):
    """simplejwt compares a token with the user's current password only when
    authenticating an access token, so refreshing has to check it too.
    """
    user = User.objects.filter(pk=refresh.get(api_settings.USER_ID_CLAIM), is_active=True).first()
    if user is None or refresh.get(api_settings.REVOKE_TOKEN_CLAIM) != get_md5_hash_password(user.password):
        raise TokenError("Token has been revoked.")


class RefreshView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = "auth"

    def post(self, request):
        # Called precisely when the access-token cookie is missing/expired —
        # i.e. the one case CookieJWTAuthentication's own CSRF enforcement
        # never runs for (see apps.accounts.authentication.enforce_csrf).
        # This endpoint rotates/blacklists the refresh token from an ambient
        # cookie, so it needs that same CSRF check explicitly.
        enforce_csrf(request)

        raw_refresh = request.COOKIES.get(settings.AUTH_COOKIE_REFRESH)
        if raw_refresh is None:
            return Response({"detail": "Refresh token missing."}, status=status.HTTP_401_UNAUTHORIZED)

        try:
            refresh = RefreshToken(raw_refresh)
            _check_still_valid(refresh)
            new_access = str(refresh.access_token)
            if settings.SIMPLE_JWT.get("ROTATE_REFRESH_TOKENS"):
                if settings.SIMPLE_JWT.get("BLACKLIST_AFTER_ROTATION"):
                    refresh.blacklist()
                refresh.set_jti()
                refresh.set_exp()
                refresh.set_iat()
                new_refresh = str(refresh)
            else:
                new_refresh = raw_refresh
        except TokenError:
            response = Response({"detail": "Refresh token invalid or expired."}, status=status.HTTP_401_UNAUTHORIZED)
            clear_auth_cookies(response)
            return response

        response = Response(status=status.HTTP_200_OK)
        set_auth_cookies(response, new_access, new_refresh)
        return response


class LogoutView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        # Reachable with no valid access-token cookie (that's the normal
        # case — the user is logging out), so, like RefreshView, this needs
        # its own explicit CSRF check rather than relying on
        # CookieJWTAuthentication's incidental one.
        enforce_csrf(request)

        raw_refresh = request.COOKIES.get(settings.AUTH_COOKIE_REFRESH)
        if raw_refresh:
            try:
                RefreshToken(raw_refresh).blacklist()
            except TokenError:
                pass

        response = Response(status=status.HTTP_204_NO_CONTENT)
        clear_auth_cookies(response)
        return response


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(UserSerializer(request.user).data)


class ForgotPasswordView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = "auth"

    # Always the same response, whether or not the email is registered —
    # otherwise this endpoint becomes an account-enumeration oracle.
    GENERIC_RESPONSE = {"detail": "If an account exists for this email, a password reset link has been sent."}

    def post(self, request):
        serializer = ForgotPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        # Case-insensitive: accounts made in the admin keep the capitals typed there.
        email = serializer.validated_data["email"]

        user = User.objects.filter(email__iexact=email, is_active=True).first()
        if user is not None:
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            reset_url = f"{settings.FRONTEND_URL}/reset-password?uid={uid}&token={token}"
            try:
                send_mail(
                    subject=f"Reset your {Branding.load().system_name} password",
                    message=(
                        f"Hi {user.first_name or user.email},\n\n"
                        f"Use the link below to reset your password. This link expires shortly and "
                        f"can only be used once.\n\n{reset_url}\n\n"
                        "If you didn't request this, you can safely ignore this email."
                    ),
                    from_email=settings.DEFAULT_FROM_EMAIL,
                    recipient_list=[user.email],
                    fail_silently=False,
                )
            except Exception:
                # An error response only for registered addresses would reveal
                # which ones they are.
                logger.exception("Failed to send a password reset email")

        return Response(self.GENERIC_RESPONSE)


class ResetPasswordView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = "auth"

    def post(self, request):
        serializer = ResetPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]
        user.set_password(serializer.validated_data["new_password"])
        user.save(update_fields=["password"])
        return Response({"detail": "Your password has been reset. You can now sign in."})


class ChangePasswordView(APIView):
    """Changes the signed-in user's password. Every other session ends; this
    one gets new tokens so it stays signed in.
    """

    permission_classes = [IsAuthenticated]
    # Limits guessing the current password from a borrowed session.
    throttle_scope = "auth"

    def post(self, request):
        user = request.user
        serializer = ChangePasswordSerializer(data=request.data, context={"user": user})
        serializer.is_valid(raise_exception=True)
        user.set_password(serializer.validated_data["new_password"])
        user.save(update_fields=["password"])
        log_action(request=request, action="password_changed", obj=user)

        refresh = RefreshToken.for_user(user)
        response = Response({"detail": "Your password has been changed.", "csrfToken": get_token(request)})
        set_auth_cookies(response, str(refresh.access_token), str(refresh))
        return response


class ProfileView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(self._serialize(request.user))

    def patch(self, request):
        user = request.user

        user_serializer = UserUpdateSerializer(user, data=request.data, partial=True)
        user_serializer.is_valid(raise_exception=True)
        user_serializer.save()

        profile_serializer = self._profile_serializer(user, data=request.data, partial=True)
        if profile_serializer is not None:
            profile_serializer.is_valid(raise_exception=True)
            profile_serializer.save()

        return Response(self._serialize(user))

    @staticmethod
    def _profile_serializer(user, **kwargs):
        if user.is_applicant and hasattr(user, "applicant_profile"):
            return ApplicantProfileSerializer(user.applicant_profile, **kwargs)
        if user.is_registry_officer and hasattr(user, "registry_officer_profile"):
            return RegistryOfficerProfileSerializer(user.registry_officer_profile, **kwargs)
        return None

    @staticmethod
    def _serialize(user):
        data = UserSerializer(user).data
        if user.is_applicant and hasattr(user, "applicant_profile"):
            data["profile"] = ApplicantProfileSerializer(user.applicant_profile).data
        elif user.is_registry_officer and hasattr(user, "registry_officer_profile"):
            data["profile"] = RegistryOfficerProfileSerializer(user.registry_officer_profile).data
        else:
            data["profile"] = None
        return data
