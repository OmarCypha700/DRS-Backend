import csv
from decimal import Decimal

from django.db.models import Count, F, Sum
from django.http import HttpResponse
from openpyxl import Workbook

from .constants import ApplicationStatus, DeliveryMethod, PaymentStatus
from .models import ApplicationItem


def build_summary_report(queryset):
    """Aggregates a (already filtered) Application queryset into the shape
    both the on-screen report and its export render from — one source of
    truth for what "the report" means.
    """
    # The caller's queryset carries an incoming .order_by() (DRF's
    # OrderingFilter, e.g. "-created_at") — left in place, that ordering
    # field gets pulled into the GROUP BY of every .values().annotate()
    # below, splintering each group down to one row per timestamp instead
    # of one row per status/payment_status/delivery_method. Ordering is
    # meaningless for a count-per-group aggregation, so drop it up front.
    queryset = queryset.order_by()

    total_applications = queryset.count()
    total_revenue = (
        queryset.filter(payment_status=PaymentStatus.PAID).aggregate(total=Sum("total_amount"))["total"]
        or Decimal("0.00")
    )
    pending_revenue = (
        queryset.filter(payment_status=PaymentStatus.PENDING).aggregate(total=Sum("total_amount"))["total"]
        or Decimal("0.00")
    )

    status_counts = dict(queryset.values_list("status").annotate(count=Count("id")))
    status_breakdown = [
        {"status": value, "label": label, "count": status_counts.get(value, 0)}
        for value, label in ApplicationStatus.choices
        if value != ApplicationStatus.DRAFT
    ]

    payment_rows = {
        row["payment_status"]: row
        for row in queryset.values("payment_status").annotate(count=Count("id"), amount=Sum("total_amount"))
    }
    payment_status_breakdown = [
        {
            "payment_status": value,
            "label": label,
            "count": payment_rows.get(value, {}).get("count", 0),
            "amount": payment_rows.get(value, {}).get("amount") or Decimal("0.00"),
        }
        for value, label in PaymentStatus.choices
    ]

    delivery_counts = dict(queryset.values_list("delivery_method").annotate(count=Count("id")))
    delivery_method_breakdown = [
        {"delivery_method": value, "label": label, "count": delivery_counts.get(value, 0)}
        for value, label in DeliveryMethod.choices
    ]

    document_rows = (
        ApplicationItem.objects.filter(application__in=queryset)
        .values("document_type__name")
        .annotate(count=Sum("quantity"), revenue=Sum(F("price") * F("quantity")))
        .order_by("-revenue")
    )
    document_type_breakdown = [
        {"document_type": row["document_type__name"], "count": row["count"], "revenue": row["revenue"] or Decimal("0.00")}
        for row in document_rows
    ]

    return {
        "total_applications": total_applications,
        "total_revenue": total_revenue,
        "pending_revenue": pending_revenue,
        "status_breakdown": status_breakdown,
        "payment_status_breakdown": payment_status_breakdown,
        "delivery_method_breakdown": delivery_method_breakdown,
        "document_type_breakdown": document_type_breakdown,
    }


def export_summary_csv(report):
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="report_summary.csv"'
    writer = csv.writer(response)

    writer.writerow(["Summary"])
    writer.writerow(["Total Applications", report["total_applications"]])
    writer.writerow(["Total Revenue", report["total_revenue"]])
    writer.writerow(["Pending Revenue", report["pending_revenue"]])

    writer.writerow([])
    writer.writerow(["By Status"])
    writer.writerow(["Status", "Count"])
    for row in report["status_breakdown"]:
        writer.writerow([row["label"], row["count"]])

    writer.writerow([])
    writer.writerow(["By Payment Status"])
    writer.writerow(["Payment Status", "Count", "Amount"])
    for row in report["payment_status_breakdown"]:
        writer.writerow([row["label"], row["count"], row["amount"]])

    writer.writerow([])
    writer.writerow(["By Delivery Method"])
    writer.writerow(["Delivery Method", "Count"])
    for row in report["delivery_method_breakdown"]:
        writer.writerow([row["label"], row["count"]])

    writer.writerow([])
    writer.writerow(["By Document Type"])
    writer.writerow(["Document Type", "Count", "Revenue"])
    for row in report["document_type_breakdown"]:
        writer.writerow([row["document_type"], row["count"], row["revenue"]])

    return response


def export_summary_xlsx(report):
    workbook = Workbook()

    summary_sheet = workbook.active
    summary_sheet.title = "Summary"
    summary_sheet.append(["Metric", "Value"])
    summary_sheet.append(["Total Applications", report["total_applications"]])
    summary_sheet.append(["Total Revenue", str(report["total_revenue"])])
    summary_sheet.append(["Pending Revenue", str(report["pending_revenue"])])

    status_sheet = workbook.create_sheet("By Status")
    status_sheet.append(["Status", "Count"])
    for row in report["status_breakdown"]:
        status_sheet.append([row["label"], row["count"]])

    payment_sheet = workbook.create_sheet("By Payment Status")
    payment_sheet.append(["Payment Status", "Count", "Amount"])
    for row in report["payment_status_breakdown"]:
        payment_sheet.append([row["label"], row["count"], str(row["amount"])])

    delivery_sheet = workbook.create_sheet("By Delivery Method")
    delivery_sheet.append(["Delivery Method", "Count"])
    for row in report["delivery_method_breakdown"]:
        delivery_sheet.append([row["label"], row["count"]])

    doc_sheet = workbook.create_sheet("By Document Type")
    doc_sheet.append(["Document Type", "Count", "Revenue"])
    for row in report["document_type_breakdown"]:
        doc_sheet.append([row["document_type"], row["count"], str(row["revenue"])])

    for sheet in workbook.worksheets:
        for column_cells in sheet.columns:
            max_length = max(len(str(cell.value)) for cell in column_cells if cell.value is not None)
            sheet.column_dimensions[column_cells[0].column_letter].width = min(max_length + 2, 40)

    response = HttpResponse(content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"] = 'attachment; filename="report_summary.xlsx"'
    workbook.save(response)
    return response
