from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import DocumentType


@admin.register(DocumentType)
class DocumentTypeAdmin(ModelAdmin):
    list_display = ("name", "code", "institution", "price", "is_active")
    list_filter = ("institution", "is_active")
    search_fields = ("name", "code")
    prepopulated_fields = {"code": ("name",)}
    readonly_fields = ("id", "created_at", "updated_at")
