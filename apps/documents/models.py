from django.db import models

from apps.core.models import InstitutionOwnedModel


class DocumentType(InstitutionOwnedModel):
    """Managed by the Super Administrator via Django Admin only — applicants
    and registry officers only ever read this list.
    """

    name = models.CharField(max_length=255)
    code = models.SlugField(max_length=32)
    description = models.TextField(blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    is_active = models.BooleanField(default=True)

    class Meta(InstitutionOwnedModel.Meta):
        verbose_name = "Document Type"
        verbose_name_plural = "Document Types"
        constraints = [
            models.UniqueConstraint(fields=["institution", "code"], name="unique_document_type_code_per_institution")
        ]

    def __str__(self):
        return f"{self.name} ({self.institution.name})"


class Program(InstitutionOwnedModel):
    """Managed by the Super Administrator via Django Admin only — powers the
    program dropdown on the applicant profile and application forms.
    """

    name = models.CharField(max_length=255)
    is_active = models.BooleanField(default=True)

    class Meta(InstitutionOwnedModel.Meta):
        verbose_name = "Program"
        verbose_name_plural = "Programs"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["institution", "name"], name="unique_program_name_per_institution")
        ]

    def __str__(self):
        return f"{self.name} ({self.institution.name})"
