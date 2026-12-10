from decimal import Decimal

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.core.factories import (
    ApplicantUserFactory,
    ApplicationItemFactory,
    DocumentTypeFactory,
    RegistryOfficerUserFactory,
)
from apps.documents.models import DocumentType, Program

DOCUMENTS = "registry-document-type-list"
PROGRAMS = "registry-program-list"


@pytest.fixture
def manager(db):
    return RegistryOfficerUserFactory(can_manage_officers=True)


def _detail(list_name, item):
    return reverse(list_name.replace("-list", "-detail"), args=[item.pk])


@pytest.mark.parametrize("list_name", [DOCUMENTS, PROGRAMS])
def test_only_a_chosen_officer_can_change_the_lists(client_for, applicant, officer, list_name):
    payload = {"name": "New entry", "price": "10.00"}

    assert client_for(applicant).get(reverse(list_name)).status_code == 403
    assert client_for(applicant).post(reverse(list_name), payload, format="json").status_code == 403
    assert client_for(officer).get(reverse(list_name)).status_code == 200
    assert client_for(officer).post(reverse(list_name), payload, format="json").status_code == 403
    assert not Program.objects.exists() and not DocumentType.objects.exists()


def test_an_ordinary_officer_cannot_edit_a_price(client_for, officer, document_type):
    response = client_for(officer).patch(_detail(DOCUMENTS, document_type), {"price": "1.00"}, format="json")

    assert response.status_code == 403
    document_type.refresh_from_db()
    assert document_type.price == Decimal("50.00")


def test_a_manager_adds_a_document_type_that_applicants_then_see(client_for, manager, applicant):
    response = client_for(manager).post(reverse(DOCUMENTS), {"name": "Official Transcript", "price": "50.00"}, format="json")

    assert response.status_code == 201
    assert DocumentType.objects.get().code == "official-transcript"
    offered = client_for(applicant).get(reverse("document-type-list")).json()["results"]
    assert [item["name"] for item in offered] == ["Official Transcript"]
    entry = AuditLog.objects.get(action="document_type_created")
    assert entry.user == manager and entry.changes["price"] == "50.00"


def test_codes_stay_unique_when_names_reduce_to_the_same_one(client_for, manager):
    client = client_for(manager)
    for name in ("Result slip", "Result-slip"):
        assert client.post(reverse(DOCUMENTS), {"name": name, "price": "0"}, format="json").status_code == 201

    assert sorted(DocumentType.objects.values_list("code", flat=True)) == ["result-slip", "result-slip-2"]


@pytest.mark.parametrize("price", ["-1", "1.005", "free", ""])
def test_a_price_must_be_zero_or_more_with_two_decimals(client_for, manager, price):
    response = client_for(manager).post(reverse(DOCUMENTS), {"name": "Letter", "price": price}, format="json")

    assert response.status_code == 400
    assert not DocumentType.objects.exists()


@pytest.mark.parametrize("list_name", [DOCUMENTS, PROGRAMS])
def test_names_differing_only_by_capitals_are_refused(client_for, manager, list_name):
    client = client_for(manager)
    assert client.post(reverse(list_name), {"name": "Nursing", "price": "5"}, format="json").status_code == 201

    response = client.post(reverse(list_name), {"name": "  nursing ", "price": "5"}, format="json")

    assert response.status_code == 400
    assert "already" in response.json()["error"]["message"]


def test_a_price_change_is_audited_and_leaves_existing_requests_alone(client_for, manager, document_type):
    item = ApplicationItemFactory(document_type=document_type)

    response = client_for(manager).patch(_detail(DOCUMENTS, document_type), {"price": "75.00"}, format="json")

    assert response.status_code == 200
    item.refresh_from_db()
    assert item.price == Decimal("50.00")
    assert AuditLog.objects.get(action="document_type_updated").changes == {"price": ["50.00", "75.00"]}


def test_a_hidden_item_leaves_the_applicant_list_but_not_the_registry_one(client_for, manager, applicant):
    document_type = DocumentTypeFactory()

    assert client_for(manager).patch(_detail(DOCUMENTS, document_type), {"is_active": False}, format="json").status_code == 200

    assert client_for(applicant).get(reverse("document-type-list")).json()["results"] == []
    assert [row["is_active"] for row in client_for(manager).get(reverse(DOCUMENTS)).json()] == [False]


def test_a_form_post_is_refused_rather_than_saved_as_hidden(client_for, manager):
    response = client_for(manager).post(reverse(DOCUMENTS), {"name": "Letter", "price": "5"})

    assert response.status_code == 415
    assert not DocumentType.objects.exists()


def test_nothing_can_be_deleted(client_for, manager, document_type):
    assert client_for(manager).delete(_detail(DOCUMENTS, document_type)).status_code == 405
    assert DocumentType.objects.filter(pk=document_type.pk).exists()


def test_renaming_a_program_carries_the_new_name_to_profiles(client_for, manager):
    program = Program.objects.create(name="BSc Nursing")
    on_it = ApplicantUserFactory(profile__program="BSc Nursing")
    elsewhere = ApplicantUserFactory(profile__program="BSc Midwifery")

    response = client_for(manager).patch(_detail(PROGRAMS, program), {"name": "BSc General Nursing"}, format="json")

    assert response.status_code == 200
    on_it.applicant_profile.refresh_from_db()
    elsewhere.applicant_profile.refresh_from_db()
    assert on_it.applicant_profile.program == "BSc General Nursing"
    assert elsewhere.applicant_profile.program == "BSc Midwifery"


def test_the_signed_in_officer_is_told_whether_they_can_manage(client_for, manager, officer):
    assert client_for(manager).get(reverse("auth-me")).json()["can_manage_officers"] is True
    assert client_for(officer).get(reverse("auth-me")).json()["can_manage_officers"] is False
