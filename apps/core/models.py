import uuid

from django.core.validators import RegexValidator
from django.db import models


class BaseModel(models.Model):
    """Abstract base for every domain model: UUID pk + audit timestamps."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True
        ordering = ["-created_at"]


DEFAULT_BRAND_COLOR = "#0f6b3c"

validate_hex_color = RegexValidator(r"^#[0-9a-fA-F]{6}\Z", "Enter a colour as # followed by six hex digits.")


class Branding(models.Model):
    """How this deployment presents itself. One row only.

    Names, motto and logo are edited in the Django admin; the colour is edited
    by registry officers in the web app. Nothing here is secret: all of it is
    served to anonymous visitors.
    """

    SINGLETON_ID = 1

    id = models.PositiveSmallIntegerField(primary_key=True, default=SINGLETON_ID, editable=False)
    system_name = models.CharField(max_length=60, default="Document Request System")
    short_name = models.CharField(
        max_length=12, default="DRS", help_text="Shown in the top bar and under the installed app's icon."
    )
    institution_name = models.CharField(max_length=160, blank=True)
    motto = models.CharField(max_length=160, blank=True)
    logo = models.ImageField(upload_to="branding/", blank=True, help_text="PNG, JPEG or WebP, up to 2 MB.")
    brand_color = models.CharField(max_length=7, default=DEFAULT_BRAND_COLOR, validators=[validate_hex_color])
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Branding"
        verbose_name_plural = "Branding"
        constraints = [models.CheckConstraint(condition=models.Q(id=1), name="branding_single_row")]

    def __str__(self):
        return self.system_name

    def save(self, *args, **kwargs):
        self.brand_color = self.brand_color.lower()
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        """The saved row, or an unsaved one holding the defaults."""
        return cls.objects.filter(pk=cls.SINGLETON_ID).first() or cls()
