from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet, ReadOnlyModelViewSet

from apps.core.permissions import IsApplicant, IsRegistryOfficer
from apps.notifications.services import notify_new_submission, notify_status_change

from .constants import APPLICANT_DELETABLE_STATUSES, ApplicationStatus, PaymentStatus
from .exports import export_applications_csv, export_applications_xlsx
from .filters import RegistryApplicationFilter
from .models import Application
from .reports import build_summary_report, export_summary_csv, export_summary_xlsx
from .serializers import (
    ApplicationDetailSerializer,
    ApplicationListSerializer,
    ApplicationWriteSerializer,
    BulkStatusUpdateSerializer,
    RegistryApplicationDetailSerializer,
    RegistryApplicationListSerializer,
    RegistryStatusUpdateSerializer,
    ensure_documents_still_offered,
    validate_status_transition,
)

_UNSET = object()


def _report_for(queryset, params):
    def day(name):
        # A malformed value has already been rejected or ignored by the filterset.
        try:
            return parse_date(params.get(name, ""))
        except ValueError:
            return None

    return build_summary_report(queryset, start=day("submitted_after"), end=day("submitted_before"))


def _apply_status_transition(application, *, changed_by, status, remarks="", estimated_completion_date=_UNSET):
    """Shared by the single and bulk registry status-update actions so a
    transition is always recorded, saved, and dated identically either way.
    `estimated_completion_date` uses a sentinel default so "not provided"
    (bulk never sends it) is distinguishable from "explicitly cleared"
    (single-item form sending null).
    """
    application.record_status_change(to_status=status, changed_by=changed_by, remarks=remarks)
    application.remarks = remarks or application.remarks
    if estimated_completion_date is not _UNSET:
        application.estimated_completion_date = estimated_completion_date
    if status == ApplicationStatus.READY and application.completed_at is None:
        application.completed_at = timezone.now()
    application.save(update_fields=["status", "remarks", "estimated_completion_date", "completed_at"])
    notify_status_change(application, changed_by=changed_by, remarks=remarks)


def _drop_stale_prefetch_cache(application):
    # get_queryset() prefetches items/status_history for list/retrieve
    # efficiency, but that cache goes stale the moment this request writes
    # new related rows (a new StatusHistory entry, replaced items) — clear
    # it so the response reflects what was just written.
    if getattr(application, "_prefetched_objects_cache", None):
        application._prefetched_objects_cache = {}


class ApplicationViewSet(ModelViewSet):
    """Applicant self-service only — an applicant sees and manages exactly
    their own applications. The registry view over all applications is a
    separate viewset, not a role branch here.
    """

    permission_classes = [IsAuthenticated, IsApplicant]
    search_fields = ["application_number"]
    filterset_fields = ["status", "payment_status", "delivery_method"]
    ordering = ["-created_at"]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return Application.objects.filter(applicant=self.request.user).prefetch_related("items", "status_history")

    def get_serializer_class(self):
        if self.action == "list":
            return ApplicationListSerializer
        if self.action in ("create", "update", "partial_update"):
            return ApplicationWriteSerializer
        return ApplicationDetailSerializer

    def get_object(self):
        obj = super().get_object()
        if self.action in ("update", "partial_update") and obj.status != ApplicationStatus.DRAFT:
            raise PermissionDenied("Only draft applications can be edited.")
        return obj

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        application = serializer.save()
        return Response(ApplicationDetailSerializer(application).data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        application = serializer.save()
        _drop_stale_prefetch_cache(application)
        return Response(ApplicationDetailSerializer(application).data)

    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        """Free-application path only (total_amount == 0). Priced
        applications are never submitted through this action — "Pay and
        Submit" initializes a payment instead, and submission happens
        automatically once that payment succeeds (see
        apps.payments.views._apply_paystack_result), so a submitted
        application is always already paid or free by construction.
        """
        application = self.get_object()
        if application.status != ApplicationStatus.DRAFT:
            raise PermissionDenied("Only draft applications can be submitted.")
        if not application.items.exists():
            raise PermissionDenied("An application must include at least one document before it can be submitted.")
        ensure_documents_still_offered(application)
        if application.total_amount > 0:
            raise PermissionDenied("This application requires payment. Use Pay and Submit.")

        application.record_status_change(to_status=ApplicationStatus.SUBMITTED, changed_by=request.user)
        application.submitted_at = timezone.now()
        application.save(update_fields=["status", "submitted_at"])
        notify_new_submission(application)
        _drop_stale_prefetch_cache(application)
        return Response(ApplicationDetailSerializer(application).data)

    def destroy(self, request, *args, **kwargs):
        """Cancelling an application deletes it outright — there's no
        CANCELLED status. Once registry has started reviewing it
        (under_review and beyond) it's no longer self-service, and a
        SUBMITTED application that's already been paid for needs the
        registry office to unwind it rather than silently vanishing.
        """
        application = self.get_object()
        if application.status not in APPLICANT_DELETABLE_STATUSES:
            raise PermissionDenied("This application can no longer be deleted. It’s already being processed.")
        if application.status == ApplicationStatus.SUBMITTED and application.payment_status == PaymentStatus.PAID:
            raise PermissionDenied(
                "This application has already been paid for. Contact the registry office to cancel it."
            )
        application.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class RegistryApplicationViewSet(ReadOnlyModelViewSet):
    """Review of every application for registry officers. Read-only over the
    application itself — the only write path is the `status` action, which
    keeps status transitions funneled through record_status_change() rather
    than allowing a free-form PATCH that could silently skip the audit trail.
    Drafts are excluded — they aren't submitted, so they're not registry's
    business yet.
    """

    queryset = Application.objects.all()
    permission_classes = [IsAuthenticated, IsRegistryOfficer]
    search_fields = ["application_number", "applicant__email", "applicant__first_name", "applicant__last_name"]
    filterset_class = RegistryApplicationFilter
    ordering = ["-created_at"]

    def get_queryset(self):
        qs = super().get_queryset().exclude(status=ApplicationStatus.DRAFT)
        return qs.select_related("applicant", "applicant__applicant_profile").prefetch_related(
            "items", "status_history"
        )

    def get_serializer_class(self):
        if self.action == "list":
            return RegistryApplicationListSerializer
        return RegistryApplicationDetailSerializer

    @action(detail=True, methods=["post"], url_path="status")
    def update_status(self, request, pk=None):
        application = self.get_object()
        serializer = RegistryStatusUpdateSerializer(data=request.data, context={"application": application})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        _apply_status_transition(application, changed_by=request.user, **data)
        _drop_stale_prefetch_cache(application)
        return Response(RegistryApplicationDetailSerializer(application).data)

    @action(detail=False, methods=["post"], url_path="bulk-status")
    def bulk_update_status(self, request):
        serializer = BulkStatusUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        applications = {str(app.id): app for app in self.get_queryset().filter(id__in=data["ids"])}

        updated = []
        failed = []
        for raw_id in data["ids"]:
            app_id = str(raw_id)
            application = applications.get(app_id)
            if application is None:
                failed.append({"id": app_id, "error": "Not found."})
                continue
            try:
                validate_status_transition(application, data["status"])
            except serializers.ValidationError as exc:
                failed.append({"id": app_id, "error": exc.detail[0] if isinstance(exc.detail, list) else str(exc.detail)})
                continue

            _apply_status_transition(
                application, changed_by=request.user, status=data["status"], remarks=data.get("remarks", "")
            )
            updated.append(app_id)

        return Response({"updated": updated, "failed": failed})

    @action(detail=False, methods=["get"], url_path="export")
    def export(self, request):
        """Exports the current filtered/searched view (same query params as
        `list`), or an explicit `ids` subset when the officer has selected
        specific rows — never re-paginated, since an export should contain
        everything that matched, not just the visible page.
        """
        ids_param = request.query_params.get("ids")
        if ids_param:
            ids = [v for v in ids_param.split(",") if v]
            queryset = self.get_queryset().filter(id__in=ids)
        else:
            queryset = self.filter_queryset(self.get_queryset())

        # Deliberately not named "format" — that's a reserved DRF query
        # param used for content-negotiation and collides with the router's
        # format-suffix pattern, which turns ?format=csv into a 404 instead
        # of reaching this view at all.
        file_type = request.query_params.get("file_type", "csv").lower()
        if file_type == "xlsx":
            return export_applications_xlsx(queryset)
        if file_type == "csv":
            return export_applications_csv(queryset)
        return Response({"detail": "file_type must be 'csv' or 'xlsx'."}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=False, methods=["get"], url_path="reports/summary")
    def reports_summary(self, request):
        """Same filters as `list` (status, payment_status, delivery_method,
        submitted_after/before, search) — a report is just an aggregation
        over whatever the officer has filtered down to.
        """
        queryset = self.filter_queryset(self.get_queryset())
        return Response(_report_for(queryset, request.query_params))

    @action(detail=False, methods=["get"], url_path="reports/export")
    def reports_export(self, request):
        queryset = self.filter_queryset(self.get_queryset())
        report = _report_for(queryset, request.query_params)

        file_type = request.query_params.get("file_type", "csv").lower()
        if file_type == "xlsx":
            return export_summary_xlsx(report)
        if file_type == "csv":
            return export_summary_csv(report)
        return Response({"detail": "file_type must be 'csv' or 'xlsx'."}, status=status.HTTP_400_BAD_REQUEST)
