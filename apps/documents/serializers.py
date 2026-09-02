from rest_framework import serializers

from .models import DocumentType, Program


class DocumentTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = DocumentType
        fields = ("id", "name", "code", "description", "price", "is_active")
        read_only_fields = fields


class ProgramSerializer(serializers.ModelSerializer):
    class Meta:
        model = Program
        fields = ("id", "name", "is_active")
        read_only_fields = fields
