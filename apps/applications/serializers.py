from django.db import IntegrityError, transaction
from rest_framework import serializers

from apps.accounts.models import User
from apps.documents.models import DocumentType

from .constants import ApplicationStatus
from .models import Application, ApplicationItem, StatusHistory


class ApplicationItemReadSerializer(serializers.ModelSerializer):
    document_type_name = serializers.CharField(source="document_type.name", read_only=True)
    subtotal = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)

    class Meta:
        model = ApplicationItem
        fields = ("id", "document_type", "document_type_name", "price", "quantity", "subtotal")
        read_only_fields = fields


class ApplicationItemInputSerializer(serializers.Serializer):
    document_type = serializers.PrimaryKeyRelatedField(queryset=DocumentType.objects.filter(is_active=True))
    quantity = serializers.IntegerField(min_value=1, default=1)


class StatusHistorySerializer(serializers.ModelSerializer):
    changed_by = serializers.CharField(source="changed_by.full_name", read_only=True, default=None)

    class Meta:
        model = StatusHistory
        fields = ("id", "from_status", "to_status", "changed_by", "remarks", "created_at")


class ApplicationListSerializer(serializers.ModelSerializer):
    item_count = serializers.IntegerField(source="items.count", read_only=True)

    class Meta:
        model = Application
        fields = (
            "id",
            "application_number",
            "status",
            "payment_status",
            "delivery_method",
            "total_amount",
            "item_count",
            "is_self_request",
            "subject_full_name",
            "submitted_at",
            "created_at",
        )
        read_only_fields = fields


class ApplicationDetailSerializer(serializers.ModelSerializer):
    items = ApplicationItemReadSerializer(many=True, read_only=True)
    status_history = StatusHistorySerializer(many=True, read_only=True)
    payment = serializers.SerializerMethodField()

    class Meta:
        model = Application
        fields = (
            "id",
            "application_number",
            "status",
            "payment_status",
            "delivery_method",
            "total_amount",
            "remarks",
            "is_self_request",
            "subject_full_name",
            "subject_index_number",
            "subject_program",
            "subject_year_started",
            "subject_year_completed",
            "subject_phone",
            "subject_address",
            "estimated_completion_date",
            "submitted_at",
            "completed_at",
            "created_at",
            "items",
            "status_history",
            "payment",
        )
        read_only_fields = fields

    def get_payment(self, obj):
        payment = getattr(obj, "payment", None)
        if payment is None:
            return None
        from apps.payments.serializers import PaymentSerializer

        return PaymentSerializer(payment).data


class ApplicationWriteSerializer(serializers.ModelSerializer):
    """Create or update a DRAFT application. Items are replaced wholesale on
    each write — simpler and safer than diffing, and drafts are edited as a
    whole in the UI rather than item-by-item.
    """

    items = ApplicationItemInputSerializer(many=True, write_only=True)

    class Meta:
        model = Application
        fields = (
            "delivery_method",
            "items",
            "is_self_request",
            "subject_full_name",
            "subject_index_number",
            "subject_program",
            "subject_year_started",
            "subject_year_completed",
            "subject_phone",
            "subject_address",
        )
        extra_kwargs = {
            "subject_full_name": {"required": False, "allow_blank": True},
            "subject_index_number": {"required": False, "allow_blank": True},
            "subject_program": {"required": False, "allow_blank": True},
            "subject_phone": {"required": False, "allow_blank": True},
            "subject_address": {"required": False, "allow_blank": True},
        }

    # These are the details needed to actually retrieve the document —
    # required for every application, self or third-party, since a
    # self-request still needs its own record of who/where to deliver to.
    REQUIRED_SUBJECT_FIELDS = {
        "subject_full_name": "Full name",
        "subject_index_number": "Index number",
        "subject_program": "Program",
        "subject_year_started": "Year started",
        "subject_year_completed": "Year completed",
        "subject_phone": "Phone number",
        "subject_address": "Address",
    }

    def validate_items(self, value):
        if not value:
            raise serializers.ValidationError("An application must include at least one document.")
        return value

    def validate(self, attrs):
        request = self.context["request"]
        is_self_request = attrs.get("is_self_request", getattr(self.instance, "is_self_request", True))
        # Defaults are only seeded at creation time — on update, an
        # already-set field is left alone so a per-application override
        # isn't silently clobbered back to the profile's value.
        if is_self_request and self.instance is None:
            self._default_self_subject_fields(request.user, attrs)

        errors = {}
        for field, label in self.REQUIRED_SUBJECT_FIELDS.items():
            value = attrs.get(field)
            if not value and self.instance is not None:
                value = getattr(self.instance, field, None)
            if not value:
                errors[field] = f"{label} is required."
        if errors:
            raise serializers.ValidationError(errors)
        return attrs

    @staticmethod
    def _default_self_subject_fields(user, validated_data):
        """Self-requests default subject_* fields from the applicant's own
        account/profile when not explicitly provided. The frontend always
        pre-fills these from the profile already; this is a server-side
        fallback for API robustness."""
        if not validated_data.get("subject_full_name"):
            validated_data["subject_full_name"] = user.full_name
        if not validated_data.get("subject_phone"):
            validated_data["subject_phone"] = user.phone
        profile = getattr(user, "applicant_profile", None)
        if profile is not None:
            if not validated_data.get("subject_index_number"):
                validated_data["subject_index_number"] = profile.index_number
            if not validated_data.get("subject_program"):
                validated_data["subject_program"] = profile.program
            if not validated_data.get("subject_year_started"):
                validated_data["subject_year_started"] = profile.year_started
            if not validated_data.get("subject_year_completed"):
                validated_data["subject_year_completed"] = profile.year_completed
            if not validated_data.get("subject_address"):
                validated_data["subject_address"] = profile.address

    def create(self, validated_data):
        items_data = validated_data.pop("items")
        request = self.context["request"]
        user = request.user

        for attempt in range(5):
            try:
                with transaction.atomic():
                    application = Application.objects.create(
                        applicant=user,
                        application_number=Application.generate_application_number(),
                        status=ApplicationStatus.DRAFT,
                        **validated_data,
                    )
                    self._set_items(application, items_data)
                    application.recalculate_total()
                return application
            except IntegrityError:
                if attempt == 4:
                    raise
                continue

    def update(self, instance, validated_data):
        items_data = validated_data.pop("items", None)

        with transaction.atomic():
            instance = super().update(instance, validated_data)
            if items_data is not None:
                instance.items.all().delete()
                self._set_items(instance, items_data)
                instance.recalculate_total()
        return instance

    @staticmethod
    def _set_items(application, items_data):
        ApplicationItem.objects.bulk_create(
            ApplicationItem(
                application=application,
                document_type=item["document_type"],
                price=item["document_type"].price,
                quantity=item["quantity"],
            )
            for item in items_data
        )


# ---------------------------------------------------------------------------
# Registry officer — review of all applications. Read-only over Application;
# the only write path is the dedicated status-update action below.
# ---------------------------------------------------------------------------
class ApplicantSummarySerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(read_only=True)
    index_number = serializers.CharField(source="applicant_profile.index_number", read_only=True)
    program = serializers.CharField(source="applicant_profile.program", read_only=True)

    class Meta:
        model = User
        fields = ("id", "email", "full_name", "phone", "index_number", "program")
        read_only_fields = fields


class RegistryApplicationListSerializer(ApplicationListSerializer):
    applicant = ApplicantSummarySerializer(read_only=True)

    class Meta(ApplicationListSerializer.Meta):
        fields = ApplicationListSerializer.Meta.fields + ("applicant",)
        read_only_fields = fields


class RegistryApplicationDetailSerializer(ApplicationDetailSerializer):
    applicant = ApplicantSummarySerializer(read_only=True)

    class Meta(ApplicationDetailSerializer.Meta):
        fields = ApplicationDetailSerializer.Meta.fields + ("applicant",)
        read_only_fields = fields


NON_SETTABLE_STATUSES = {ApplicationStatus.DRAFT}
# READY is now the terminal successful stage (documents ready for delivery
# / collection, nothing after) — there's no PAYMENT_REQUIRED_STATUSES check
# anymore because SUBMITTED itself is now unreachable while unpaid (payment
# success is what transitions DRAFT -> SUBMITTED, see payments/views.py).
TERMINAL_STATUSES = {ApplicationStatus.READY, ApplicationStatus.REJECTED}


def ensure_documents_still_offered(application):
    """A draft can outlive a document type the registry has since hidden. It
    must not be paid for or submitted until the applicant takes that out.
    """
    withdrawn = application.items.filter(document_type__is_active=False).order_by("document_type__name")
    names = list(withdrawn.values_list("document_type__name", flat=True).distinct())
    if names:
        raise serializers.ValidationError(
            f"No longer offered: {', '.join(names)}. Save your application again to drop what is unavailable, then try again."
        )


def validate_status_transition(application, new_status):
    """Shared by the single and bulk registry status-update paths so they
    can't drift apart. Raises serializers.ValidationError; returns nothing.
    """
    if new_status in NON_SETTABLE_STATUSES:
        raise serializers.ValidationError("Applications can't be moved back to draft.")

    if application.status in TERMINAL_STATUSES:
        raise serializers.ValidationError(
            f"This application is already {application.get_status_display().lower()} and can't be changed further."
        )


class RegistryStatusUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=ApplicationStatus.choices)
    remarks = serializers.CharField(required=False, allow_blank=True, default="")
    estimated_completion_date = serializers.DateField(required=False, allow_null=True)

    def validate_status(self, value):
        validate_status_transition(self.context["application"], value)
        return value


class BulkStatusUpdateSerializer(serializers.Serializer):
    ids = serializers.ListField(child=serializers.UUIDField(), min_length=1, max_length=200)
    status = serializers.ChoiceField(choices=ApplicationStatus.choices)
    remarks = serializers.CharField(required=False, allow_blank=True, default="")
