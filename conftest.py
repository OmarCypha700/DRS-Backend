import pytest
from rest_framework.test import APIClient

from apps.core.factories import ApplicantUserFactory, DocumentTypeFactory, RegistryOfficerUserFactory


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def client_for():
    """Returns an APIClient authenticated as the given user.

    force_authenticate bypasses cookies and CSRF, which is right for
    authorization and business-logic tests. The auth-mechanism tests in
    apps/accounts/tests/test_auth.py deliberately go through the real
    cookie login flow instead.
    """

    def _make(user):
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    return _make


@pytest.fixture
def applicant(db):
    return ApplicantUserFactory()


@pytest.fixture
def other_applicant(db):
    return ApplicantUserFactory()


@pytest.fixture
def officer(db):
    return RegistryOfficerUserFactory()


@pytest.fixture
def document_type(db):
    return DocumentTypeFactory()
