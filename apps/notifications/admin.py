from django.contrib import admin

from .models import Notification, PushSubscription


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("title", "recipient", "notification_type", "is_read", "email_sent", "created_at")
    list_filter = ("institution", "notification_type", "is_read", "email_sent")
    search_fields = ("title", "message", "recipient__email")
    readonly_fields = ("id", "created_at", "updated_at")


@admin.register(PushSubscription)
class PushSubscriptionAdmin(admin.ModelAdmin):
    list_display = ("user", "endpoint", "user_agent", "created_at")
    search_fields = ("user__email", "endpoint")
    readonly_fields = ("id", "created_at", "updated_at")
