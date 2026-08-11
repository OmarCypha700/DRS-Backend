from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from .models import ApplicantProfile, RegistryOfficerProfile, User


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    ordering = ("email",)
    list_display = ("email", "full_name", "role", "institution", "is_active", "is_staff")
    list_filter = ("role", "institution", "is_active", "is_staff")
    search_fields = ("email", "first_name", "last_name")
    readonly_fields = ("id", "date_joined", "last_login")

    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Personal info", {"fields": ("first_name", "last_name", "phone")}),
        ("Role & Institution", {"fields": ("role", "institution")}),
        ("Permissions", {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")}),
        ("Important dates", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "password1", "password2", "role", "institution", "is_staff", "is_superuser"),
            },
        ),
    )


@admin.register(ApplicantProfile)
class ApplicantProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "institution", "index_number", "program", "year_completed")
    list_filter = ("institution",)
    search_fields = ("user__email", "index_number", "program")


@admin.register(RegistryOfficerProfile)
class RegistryOfficerProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "institution", "employee_id", "department")
    list_filter = ("institution",)
    search_fields = ("user__email", "employee_id", "department")
