from decimal import Decimal

from django.db import transaction
from django.utils.text import slugify
from rest_framework import serializers

from apps.accounts.models import ApplicantProfile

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


# ---------------------------------------------------------------------------
# Registry management of the two lists above.
# ---------------------------------------------------------------------------
class _UniqueNameMixin:
    """Applicants choose by name, so two that differ only by capitals are one."""

    def validate_name(self, value):
        model = self.Meta.model
        # Saving an unchanged name must not trip over a duplicate made earlier.
        if self.instance and value.lower() == self.instance.name.lower():
            return value
        if model.objects.filter(name__iexact=value).exists():
            raise serializers.ValidationError(f"There is already a {model._meta.verbose_name.lower()} with this name.")
        return value


def _unused_code(name):
    base = slugify(name)[:32] or "document"
    code, number = base, 1
    while DocumentType.objects.filter(code=code).exists():
        number += 1
        suffix = f"-{number}"
        code = f"{base[: 32 - len(suffix)]}{suffix}"
    return code


class RegistryDocumentTypeSerializer(_UniqueNameMixin, serializers.ModelSerializer):
    name = serializers.CharField(max_length=255)
    price = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0"))

    class Meta:
        model = DocumentType
        fields = ("id", "name", "description", "price", "is_active")

    def create(self, validated_data):
        return super().create({**validated_data, "code": _unused_code(validated_data["name"])})


class RegistryProgramSerializer(_UniqueNameMixin, serializers.ModelSerializer):
    name = serializers.CharField(max_length=255)

    class Meta:
        model = Program
        fields = ("id", "name", "is_active")

    @transaction.atomic
    def update(self, instance, validated_data):
        previous = instance.name
        program = super().update(instance, validated_data)
        if program.name != previous:
            # Profiles hold the name itself. Applications keep what was submitted.
            ApplicantProfile.objects.filter(program=previous).update(program=program.name)
        return program
