import http.client
import json

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend


class ResendBackend(BaseEmailBackend):
    """Deliver Tippet's transactional messages over HTTPS."""

    def send_messages(self, email_messages):
        sent = 0
        for message in email_messages or ():
            if not message.recipients():
                continue
            payload = {
                "from": message.from_email, "to": message.to, "subject": message.subject,
                "text": message.body,
            }
            if message.cc:
                payload["cc"] = message.cc
            if message.bcc:
                payload["bcc"] = message.bcc
            if message.reply_to:
                payload["reply_to"] = message.reply_to
            connection = http.client.HTTPSConnection("api.resend.com", timeout=settings.EMAIL_TIMEOUT)
            try:
                connection.request("POST", "/emails", body=json.dumps(payload), headers={
                    "Authorization": f"Bearer {settings.RESEND_API_KEY}",
                    "Content-Type": "application/json",
                    "User-Agent": "Tippet/1.0",
                })
                with connection.getresponse() as response:
                    if not 200 <= response.status < 300:
                        raise OSError(f"Email delivery returned HTTP {response.status}.")
                sent += 1
            except (OSError, http.client.HTTPException):
                if not self.fail_silently:
                    raise
            finally:
                connection.close()
        return sent
