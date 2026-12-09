from django import forms
from django.contrib import admin
from django.core.files.uploadedfile import UploadedFile
from unfold.admin import ModelAdmin
from unfold.widgets import UnfoldAdminFileFieldWidget

from .branding import clean_logo_upload
from .models import Branding


class BrandingForm(forms.ModelForm):
    class Meta:
        model = Branding
        fields = ["system_name", "short_name", "institution_name", "motto", "logo"]
        widgets = {"logo": UnfoldAdminFileFieldWidget}

    def clean_logo(self):
        logo = self.cleaned_data.get("logo")
        # An unchanged or cleared logo isn't a new upload.
        if isinstance(logo, UploadedFile):
            return clean_logo_upload(logo)
        return logo


@admin.register(Branding)
class BrandingAdmin(ModelAdmin):
    form = BrandingForm
    list_display = ("system_name", "institution_name", "brand_color", "updated_at")
    readonly_fields = ("brand_color", "updated_at")
    fieldsets = (
        (None, {"fields": ("system_name", "short_name", "institution_name", "motto", "logo")}),
        (
            "Colour",
            {
                "fields": ("brand_color",),
                "description": "Registry officers change the colour in the web app, under Settings.",
            },
        ),
        (None, {"fields": ("updated_at",)}),
    )

    def has_add_permission(self, request):
        return super().has_add_permission(request) and not Branding.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False
