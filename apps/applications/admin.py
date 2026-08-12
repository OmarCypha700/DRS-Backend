from django.contrib import admin
from unfold.admin import ModelAdmin, TabularInline

from .models import Application, ApplicationItem, StatusHistory


class ApplicationItemInline(TabularInline):
    model = ApplicationItem
    extra = 0
    readonly_fields = ("document_type", "price", "quantity")
    can_delete = False


class StatusHistoryInline(TabularInline):
    model = StatusHistory
    extra = 0
    readonly_fields = ("from_status", "to_status", "changed_by", "remarks", "created_at")
    can_delete = False
    ordering = ("created_at",)


@admin.register(Application)
class ApplicationAdmin(ModelAdmin):
    list_display = (
        "application_number",
        "applicant",
        "subject_full_name",
        "is_self_request",
        "institution",
        "status",
        "payment_status",
        "total_amount",
        "submitted_at",
    )
    list_filter = ("institution", "status", "payment_status", "delivery_method", "is_self_request")
    search_fields = ("application_number", "applicant__email", "subject_full_name", "subject_index_number")
    readonly_fields = ("id", "application_number", "total_amount", "created_at", "updated_at")
    inlines = [ApplicationItemInline, StatusHistoryInline]
