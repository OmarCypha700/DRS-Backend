from io import BytesIO

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from PIL import Image

from apps.audit.models import AuditLog
from apps.core.branding import MAX_LOGO_BYTES, clean_logo_upload
from apps.core.models import DEFAULT_BRAND_COLOR, Branding

URL = "/api/v1/branding/"
COLOR_URL = "/api/v1/branding/color/"


def upload(image_format, size=(40, 20), name="logo"):
    buffer = BytesIO()
    Image.new("RGB", size, "red").save(buffer, format=image_format)
    return SimpleUploadedFile(f"{name}.{image_format.lower()}", buffer.getvalue())


@pytest.mark.django_db
def test_anyone_can_read_the_branding_before_it_is_ever_saved(api_client):
    response = api_client.get(URL)

    assert response.status_code == 200
    assert response.data["system_name"] == "Document Request System"
    assert response.data["brand_color"] == DEFAULT_BRAND_COLOR
    assert response.data["logo_url"] is None
    assert not Branding.objects.exists()


def test_a_saved_logo_is_given_as_an_absolute_url(api_client, db, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    Branding.objects.create(logo=clean_logo_upload(upload("PNG")))

    assert api_client.get(URL).data["logo_url"].startswith("http://testserver/media/branding/")


def test_an_officer_changes_the_colour_and_it_is_audited(client_for, officer):
    response = client_for(officer).patch(COLOR_URL, {"brand_color": "#1D4E89"}, format="json")

    assert response.status_code == 200
    assert response.data["brand_color"] == "#1d4e89"
    assert Branding.load().brand_color == "#1d4e89"
    entry = AuditLog.objects.get(action="branding_color_changed")
    assert entry.user == officer
    assert entry.changes == {"brand_color": [DEFAULT_BRAND_COLOR, "#1d4e89"]}


def test_an_applicant_cannot_change_the_colour(client_for, applicant):
    response = client_for(applicant).patch(COLOR_URL, {"brand_color": "#1d4e89"}, format="json")

    assert response.status_code == 403
    assert not Branding.objects.exists()


@pytest.mark.django_db
def test_an_anonymous_visitor_cannot_change_the_colour(api_client):
    assert api_client.patch(COLOR_URL, {"brand_color": "#1d4e89"}, format="json").status_code == 401
    assert not Branding.objects.exists()


@pytest.mark.parametrize(
    "value",
    ["red", "#fff", "#12345g", "#123456;} body{display:none", "#123456\n}", ""],
)
def test_only_a_six_digit_hex_colour_is_accepted(client_for, officer, value):
    response = client_for(officer).patch(COLOR_URL, {"brand_color": value}, format="json")

    # A trailing newline is trimmed by the field before validation.
    assert response.status_code == 400 or value.strip() == "#123456"
    assert not Branding.objects.exists()


def test_the_colour_endpoint_cannot_change_names(client_for, officer):
    client_for(officer).patch(COLOR_URL, {"brand_color": "#1d4e89", "system_name": "Hijacked"}, format="json")

    assert Branding.load().system_name == "Document Request System"


@pytest.mark.django_db
def test_there_is_only_ever_one_row():
    Branding.objects.create()

    with pytest.raises(IntegrityError):
        Branding.objects.create(id=2)


@pytest.mark.parametrize("image_format", ["PNG", "JPEG", "WEBP"])
def test_a_logo_is_re_encoded_as_a_small_png(image_format):
    cleaned = clean_logo_upload(upload(image_format, size=(2000, 1000)))

    with Image.open(cleaned) as image:
        assert image.format == "PNG"
        assert image.size == (512, 256)


@pytest.mark.parametrize(
    "bad",
    [
        SimpleUploadedFile("logo.svg", b"<svg xmlns='http://www.w3.org/2000/svg'><script/></svg>"),
        SimpleUploadedFile("logo.png", b"not an image"),
        upload("GIF"),
        SimpleUploadedFile("logo.png", b"x" * (MAX_LOGO_BYTES + 1)),
    ],
    ids=["svg", "junk", "gif", "too-big"],
)
def test_an_unsafe_logo_is_rejected(bad):
    with pytest.raises(ValidationError):
        clean_logo_upload(bad)


def test_the_admin_header_follows_the_branding(admin_client):
    Branding.objects.create(system_name="Transcript Desk", short_name="TD")

    page = admin_client.get("/admin/").content.decode()

    assert "Transcript Desk" in page
    assert "TD Admin" in page


def test_the_admin_saves_names_and_a_logo(admin_client, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path

    response = admin_client.post(
        "/admin/core/branding/add/",
        {
            "system_name": "Transcript Desk",
            "short_name": "TD",
            "institution_name": "Example College",
            "motto": "",
            "logo": upload("JPEG"),
        },
    )

    assert response.status_code == 302
    branding = Branding.load()
    assert branding.institution_name == "Example College"
    assert branding.logo.name.endswith(".png")
    assert branding.brand_color == DEFAULT_BRAND_COLOR
