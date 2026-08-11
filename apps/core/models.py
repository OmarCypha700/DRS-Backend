import uuid

from django.db import models


class BaseModel(models.Model):
    """Abstract base for every domain model: UUID pk + audit timestamps."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True
        ordering = ["-created_at"]


class InstitutionOwnedModel(BaseModel):
    """Abstract base for every model scoped to a single institution (multi-tenancy boundary)."""

    institution = models.ForeignKey(
        "institutions.Institution",
        on_delete=models.PROTECT,
        related_name="%(class)ss",
    )

    class Meta(BaseModel.Meta):
        abstract = True
