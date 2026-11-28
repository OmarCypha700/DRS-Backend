import csv

from django.http import HttpResponse
from openpyxl import Workbook

HEADERS = [
    "Application #",
    "Status",
    "Payment Status",
    "Requested For",
    "Index Number",
    "Program",
    "Self Request",
    "Applicant Name",
    "Applicant Email",
    "Documents",
    "Delivery Method",
    "Total Amount",
    "Submitted At",
    "Estimated Completion",
]


# Characters that Excel/Sheets/LibreOffice treat as "this cell is a
# formula" when they lead a cell's content. Several of these fields
# (applicant name, subject name/index/program) are free text set by the
# applicant, so they must never reach a spreadsheet unescaped — otherwise a
# payload like `=HYPERLINK("http://evil","x")` runs in the registry
# officer's spreadsheet the moment they open the export.
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _escape_formula(value):
    if isinstance(value, str) and value.startswith(_FORMULA_PREFIXES):
        return "'" + value
    return value


def _rows(queryset):
    for application in queryset.select_related("applicant").prefetch_related("items__document_type"):
        documents = "; ".join(f"{item.document_type.name} x{item.quantity}" for item in application.items.all())
        yield [
            _escape_formula(value)
            for value in [
                application.application_number,
                application.get_status_display(),
                application.get_payment_status_display(),
                application.subject_full_name,
                application.subject_index_number,
                application.subject_program,
                "Yes" if application.is_self_request else "No",
                application.applicant.full_name,
                application.applicant.email,
                documents,
                application.get_delivery_method_display(),
                str(application.total_amount),
                application.submitted_at.strftime("%Y-%m-%d %H:%M") if application.submitted_at else "",
                application.estimated_completion_date.strftime("%Y-%m-%d")
                if application.estimated_completion_date
                else "",
            ]
        ]


def export_applications_csv(queryset):
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="applications.csv"'
    writer = csv.writer(response)
    writer.writerow(HEADERS)
    writer.writerows(_rows(queryset))
    return response


def export_applications_xlsx(queryset):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Applications"
    sheet.append(HEADERS)
    for row in _rows(queryset):
        sheet.append(row)

    for column_cells in sheet.columns:
        max_length = max(len(str(cell.value)) for cell in column_cells if cell.value is not None)
        sheet.column_dimensions[column_cells[0].column_letter].width = min(max_length + 2, 40)

    response = HttpResponse(content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"] = 'attachment; filename="applications.xlsx"'
    workbook.save(response)
    return response
