from rest_framework import serializers

from .models import Payment


class PaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payment
        fields = (
            "id",
            "application",
            "amount",
            "currency",
            "status",
            "reference",
            "paystack_transaction_id",
            "paid_at",
            "created_at",
        )
        read_only_fields = fields


class InitializePaymentSerializer(serializers.Serializer):
    application_id = serializers.UUIDField()
