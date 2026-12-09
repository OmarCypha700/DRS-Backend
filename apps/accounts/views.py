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
from rest_framework_simplejwt.tokens import RefreshToken

from apps.core.models import Branding

from .authentication import enforce_csrf
from .cookies import clear_auth_cookies, set_auth_cookies
from .models import User
from .serializers import (
    ApplicantProfileSerializer,
    ForgotPasswordSerializer,
    LoginSerializer,
    RegisterSerializer,
    RegistryOfficerProfileSerializer,
    ResetPasswordSerializer,
    UserSerializer,
    UserUpdateSerializer,
)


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
    """Applicant self-registration. Registry officers are created via Django
    Admin only, so this always produces an APPLICANT.
    """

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
        email = serializer.validated_data["email"].lower()

        user = User.objects.filter(email=email, is_active=True).first()
        if user is not None:
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            reset_url = f"{settings.FRONTEND_URL}/reset-password?uid={uid}&token={token}"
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
