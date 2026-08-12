from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import Institution


@admin.register(Institution)
class InstitutionAdmin(ModelAdmin):
    list_display = ("name", "slug", "email", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("name", "slug", "email")
    prepopulated_fields = {"slug": ("name",)}
    readonly_fields = ("id", "created_at", "updated_at")
