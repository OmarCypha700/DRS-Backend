from django.contrib import admin
from django.contrib.auth.admin import GroupAdmin as DjangoGroupAdmin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.contrib.auth.models import Group
from unfold.admin import ModelAdmin
from unfold.forms import AdminPasswordChangeForm, UserChangeForm, UserCreationForm

from .models import ApplicantProfile, RegistryOfficerProfile, User


@admin.register(User)
class UserAdmin(DjangoUserAdmin, ModelAdmin):
    # Unfold's own user forms are required, not just styling: without them its
    # theme draws the password hash with no way to reset the password. The
    # fieldsets below still decide which fields appear.
    form = UserChangeForm
    add_form = UserCreationForm
    change_password_form = AdminPasswordChangeForm
    ordering = ("email",)
    list_display = ("email", "full_name", "role", "can_manage_officers", "is_active", "is_staff")
    list_filter = ("role", "can_manage_officers", "is_active", "is_staff")
    search_fields = ("email", "first_name", "last_name")
    readonly_fields = ("id", "date_joined", "last_login")

    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Personal info", {"fields": ("first_name", "last_name", "phone")}),
        (
            "Role",
            {
                "fields": ("role", "can_manage_officers"),
                "description": "A registry officer with “can manage officers” ticked can also add and "
                "change document types, prices and programs.",
            },
        ),
        ("Permissions", {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")}),
        ("Important dates", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "password1", "password2", "role", "can_manage_officers", "is_staff", "is_superuser"),
            },
        ),
    )


@admin.register(ApplicantProfile)
class ApplicantProfileAdmin(ModelAdmin):
    list_display = ("user", "index_number", "program", "year_completed")
    search_fields = ("user__email", "index_number", "program")


@admin.register(RegistryOfficerProfile)
class RegistryOfficerProfileAdmin(ModelAdmin):
    list_display = ("user", "employee_id", "department")
    search_fields = ("user__email", "employee_id", "department")


# Group is auto-registered by django.contrib.auth with the stock (unstyled)
# ModelAdmin — swap it for a themed one so it doesn't stick out in a sidebar
# where everything else is unfold-styled.
admin.site.unregister(Group)


@admin.register(Group)
class GroupAdmin(DjangoGroupAdmin, ModelAdmin):
    pass
