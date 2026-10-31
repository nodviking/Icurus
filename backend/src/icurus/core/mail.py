"""Outgoing email. In development it goes to Mailpit (http://localhost:8025); if no SMTP server
answers, the message is logged so sign-up still works on a bare machine."""

import logging
from email.message import EmailMessage

import aiosmtplib

from icurus.core.config import settings

log = logging.getLogger("icurus.mail")
#: the last messages sent, for tests and the dev console
outbox: list[EmailMessage] = []


async def send(to: str, subject: str, body: str) -> None:
    msg = EmailMessage()
    msg["From"] = settings().mail_from
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    outbox.append(msg)
    del outbox[:-50]
    try:
        await aiosmtplib.send(msg, hostname=settings().smtp_host, port=settings().smtp_port, timeout=5)
    except Exception as e:  # noqa: BLE001 - mail must never break the request
        log.warning("mail to %s not sent (%s); body follows\n%s", to, e, body)
