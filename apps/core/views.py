from django.db import connection
from django.db.utils import OperationalError
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.audit.utils import log_action

from .models import Branding
from .permissions import IsRegistryOfficer
from .serializers import BrandColorSerializer, BrandingSerializer


class HealthCheckView(APIView):
    """For load balancers / uptime monitors — deliberately exempt from auth,
    CSRF, and throttling, and unaffected by how often it's polled.
    """

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = []

    def get(self, request):
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
            database_ok = True
        except OperationalError:
            database_ok = False

        payload = {"status": "ok" if database_ok else "error", "database": "ok" if database_ok else "unreachable"}
        return Response(payload, status=status.HTTP_200_OK if database_ok else status.HTTP_503_SERVICE_UNAVAILABLE)


class BrandingView(APIView):
    """Public: every page, signed in or not, is drawn from this."""

    permission_classes = [AllowAny]
    authentication_classes = []
    # Its own, roomier limit: the frontend server asks on behalf of all visitors.
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "branding"

    def get(self, request):
        return Response(BrandingSerializer(Branding.load(), context={"request": request}).data)


class BrandColorView(APIView):
    """Registry officers choose the colour everyone sees."""

    permission_classes = [IsRegistryOfficer]

    def patch(self, request):
        serializer = BrandColorSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        branding = Branding.load()
        previous = branding.brand_color
        branding.brand_color = serializer.validated_data["brand_color"]
        branding.save()
        if previous != branding.brand_color:
            log_action(
                request=request,
                action="branding_color_changed",
                obj=branding,
                changes={"brand_color": [previous, branding.brand_color]},
            )
        return Response(BrandingSerializer(branding, context={"request": request}).data)
