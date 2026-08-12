from django.contrib import admin
from django.contrib.auth.admin import GroupAdmin as DjangoGroupAdmin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.contrib.auth.models import Group
from unfold.admin import ModelAdmin

from .models import ApplicantProfile, RegistryOfficerProfile, User

# Unfold ships styled forms (UserChangeForm/UserCreationForm) for the auth
# User model, but this project uses a custom email-based User with no
# `username` field — those stock forms assume Django's default field set, so
# they're skipped here. ModelAdmin alone still gets the full themed
# changelist/sidebar/filters; only the add/change form styling is unstyled
# Django, which is a fine trade for not risking the custom fieldsets below.


@admin.register(User)
class UserAdmin(DjangoUserAdmin, ModelAdmin):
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
class ApplicantProfileAdmin(ModelAdmin):
    list_display = ("user", "institution", "index_number", "program", "year_completed")
    list_filter = ("institution",)
    search_fields = ("user__email", "index_number", "program")


@admin.register(RegistryOfficerProfile)
class RegistryOfficerProfileAdmin(ModelAdmin):
    list_display = ("user", "institution", "employee_id", "department")
    list_filter = ("institution",)
    search_fields = ("user__email", "employee_id", "department")


# Group is auto-registered by django.contrib.auth with the stock (unstyled)
# ModelAdmin — swap it for a themed one so it doesn't stick out in a sidebar
# where everything else is unfold-styled.
admin.site.unregister(Group)


@admin.register(Group)
class GroupAdmin(DjangoGroupAdmin, ModelAdmin):
    pass
