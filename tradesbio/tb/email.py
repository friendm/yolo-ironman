"""Send Django email through Resend's HTTPS API.

Railway's Free, Trial and Hobby plans block outbound SMTP, so on those plans an SMTP send hangs until gunicorn
kills the request. This backend posts each message to https://api.resend.com/emails over HTTPS instead.
Set RESEND_API_KEY to use it. (A copy of config/email.py in New Pulls; this service deploys on its own.)
"""

from __future__ import annotations

import base64
import logging
from email.utils import formataddr, parseaddr

import requests
from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend
from django.core.mail.message import EmailMessage

log = logging.getLogger(__name__)

API_URL = "https://api.resend.com/emails"


class ResendError(Exception):
    pass


def _address(value: str) -> str:
    name, addr = parseaddr(value)
    return formataddr((name, addr)) if name else addr


def payload(message: EmailMessage) -> dict:
    data: dict = {
        "from": _address(message.from_email or settings.DEFAULT_FROM_EMAIL),
        "to": [_address(a) for a in message.to],
        "subject": message.subject,
    }
    if message.cc:
        data["cc"] = [_address(a) for a in message.cc]
    if message.bcc:
        data["bcc"] = [_address(a) for a in message.bcc]
    if message.reply_to:
        data["reply_to"] = [_address(a) for a in message.reply_to]
    body_key = "html" if message.content_subtype == "html" else "text"
    data[body_key] = message.body
    for content, mimetype in getattr(message, "alternatives", None) or []:
        if mimetype == "text/html":
            data["html"] = content
    if message.extra_headers:
        data["headers"] = {k: str(v) for k, v in message.extra_headers.items() if k.lower() not in {"from", "to"}}
    attachments = []
    for attachment in message.attachments:
        if isinstance(attachment, tuple):  # (filename, content, mimetype); MIMEBase parts aren't used here
            filename, content, mimetype = attachment
            if isinstance(content, str):
                content = content.encode()
            item = {"filename": filename, "content": base64.b64encode(content).decode()}
            if mimetype:
                item["content_type"] = mimetype
            attachments.append(item)
    if attachments:
        data["attachments"] = attachments
    return data


class ResendEmailBackend(BaseEmailBackend):
    def __init__(self, fail_silently=False, api_key=None, timeout=None, **kwargs):
        super().__init__(fail_silently=fail_silently, **kwargs)
        self.api_key = api_key or settings.RESEND_API_KEY
        self.timeout = timeout or settings.EMAIL_TIMEOUT or 10
        self.session: requests.Session | None = None

    def open(self):
        if self.session is None:
            self.session = requests.Session()
            self.session.headers["Authorization"] = f"Bearer {self.api_key}"
            return True
        return False

    def close(self):
        if self.session is not None:
            self.session.close()
            self.session = None

    def send_messages(self, email_messages):
        if not email_messages:
            return 0
        created = self.open()
        sent = 0
        try:
            for message in email_messages:
                if not message.recipients():
                    continue
                try:
                    response = self.session.post(API_URL, json=payload(message), timeout=self.timeout)
                    if response.status_code >= 400:
                        raise ResendError(f"Resend answered {response.status_code}: {response.text[:300]}")
                    sent += 1
                except (requests.RequestException, ResendError):
                    if not self.fail_silently:
                        raise
                    log.exception("sending email through Resend failed")
        finally:
            if created:
                self.close()
        return sent
