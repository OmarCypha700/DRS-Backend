from django.db import models

from apps.core.models import BaseModel


class DocumentType(BaseModel):
    """What applicants can request, and its price. Managed by chosen registry
    officers in the web app, or in Django admin.
    """

    name = models.CharField(max_length=255)
    code = models.SlugField(max_length=32, unique=True)
    description = models.TextField(blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    is_active = models.BooleanField(default=True)

    class Meta(BaseModel.Meta):
        verbose_name = "Document Type"
        verbose_name_plural = "Document Types"

    def __str__(self):
        return self.name


class Program(BaseModel):
    """Powers the program dropdown on the applicant profile and application
    forms. Managed by chosen registry officers in the web app, or in Django
    admin. Profiles and applications store the name, not a link to this row.
    """

    name = models.CharField(max_length=255, unique=True)
    is_active = models.BooleanField(default=True)

    class Meta(BaseModel.Meta):
        verbose_name = "Program"
        verbose_name_plural = "Programs"
        ordering = ["name"]

    def __str__(self):
        return self.name
