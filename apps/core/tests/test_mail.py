"""The Brevo email backend. No test here reaches the network."""

from unittest.mock import Mock

import pytest
import requests
from django.core.mail import EmailMessage, EmailMultiAlternatives, send_mail
from django.urls import reverse

from apps.accounts.models import User
from apps.core.factories import DEFAULT_PASSWORD
from apps.core.mail import SEND_URL, BrevoError

KEY = "xkeysib-test-key"


@pytest.fixture
def brevo(settings, monkeypatch):
    """Sends through the real backend, with the HTTP call replaced."""
    settings.EMAIL_BACKEND = "apps.core.mail.BrevoEmailBackend"
    settings.BREVO_API_KEY = KEY
    settings.DEFAULT_FROM_EMAIL = "Registry Office <registry@example.test>"
    post = Mock(return_value=Mock(status_code=201))
    monkeypatch.setattr("apps.core.mail.requests.post", post)
    return post


def _refusal():
    return Mock(status_code=401, json=Mock(return_value={"message": "Key not found", "code": "unauthorized"}))


def _send(**options):
    return send_mail("Reset your password", "http://example.test/reset", None, ["ama@example.test"], **options)


def test_a_plain_email_is_sent_to_brevo_as_plain_text(brevo):
    assert _send() == 1

    (url,), request = brevo.call_args
    assert url == SEND_URL
    assert request["headers"]["api-key"] == KEY
    assert request["timeout"]
    assert request["json"] == {
        "sender": {"email": "registry@example.test", "name": "Registry Office"},
        "to": [{"email": "ama@example.test"}],
        "subject": "Reset your password",
        "textContent": "http://example.test/reset",
    }


def test_an_html_version_is_sent_instead_of_the_text(brevo):
    message = EmailMultiAlternatives("Hi", "plain", to=["ama@example.test"])
    message.attach_alternative("<p>rich</p>", "text/html")
    message.send()

    payload = brevo.call_args.kwargs["json"]
    assert payload["htmlContent"] == "<p>rich</p>"
    assert "textContent" not in payload


def test_a_refusal_raises_with_brevos_reason_and_without_the_key(brevo):
    brevo.return_value = _refusal()

    with pytest.raises(BrevoError, match="Key not found") as error:
        _send()

    assert KEY not in str(error.value)


@pytest.mark.parametrize("failure", [{"return_value": _refusal()}, {"side_effect": requests.ConnectionError()}])
def test_fail_silently_is_respected(brevo, failure):
    brevo.configure_mock(**failure)

    assert _send(fail_silently=True) == 0


def test_attachments_are_refused_not_dropped(brevo):
    message = EmailMessage("Hi", "body", to=["ama@example.test"])
    message.attach("record.pdf", b"%PDF", "application/pdf")

    with pytest.raises(BrevoError, match="attachments"):
        message.send()
    brevo.assert_not_called()


@pytest.mark.django_db
def test_an_invitation_brevo_refuses_creates_no_officer(brevo, officer, client_for):
    officer.can_manage_officers = True
    officer.save()
    brevo.return_value = _refusal()

    response = client_for(officer).post(
        reverse("officer-list"),
        {"email": "new@example.test", "first_name": "N", "last_name": "O", "current_password": DEFAULT_PASSWORD},
    )

    assert response.status_code == 503
    assert not User.objects.filter(email="new@example.test").exists()


@pytest.mark.django_db
def test_forgot_password_answers_the_same_when_email_fails(brevo, applicant, client):
    brevo.return_value = _refusal()
    url = reverse("auth-password-forgot")

    registered = client.post(url, {"email": applicant.email}, content_type="application/json")
    unknown = client.post(url, {"email": "nobody@example.test"}, content_type="application/json")

    assert (registered.status_code, registered.json()) == (unknown.status_code, unknown.json())
    assert registered.status_code == 200
