from datetime import datetime, timedelta
from decimal import Decimal

from django.utils import timezone

from apps.applications.constants import ApplicationStatus, PaymentStatus
from apps.applications.models import Application
from apps.applications.reports import build_summary_report
from apps.core.factories import ApplicationFactory


def submitted(when, *, amount="50.00", paid=True):
    return ApplicationFactory(
        status=ApplicationStatus.SUBMITTED,
        submitted_at=timezone.make_aware(when) if timezone.is_naive(when) else when,
        total_amount=Decimal(amount),
        payment_status=PaymentStatus.PAID if paid else PaymentStatus.PENDING,
    )


def test_quiet_days_appear_as_zero_up_to_the_filter_end(db):
    submitted(datetime(2026, 3, 2, 10))
    submitted(datetime(2026, 3, 2, 16), paid=False)
    submitted(datetime(2026, 3, 4, 9), amount="20.00")

    trend = build_summary_report(
        Application.objects.all(), start=datetime(2026, 3, 1).date(), end=datetime(2026, 3, 5).date()
    )["trend"]

    assert trend["interval"] == "day"
    assert [(p["period"], p["count"], p["revenue"]) for p in trend["points"]] == [
        ("2026-03-01", 0, Decimal("0.00")),
        ("2026-03-02", 2, Decimal("50.00")),
        ("2026-03-03", 0, Decimal("0.00")),
        ("2026-03-04", 1, Decimal("20.00")),
        ("2026-03-05", 0, Decimal("0.00")),
    ]


def test_longer_ranges_group_by_week_then_month(db):
    now = timezone.now()
    submitted(now - timedelta(days=90))
    assert build_summary_report(Application.objects.all())["trend"]["interval"] == "week"

    submitted(now - timedelta(days=400))
    trend = build_summary_report(Application.objects.all())["trend"]
    assert trend["interval"] == "month"
    assert sum(point["count"] for point in trend["points"]) == 2


def test_no_requests_gives_an_empty_series(db):
    assert build_summary_report(Application.objects.none())["trend"] == {"interval": "day", "points": []}


def test_the_summary_endpoint_and_export_include_the_trend(client_for, officer):
    submitted(datetime(2026, 3, 2, 10))
    client = client_for(officer)
    params = {"submitted_after": "2026-03-01", "submitted_before": "2026-03-03"}

    summary = client.get("/api/v1/registry/applications/reports/summary/", params)
    export = client.get("/api/v1/registry/applications/reports/export/", {**params, "file_type": "csv"})

    assert [p["period"] for p in summary.json()["trend"]["points"]] == ["2026-03-01", "2026-03-02", "2026-03-03"]
    assert "Over Time" in export.content.decode()
    assert "2026-03-02,1,50" in export.content.decode()
