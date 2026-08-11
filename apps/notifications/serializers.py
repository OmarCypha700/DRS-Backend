from rest_framework import serializers

from .models import Notification, PushSubscription


class NotificationSerializer(serializers.ModelSerializer):
    application_number = serializers.CharField(source="application.application_number", read_only=True, default=None)

    class Meta:
        model = Notification
        fields = (
            "id",
            "notification_type",
            "title",
            "message",
            "application",
            "application_number",
            "is_read",
            "read_at",
            "created_at",
        )
        read_only_fields = fields


class PushSubscriptionSerializer(serializers.ModelSerializer):
    keys = serializers.DictField(write_only=True)

    class Meta:
        model = PushSubscription
        fields = ("endpoint", "keys", "user_agent")

    def validate_keys(self, value):
        if "p256dh" not in value or "auth" not in value:
            raise serializers.ValidationError("Subscription keys must include 'p256dh' and 'auth'.")
        return value

    def create(self, validated_data):
        keys = validated_data.pop("keys")
        user = self.context["request"].user
        subscription, _ = PushSubscription.objects.update_or_create(
            endpoint=validated_data["endpoint"],
            defaults={
                "user": user,
                "p256dh": keys["p256dh"],
                "auth": keys["auth"],
                "user_agent": validated_data.get("user_agent", ""),
            },
        )
        return subscription
