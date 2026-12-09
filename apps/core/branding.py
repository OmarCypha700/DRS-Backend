"""Branding helpers shared by the admin and the emails."""

from io import BytesIO

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image

from .models import Branding

MAX_LOGO_BYTES = 2 * 1024 * 1024
MAX_LOGO_PIXELS = 4096 * 4096
LOGO_SIZE = (512, 512)
# Raster formats only: an SVG can carry script, and it would run on the origin
# that holds the admin session cookie.
LOGO_FORMATS = ["PNG", "JPEG", "WEBP"]


def clean_logo_upload(upload):
    """Validate an uploaded logo and return it re-encoded as a PNG, which drops
    metadata and anything appended to the original file.
    """
    if upload.size > MAX_LOGO_BYTES:
        raise ValidationError("The logo must be 2 MB or smaller.")
    try:
        upload.seek(0)
        with Image.open(upload, formats=LOGO_FORMATS) as image:
            if image.width * image.height > MAX_LOGO_PIXELS:
                raise ValidationError("The logo's dimensions are too large.")
            image = image.convert("RGBA")
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
        raise ValidationError("Upload a PNG, JPEG or WebP image.") from exc
    image.thumbnail(LOGO_SIZE)
    output = BytesIO()
    image.save(output, format="PNG")
    return ContentFile(output.getvalue(), name="logo.png")


def admin_site_title(request):
    return f"{Branding.load().short_name} Admin"


def admin_site_header(request):
    return Branding.load().system_name
