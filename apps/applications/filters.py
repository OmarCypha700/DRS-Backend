import django_filters

from .models import Application


class RegistryApplicationFilter(django_filters.FilterSet):
    submitted_after = django_filters.DateFilter(field_name="submitted_at", lookup_expr="date__gte")
    submitted_before = django_filters.DateFilter(field_name="submitted_at", lookup_expr="date__lte")

    class Meta:
        model = Application
        fields = ["status", "payment_status", "delivery_method", "submitted_after", "submitted_before"]
