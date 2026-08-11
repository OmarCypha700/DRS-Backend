from rest_framework import serializers

from .models import DocumentType


class DocumentTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = DocumentType
        fields = ("id", "name", "code", "description", "price", "is_active")
        read_only_fields = fields
