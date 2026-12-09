"""Who can see and act on which application.

- Applicant endpoints scope by ``applicant=request.user``: an applicant never
  sees another applicant's application. Out-of-scope objects 404 (not 403),
  so ids can't be probed for existence.
- Registry endpoints see every submitted application, but never drafts — a
  draft isn't submitted yet, so it's still private to the applicant.
"""

import pytest
from django.urls import reverse

from apps.applications.constants import ApplicationStatus
from apps.core.factories import ApplicationFactory, ApplicationItemFactory

pytestmark = pytest.mark.django_db


def _result_ids(response):
    return {row["id"] for row in response.json()["results"]}


# ---------------------------------------------------------------------------
# Applicant-facing
# ---------------------------------------------------------------------------


def test_applicant_list_returns_only_their_own_applications(client_for, applicant, other_applicant):
    own = ApplicationFactory(applicant=applicant)
    ApplicationFactory(applicant=other_applicant)

    response = client_for(applicant).get(reverse("application-list"))

    assert response.status_code == 200
    assert _result_ids(response) == {str(own.id)}


def test_applicant_cannot_retrieve_someone_elses_application(client_for, applicant, other_applicant):
    other = ApplicationFactory(applicant=other_applicant, status=ApplicationStatus.SUBMITTED)

    response = client_for(applicant).get(reverse("application-detail", args=[other.id]))

    assert response.status_code == 404


def test_applicant_cannot_edit_submit_or_delete_someone_elses_draft(client_for, applicant, other_applicant):
    other = ApplicationFactory(applicant=other_applicant)
    ApplicationItemFactory(application=other, price=0)
    client = client_for(applicant)

    edit = client.patch(reverse("application-detail", args=[other.id]), {"subject_full_name": "Hijacked"}, format="json")
    submit = client.post(reverse("application-submit", args=[other.id]))
    delete = client.delete(reverse("application-detail", args=[other.id]))

    assert (edit.status_code, submit.status_code, delete.status_code) == (404, 404, 404)
    other.refresh_from_db()
    assert other.subject_full_name == "Test Subject"
    assert other.status == ApplicationStatus.DRAFT


# ---------------------------------------------------------------------------
# Registry-facing
# ---------------------------------------------------------------------------


def test_officer_sees_all_submitted_applications_but_no_drafts(client_for, officer, applicant, other_applicant):
    submitted = ApplicationFactory(applicant=applicant, status=ApplicationStatus.SUBMITTED)
    reviewing = ApplicationFactory(applicant=other_applicant, status=ApplicationStatus.UNDER_REVIEW)
    ApplicationFactory(applicant=applicant, status=ApplicationStatus.DRAFT)

    response = client_for(officer).get(reverse("registry-application-list"))

    assert response.status_code == 200
    assert _result_ids(response) == {str(submitted.id), str(reviewing.id)}


def test_officer_cannot_open_or_act_on_a_draft(client_for, officer, applicant):
    draft = ApplicationFactory(applicant=applicant, status=ApplicationStatus.DRAFT)
    client = client_for(officer)

    detail = client.get(reverse("registry-application-detail", args=[draft.id]))
    update = client.post(
        reverse("registry-application-update-status", args=[draft.id]),
        {"status": ApplicationStatus.REJECTED},
        format="json",
    )
    bulk = client.post(
        reverse("registry-application-bulk-update-status"),
        {"ids": [str(draft.id)], "status": ApplicationStatus.REJECTED},
        format="json",
    )

    assert (detail.status_code, update.status_code) == (404, 404)
    assert bulk.json() == {"updated": [], "failed": [{"id": str(draft.id), "error": "Not found."}]}
    draft.refresh_from_db()
    assert draft.status == ApplicationStatus.DRAFT


def test_export_never_includes_drafts(client_for, officer, applicant):
    submitted = ApplicationFactory(applicant=applicant, status=ApplicationStatus.SUBMITTED)
    draft = ApplicationFactory(applicant=applicant, status=ApplicationStatus.DRAFT)

    response = client_for(officer).get(
        reverse("registry-application-export"), {"ids": f"{submitted.id},{draft.id}", "file_type": "csv"}
    )

    assert response.status_code == 200
    body = response.content.decode()
    assert submitted.application_number in body
    assert draft.application_number not in body


# ---------------------------------------------------------------------------
# Role boundary
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("user_fixture", "url_name"),
    [
        pytest.param("officer", "application-list", id="officer-on-applicant-endpoint"),
        pytest.param("applicant", "registry-application-list", id="applicant-on-registry-endpoint"),
    ],
)
def test_roles_cannot_use_each_others_endpoints(request, client_for, user_fixture, url_name):
    user = request.getfixturevalue(user_fixture)

    response = client_for(user).get(reverse(url_name))

    assert response.status_code == 403
