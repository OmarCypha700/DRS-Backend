from rest_framework.permissions import IsAuthenticated
from rest_framework.viewsets import ReadOnlyModelViewSet

from apps.core.mixins import InstitutionScopedQuerySetMixin

from .models import DocumentType
from .serializers import DocumentTypeSerializer


class DocumentTypeViewSet(InstitutionScopedQuerySetMixin, ReadOnlyModelViewSet):
    """Read-only for everyone — document types and pricing are configured
    by the Super Administrator via Django Admin only.
    """

    serializer_class = DocumentTypeSerializer
    permission_classes = [IsAuthenticated]
    search_fields = ["name", "code"]
    queryset = DocumentType.objects.filter(is_active=True)
