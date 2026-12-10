"""Registry officer accounts: invite, resend, deactivate, reactivate.

Every officer can see the list. Only those chosen in Django admin
(`User.can_manage_officers`) can change it, and not each other. Each change also
asks for the officer's own password, is audit-logged, and is announced to every
other officer, so one borrowed account cannot quietly add another.
"""

import logging

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework import serializers, status
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.permissions import SAFE_METHODS
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.utils import log_action
from apps.core.models import Branding
from apps.core.permissions import IsRegistryManager, IsRegistryOfficer
from apps.notifications.services import notify_officer_change

from .models import RegistryOfficerProfile, User, UserRole

logger = logging.getLogger(__name__)


class CanManageOfficers(IsRegistryManager):
    message = "Only officers chosen to manage officer accounts can do this."


def _managed_in_admin(user):
    """Accounts the app never changes. Covering other managers means one
    compromised manager cannot remove the rest.
    """
    return user.is_staff or user.is_superuser or user.can_manage_officers


class InviteNotSent(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "The invitation email could not be sent, so nothing was changed. Check the email settings."
    default_code = "invite_not_sent"


def _status(user):
    if not user.is_active:
        return "deactivated"
    return "active" if user.has_usable_password() else "invited"


class OfficerSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(read_only=True)
    employee_id = serializers.SerializerMethodField()
    department = serializers.SerializerMethodField()
    status = serializers.SerializerMethodField()
    is_you = serializers.SerializerMethodField()
    managed_in_admin = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "full_name",
            "employee_id",
            "department",
            "status",
            "is_you",
            "can_manage_officers",
            "managed_in_admin",
        )

    def _profile_value(self, user, field):
        # Officers made in Django admin may have no profile.
        return getattr(getattr(user, "registry_officer_profile", None), field, "")

    def get_employee_id(self, user):
        return self._profile_value(user, "employee_id")

    def get_department(self, user):
        return self._profile_value(user, "department")

    def get_status(self, user):
        return _status(user)

    def get_is_you(self, user):
        return user.pk == self.context["request"].user.pk

    def get_managed_in_admin(self, user):
        return _managed_in_admin(user)


class ConfirmPasswordSerializer(serializers.Serializer):
    """The acting officer's own password, so an unattended or stolen session
    is not enough to change who has access.
    """

    current_password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_current_password(self, value):
        if not self.context["request"].user.check_password(value):
            raise serializers.ValidationError("Your password is incorrect.")
        return value


class InviteSerializer(ConfirmPasswordSerializer):
    email = serializers.EmailField()
    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150)
    employee_id = serializers.CharField(max_length=64, required=False, allow_blank=True)
    department = serializers.CharField(max_length=255, required=False, allow_blank=True)

    def validate_email(self, value):
        value = value.lower()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("An account with this email already exists.")
        return value


def _send_invite(officer, invited_by):
    branding = Branding.load()
    uid = urlsafe_base64_encode(force_bytes(officer.pk))
    token = default_token_generator.make_token(officer)
    link = f"{settings.FRONTEND_URL}/reset-password?uid={uid}&token={token}&invite=1"
    days = settings.PASSWORD_RESET_TIMEOUT // 86400
    try:
        send_mail(
            subject=f"Your {branding.system_name} registry account",
            message=(
                f"Hi {officer.first_name},\n\n"
                f"{invited_by.full_name} ({invited_by.email}) invited you to {branding.system_name} "
                f"as a registry officer. Choose your password here:\n\n{link}\n\n"
                f"The link works once and expires in {days} days. After that, use "
                f'"Forgot password?" on the sign-in page with {officer.email}.\n\n'
                "If you weren't expecting this, you can ignore this email."
            ),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[officer.email],
            fail_silently=False,
        )
    except Exception as exc:
        logger.exception("Failed to send officer invitation to %s", officer.email)
        raise InviteNotSent() from exc


def _record(request, action, officer, summary):
    log_action(request=request, action=action, obj=officer, changes={"email": officer.email})
    actor = request.user
    transaction.on_commit(
        lambda: notify_officer_change(
            title=f"Registry access: {officer.full_name} {summary}",
            message=(
                f"{actor.full_name} ({actor.email}): {officer.full_name} ({officer.email}) {summary}. "
                "If this was not expected, check the Officers page."
            ),
            excluding=[actor.pk, officer.pk],
        )
    )


class OfficerView(APIView):
    permission_classes = [IsRegistryOfficer]

    @property
    def throttle_scope(self):
        # Changes check a password, so limit guessing; listing is not limited.
        return None if self.request.method in SAFE_METHODS else "auth"

    def officers(self):
        return User.objects.filter(role=UserRole.REGISTRY_OFFICER).select_related("registry_officer_profile")

    def serialize(self, data, **kwargs):
        return OfficerSerializer(data, context={"request": self.request}, **kwargs).data


class OfficerListView(OfficerView):
    def get_permissions(self):
        if self.request.method in SAFE_METHODS:
            return [IsRegistryOfficer()]
        return [CanManageOfficers()]

    def get(self, request):
        officers = self.officers().order_by("-is_active", "first_name", "last_name", "email")
        return Response(self.serialize(officers, many=True))

    @transaction.atomic
    def post(self, request):
        serializer = InviteSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        # Only these fields are taken from the request: the role is fixed here.
        officer = User.objects.create_user(
            email=data["email"],
            password=None,
            first_name=data["first_name"],
            last_name=data["last_name"],
            role=UserRole.REGISTRY_OFFICER,
        )
        RegistryOfficerProfile.objects.create(
            user=officer,
            employee_id=data.get("employee_id", ""),
            department=data.get("department", ""),
        )
        _send_invite(officer, request.user)
        _record(request, "officer_invited", officer, "was invited")
        return Response(self.serialize(officer), status=status.HTTP_201_CREATED)


class OfficerActionView(OfficerView):
    """One change to one officer. Subclasses say what it is in `apply`."""

    permission_classes = [CanManageOfficers]

    @transaction.atomic
    def post(self, request, pk):
        officer = get_object_or_404(self.officers(), pk=pk)
        if officer.pk == request.user.pk:
            raise ValidationError("You cannot change your own access.")
        # Not found rather than refused: these are not the app's to change.
        if _managed_in_admin(officer):
            raise Http404
        ConfirmPasswordSerializer(data=request.data, context={"request": request}).is_valid(raise_exception=True)
        self.apply(request, officer)
        return Response(self.serialize(officer))


class ResendInviteView(OfficerActionView):
    def apply(self, request, officer):
        if _status(officer) != "invited":
            raise ValidationError("Only an officer who has not set a password yet can be invited again.")
        _send_invite(officer, request.user)
        _record(request, "officer_invite_resent", officer, "was sent a new invitation")


class DeactivateOfficerView(OfficerActionView):
    def apply(self, request, officer):
        if not officer.is_active:
            raise ValidationError("This account is already deactivated.")
        officer.is_active = False
        officer.save(update_fields=["is_active"])
        _record(request, "officer_deactivated", officer, "was deactivated")


class ReactivateOfficerView(OfficerActionView):
    """The old password is discarded, so nothing signed in or remembered from
    before comes back: the officer chooses a new one from an emailed link.
    """

    def apply(self, request, officer):
        if officer.is_active:
            raise ValidationError("This account is already active.")
        officer.is_active = True
        officer.set_unusable_password()
        officer.save(update_fields=["is_active", "password"])
        _send_invite(officer, request.user)
        _record(request, "officer_reactivated", officer, "had access restored")
