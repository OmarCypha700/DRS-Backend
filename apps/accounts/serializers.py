from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from rest_framework import serializers

from .models import ApplicantProfile, RegistryOfficerProfile, User, UserRole


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate(self, attrs):
        # Django's ModelBackend already rejects an inactive user before ever
        # returning one (it checks is_active internally), so there's no
        # separate branch to distinguish "wrong password" from "deactivated
        # account" here — and that's the right call anyway: a distinct
        # message would leak account status to anyone probing an email
        # address, the same enumeration risk ForgotPasswordView deliberately
        # avoids below with its always-identical response.
        user = authenticate(
            request=self.context.get("request"),
            username=attrs["email"],
            password=attrs["password"],
        )
        if user is None:
            raise serializers.ValidationError("Invalid email or password.")
        attrs["user"] = user
        return attrs


class UserSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(read_only=True)
    profile_complete = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "first_name",
            "last_name",
            "full_name",
            "phone",
            "role",
            "is_active",
            "date_joined",
            "profile_complete",
            "can_manage_officers",
        )
        read_only_fields = ("id", "role", "is_active", "date_joined", "can_manage_officers")

    def get_profile_complete(self, obj):
        profile = getattr(obj, "applicant_profile", None)
        if profile is None:
            # Non-applicants (registry officers, admins) have no completion
            # requirement — only applicants need these fields to apply.
            return True
        return profile.is_complete


class UserUpdateSerializer(serializers.ModelSerializer):
    """Self-service subset of User fields — no role/permission fields."""

    class Meta:
        model = User
        fields = ("first_name", "last_name", "phone")


def _validate_django_password(value, user=None):
    try:
        validate_password(value, user=user)
    except DjangoValidationError as exc:
        raise serializers.ValidationError(list(exc.messages))
    return value


class RegisterSerializer(serializers.Serializer):
    """Applicant self-registration. There is no self-service path to the
    registry role: an officer is invited by another (officers.py) or made in
    Django Admin.
    """

    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    password_confirm = serializers.CharField(write_only=True, trim_whitespace=False)
    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150)

    def validate_email(self, value):
        value = value.lower()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("An account with this email already exists.")
        return value

    def validate_password(self, value):
        return _validate_django_password(value)

    def validate(self, attrs):
        if attrs["password"] != attrs["password_confirm"]:
            raise serializers.ValidationError({"password_confirm": "Passwords do not match."})
        return attrs

    def create(self, validated_data):
        validated_data.pop("password_confirm")
        password = validated_data.pop("password")

        user = User.objects.create_user(password=password, role=UserRole.APPLICANT, **validated_data)
        ApplicantProfile.objects.create(user=user)
        return user


class ForgotPasswordSerializer(serializers.Serializer):
    email = serializers.EmailField()


class ResetPasswordSerializer(serializers.Serializer):
    uid = serializers.CharField()
    token = serializers.CharField()
    new_password = serializers.CharField(write_only=True, trim_whitespace=False)
    new_password_confirm = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate(self, attrs):
        try:
            user_id = force_str(urlsafe_base64_decode(attrs["uid"]))
            user = User.objects.get(pk=user_id, is_active=True)
        except (User.DoesNotExist, ValueError, TypeError, OverflowError):
            raise serializers.ValidationError("This reset link is invalid or has expired.")

        if not default_token_generator.check_token(user, attrs["token"]):
            raise serializers.ValidationError("This reset link is invalid or has expired.")

        if attrs["new_password"] != attrs["new_password_confirm"]:
            raise serializers.ValidationError({"new_password_confirm": "Passwords do not match."})

        _validate_django_password(attrs["new_password"], user=user)

        attrs["user"] = user
        return attrs


class ChangePasswordSerializer(serializers.Serializer):
    """A signed-in user changing their own password. Needs `user` in context."""

    current_password = serializers.CharField(write_only=True, trim_whitespace=False)
    new_password = serializers.CharField(write_only=True, trim_whitespace=False)
    new_password_confirm = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_current_password(self, value):
        if not self.context["user"].check_password(value):
            raise serializers.ValidationError("Your current password is incorrect.")
        return value

    def validate(self, attrs):
        if attrs["new_password"] != attrs["new_password_confirm"]:
            raise serializers.ValidationError({"new_password_confirm": "Passwords do not match."})
        if attrs["new_password"] == attrs["current_password"]:
            raise serializers.ValidationError({"new_password": "Choose a password you are not already using."})
        try:
            _validate_django_password(attrs["new_password"], user=self.context["user"])
        except serializers.ValidationError as exc:
            raise serializers.ValidationError({"new_password": exc.detail})
        return attrs


class ApplicantProfileSerializer(serializers.ModelSerializer):
    """All fields are self-attested by the applicant — index number,
    program, and years are no longer registry-managed, so none are
    read-only. Individually optional here (partial PATCHes from the
    profile page must never 400 on missing fields); completeness for
    gating purposes is exposed separately via ApplicantProfile.is_complete.
    """

    class Meta:
        model = ApplicantProfile
        fields = ("index_number", "program", "year_started", "year_completed", "address")


class RegistryOfficerProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = RegistryOfficerProfile
        fields = ("employee_id", "department")
        read_only_fields = ("employee_id", "department")
