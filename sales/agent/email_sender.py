import base64
from typing import Dict, Any

import requests
from django.conf import settings

# Configured in .env, see sales/sales/settings.py
TEST_MODE = settings.EMAIL_TEST_MODE
TEST_EMAIL = settings.EMAIL_TEST_RECIPIENT

BREVO_SEND_URL = "https://api.brevo.com/v3/smtp/email"
ATTACHMENT_PATH = settings.PROJECT_ROOT / "Company_Services.pdf"


def _send_via_microservice(to_email: str, subject: str, body: str) -> Dict[str, Any]:
    """Local Docker setup: the email container sends through Gmail SMTP."""
    endpoint = f"{settings.EMAIL_MICROSERVICE_URL.rstrip('/')}/api/send-email"
    response = requests.post(
        endpoint,
        json={"to_email": to_email, "subject": subject, "body": body},
        timeout=settings.EMAIL_MICROSERVICE_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    data = response.json()
    result = data.get("result", {}) if isinstance(data, dict) else {}
    return {
        "ok": True,
        "provider_status": result.get("status"),
        "provider_code": result.get("status_code"),
        "message_id": result.get("message_id"),
        "raw": data,
    }


def _send_via_brevo(to_email: str, subject: str, body: str) -> Dict[str, Any]:
    """Hosted setup: Brevo's HTTPS API, for hosts that block SMTP ports."""
    if not settings.BREVO_API_KEY or not settings.FROM_EMAIL:
        raise RuntimeError("Set BREVO_API_KEY and FROM_EMAIL to send with Brevo.")

    sender = {"email": settings.FROM_EMAIL}
    if settings.COMPANY_NAME:
        sender["name"] = settings.COMPANY_NAME

    payload: Dict[str, Any] = {
        "sender": sender,
        "to": [{"email": to_email}],
        "subject": subject,
        # Same formatting as the email container: plain text with line breaks
        "htmlContent": body.replace("\n", "<br>"),
        "headers": {
            "List-Unsubscribe": f"<mailto:unsubscribe@{settings.FROM_EMAIL.split('@')[-1]}>"
        },
    }
    if ATTACHMENT_PATH.exists():
        payload["attachment"] = [
            {
                "name": ATTACHMENT_PATH.name,
                "content": base64.b64encode(ATTACHMENT_PATH.read_bytes()).decode(),
            }
        ]

    response = requests.post(
        BREVO_SEND_URL,
        json=payload,
        headers={"api-key": settings.BREVO_API_KEY, "accept": "application/json"},
        timeout=settings.EMAIL_MICROSERVICE_TIMEOUT_SECONDS,
    )
    if response.status_code >= 400:
        raise RuntimeError(f"Brevo returned {response.status_code}: {response.text[:300]}")
    data = response.json() if response.content else {}
    return {
        "ok": True,
        "provider_status": "success",
        "provider_code": response.status_code,
        "message_id": data.get("messageId"),
        "raw": data,
    }


def send_email_payload(
    to_email: str,
    subject: str,
    body: str,
) -> Dict[str, Any]:
    if TEST_MODE:
        print(f"[TEST MODE] Redirecting email to {TEST_EMAIL}")
        to_email = TEST_EMAIL

    try:
        if settings.EMAIL_PROVIDER == "brevo":
            return _send_via_brevo(to_email, subject, body)
        return _send_via_microservice(to_email, subject, body)
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def send_approved_outreach(outreach) -> Dict[str, Any]:
    return send_email_payload(
        to_email=outreach.contact.contact_email,
        subject=outreach.final_subject,
        body=outreach.final_body,
    )
