from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import Payment


@admin.register(Payment)
class PaymentAdmin(ModelAdmin):
    list_display = ("reference", "application", "amount", "currency", "status", "paid_at")
    list_filter = ("status", "currency")
    search_fields = ("reference", "application__application_number", "paystack_transaction_id")
    readonly_fields = ("id", "reference", "paystack_transaction_id", "paid_at", "created_at", "updated_at")
