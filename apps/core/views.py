from django.db import connection
from django.db.utils import OperationalError
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView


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
