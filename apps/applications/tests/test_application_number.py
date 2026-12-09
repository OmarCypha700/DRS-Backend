import pytest
from django.urls import reverse
from django.utils import timezone

from apps.applications.models import Application
from apps.core.factories import ApplicationFactory

pytestmark = pytest.mark.django_db

YEAR = timezone.now().year


def test_first_number_uses_the_configured_prefix(settings):
    settings.APPLICATION_NUMBER_PREFIX = "TANOSO"

    assert Application.generate_application_number() == f"TANOSO-{YEAR}-000001"


def test_numbering_continues_from_an_existing_prefix_with_hyphens(settings):
    """A deployment can keep its pre-existing slug-derived prefix (e.g. DEMO-UNI)
    and numbering continues where it left off."""
    settings.APPLICATION_NUMBER_PREFIX = "DEMO-UNI"
    ApplicationFactory(application_number=f"DEMO-UNI-{YEAR}-000016")

    assert Application.generate_application_number() == f"DEMO-UNI-{YEAR}-000017"


def test_numbers_under_a_different_prefix_are_ignored(settings):
    # "DEMO" must not pick up "DEMO-UNI-…" numbers, and vice versa.
    settings.APPLICATION_NUMBER_PREFIX = "DEMO"
    ApplicationFactory(application_number=f"DEMO-UNI-{YEAR}-000016")

    assert Application.generate_application_number() == f"DEMO-{YEAR}-000001"


def test_sequence_restarts_each_year(settings):
    settings.APPLICATION_NUMBER_PREFIX = "TANOSO"
    ApplicationFactory(application_number=f"TANOSO-{YEAR - 1}-000042")

    assert Application.generate_application_number() == f"TANOSO-{YEAR}-000001"


def test_created_applications_get_sequential_numbers(client_for, applicant, document_type, settings):
    settings.APPLICATION_NUMBER_PREFIX = "TANOSO"
    client = client_for(applicant)
    payload = {"delivery_method": "email", "items": [{"document_type": str(document_type.id), "quantity": 1}]}

    numbers = [client.post(reverse("application-list"), payload, format="json").json()["application_number"] for _ in range(3)]

    assert numbers == [f"TANOSO-{YEAR}-{n:06d}" for n in (1, 2, 3)]
