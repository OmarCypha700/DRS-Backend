from rest_framework.permissions import IsAuthenticated
from rest_framework.viewsets import ReadOnlyModelViewSet

from .models import DocumentType, Program
from .serializers import DocumentTypeSerializer, ProgramSerializer


class DocumentTypeViewSet(ReadOnlyModelViewSet):
    """Read-only for everyone — document types and pricing are configured
    by the Super Administrator via Django Admin only.
    """

    serializer_class = DocumentTypeSerializer
    permission_classes = [IsAuthenticated]
    search_fields = ["name", "code"]
    queryset = DocumentType.objects.filter(is_active=True)


class ProgramViewSet(ReadOnlyModelViewSet):
    """Read-only for everyone — programs are configured by the Super
    Administrator via Django Admin only. Powers the program dropdown on the
    applicant profile and application forms.
    """

    serializer_class = ProgramSerializer
    permission_classes = [IsAuthenticated]
    search_fields = ["name"]
    queryset = Program.objects.filter(is_active=True)
