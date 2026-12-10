from django.db import transaction
from rest_framework.mixins import CreateModelMixin, ListModelMixin, UpdateModelMixin
from rest_framework.parsers import JSONParser
from rest_framework.permissions import SAFE_METHODS, IsAuthenticated
from rest_framework.viewsets import GenericViewSet, ReadOnlyModelViewSet

from apps.audit.utils import log_action
from apps.core.permissions import IsRegistryManager, IsRegistryOfficer

from .models import DocumentType, Program
from .serializers import (
    DocumentTypeSerializer,
    ProgramSerializer,
    RegistryDocumentTypeSerializer,
    RegistryProgramSerializer,
)


class DocumentTypeViewSet(ReadOnlyModelViewSet):
    """The document types on offer. Read-only; managed through the registry
    viewset below.
    """

    serializer_class = DocumentTypeSerializer
    permission_classes = [IsAuthenticated]
    search_fields = ["name", "code"]
    queryset = DocumentType.objects.filter(is_active=True)


class ProgramViewSet(ReadOnlyModelViewSet):
    """The programs on offer, for the dropdown on the applicant profile and
    application forms. Read-only; managed through the registry viewset below.
    """

    serializer_class = ProgramSerializer
    permission_classes = [IsAuthenticated]
    search_fields = ["name"]
    queryset = Program.objects.filter(is_active=True)


class _CatalogueViewSet(ListModelMixin, CreateModelMixin, UpdateModelMixin, GenericViewSet):
    """Every officer sees the whole list, hidden items included; only managers
    change it. There is no delete: past requests refer to these, so an item is
    hidden instead. Every change is audit-logged.
    """

    http_method_names = ["get", "post", "patch", "head", "options"]
    pagination_class = None
    filter_backends = []
    # In a form post DRF reads a missing checkbox as False, which would create
    # items already hidden.
    parser_classes = [JSONParser]
    audit_name = ""

    def get_permissions(self):
        return [IsRegistryOfficer()] if self.request.method in SAFE_METHODS else [IsRegistryManager()]

    @transaction.atomic
    def perform_create(self, serializer):
        item = serializer.save()
        changes = {field: str(value) for field, value in serializer.validated_data.items()}
        log_action(request=self.request, action=f"{self.audit_name}_created", obj=item, changes=changes)

    @transaction.atomic
    def perform_update(self, serializer):
        before = {field: getattr(serializer.instance, field) for field in serializer.validated_data}
        item = serializer.save()
        changes = {
            field: [str(old), str(getattr(item, field))] for field, old in before.items() if getattr(item, field) != old
        }
        if changes:
            log_action(request=self.request, action=f"{self.audit_name}_updated", obj=item, changes=changes)


class RegistryDocumentTypeViewSet(_CatalogueViewSet):
    serializer_class = RegistryDocumentTypeSerializer
    queryset = DocumentType.objects.order_by("name")
    audit_name = "document_type"


class RegistryProgramViewSet(_CatalogueViewSet):
    serializer_class = RegistryProgramSerializer
    queryset = Program.objects.order_by("name")
    audit_name = "program"
