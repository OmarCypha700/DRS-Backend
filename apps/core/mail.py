"""Sends mail through Brevo's web API.

The API runs over HTTPS, which every host allows; SMTP is blocked on some,
including PythonAnywhere's free plan. Covers what this app sends (plain text,
or HTML); attachments are refused rather than silently dropped.
"""

import logging
from email.utils import parseaddr

import requests
from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend

logger = logging.getLogger(__name__)

SEND_URL = "https://api.brevo.com/v3/smtp/email"


class BrevoError(Exception):
    pass


def _contact(address):
    name, email = parseaddr(address)
    return {"email": email, "name": name} if name else {"email": email}


def _payload(message):
    if message.attachments:
        raise BrevoError("This email backend does not support attachments.")
    payload = {"sender": _contact(message.from_email), "subject": message.subject}
    for field, addresses in (("to", message.to), ("cc", message.cc), ("bcc", message.bcc)):
        if addresses:
            payload[field] = [_contact(address) for address in addresses]
    if message.reply_to:
        payload["replyTo"] = _contact(message.reply_to[0])

    # Brevo takes one body. Plain text stays plain, so links are sent as written.
    html = next((body for body, kind in getattr(message, "alternatives", []) if kind == "text/html"), None)
    if html is None and message.content_subtype == "html":
        html = message.body
    if html is None:
        payload["textContent"] = message.body
    else:
        payload["htmlContent"] = html
    return payload


def _reason(response):
    try:
        return response.json()["message"]
    except (ValueError, KeyError, TypeError):
        return response.text[:200]


class BrevoEmailBackend(BaseEmailBackend):
    def send_messages(self, email_messages):
        sent = 0
        for message in email_messages:
            if not message.recipients():
                continue
            try:
                self._send(message)
            except (BrevoError, requests.RequestException):
                if not self.fail_silently:
                    raise
                logger.exception("Brevo did not accept an email")
            else:
                sent += 1
        return sent

    def _send(self, message):
        response = requests.post(
            SEND_URL,
            json=_payload(message),
            headers={"api-key": settings.BREVO_API_KEY, "accept": "application/json"},
            timeout=settings.EMAIL_TIMEOUT or 10,
        )
        if response.status_code >= 400:
            raise BrevoError(f"Brevo refused the email ({response.status_code}): {_reason(response)}")
