from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin
from django.db import models

from apps.core.models import BaseModel

from .managers import UserManager


class UserRole(models.TextChoices):
    APPLICANT = "applicant", "Applicant"
    REGISTRY_OFFICER = "registry_officer", "Registry Officer"


class User(BaseModel, AbstractBaseUser, PermissionsMixin):
    """Custom user. Super admins are plain Django superusers (role=None) —
    they only ever interact with the system via Django Admin.
    """

    email = models.EmailField(unique=True)
    first_name = models.CharField(max_length=150, blank=True)
    last_name = models.CharField(max_length=150, blank=True)
    phone = models.CharField(max_length=32, blank=True)

    role = models.CharField(max_length=20, choices=UserRole.choices, null=True, blank=True)
    institution = models.ForeignKey(
        "institutions.Institution",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="users",
    )

    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    date_joined = models.DateTimeField(auto_now_add=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    class Meta(BaseModel.Meta):
        verbose_name = "User"
        verbose_name_plural = "Users"

    def __str__(self):
        return self.email

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip() or self.email

    @property
    def is_applicant(self):
        return self.role == UserRole.APPLICANT

    @property
    def is_registry_officer(self):
        return self.role == UserRole.REGISTRY_OFFICER


class ApplicantProfile(BaseModel):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="applicant_profile")
    institution = models.ForeignKey(
        "institutions.Institution", on_delete=models.PROTECT, related_name="applicant_profiles"
    )
    index_number = models.CharField(max_length=64, blank=True)
    program = models.CharField(max_length=255, blank=True)
    year_started = models.PositiveIntegerField(null=True, blank=True)
    year_completed = models.PositiveIntegerField(null=True, blank=True)
    address = models.TextField(blank=True)

    class Meta(BaseModel.Meta):
        verbose_name = "Applicant Profile"
        verbose_name_plural = "Applicant Profiles"

    def __str__(self):
        return f"Applicant: {self.user.email}"

    @property
    def is_complete(self):
        # year_started is deliberately excluded — optional per the
        # application requirements, unlike the rest of these fields.
        return bool(
            self.index_number
            and self.program
            and self.year_completed
            and self.address
            and self.user.phone
        )


class RegistryOfficerProfile(BaseModel):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="registry_officer_profile")
    institution = models.ForeignKey(
        "institutions.Institution", on_delete=models.PROTECT, related_name="registry_officer_profiles"
    )
    employee_id = models.CharField(max_length=64, blank=True)
    department = models.CharField(max_length=255, blank=True)

    class Meta(BaseModel.Meta):
        verbose_name = "Registry Officer Profile"
        verbose_name_plural = "Registry Officer Profiles"

    def __str__(self):
        return f"Registry Officer: {self.user.email}"
