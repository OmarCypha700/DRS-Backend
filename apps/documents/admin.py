from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import DocumentType, Program


@admin.register(DocumentType)
class DocumentTypeAdmin(ModelAdmin):
    list_display = ("name", "code", "institution", "price", "is_active")
    list_filter = ("institution", "is_active")
    search_fields = ("name", "code")
    prepopulated_fields = {"code": ("name",)}
    readonly_fields = ("id", "created_at", "updated_at")


@admin.register(Program)
class ProgramAdmin(ModelAdmin):
    list_display = ("name", "institution", "is_active")
    list_filter = ("institution", "is_active")
    search_fields = ("name",)
    readonly_fields = ("id", "created_at", "updated_at")
