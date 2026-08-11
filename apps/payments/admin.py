from django.contrib import admin

from .models import Payment, PaystackConfig


@admin.register(PaystackConfig)
class PaystackConfigAdmin(admin.ModelAdmin):
    list_display = ("institution", "currency", "is_live")
    readonly_fields = ("id", "created_at", "updated_at")


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("reference", "application", "institution", "amount", "currency", "status", "paid_at")
    list_filter = ("institution", "status", "currency")
    search_fields = ("reference", "application__application_number", "paystack_transaction_id")
    readonly_fields = ("id", "reference", "paystack_transaction_id", "paid_at", "created_at", "updated_at")
