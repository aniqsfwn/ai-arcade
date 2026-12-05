"""Password-reset mail. Mailpit while developing; the player's own mail account in the player build."""

from __future__ import annotations

import smtplib
from dataclasses import dataclass, field
from email.message import EmailMessage
from typing import Protocol

from app.config import Settings
from app.logs import log


@dataclass(frozen=True)
class Mail:
    to: str
    subject: str
    body: str


class Mailer(Protocol):
    def send(self, mail: Mail) -> None: ...


class SmtpMailer:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def send(self, mail: Mail) -> None:
        s = self._settings
        message = EmailMessage()
        message["From"] = s.smtp_from
        message["To"] = mail.to
        message["Subject"] = mail.subject
        message.set_content(mail.body)
        try:
            with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as smtp:
                if s.smtp_starttls:
                    smtp.starttls()
                if s.smtp_user:
                    smtp.login(s.smtp_user, s.smtp_password)
                smtp.send_message(message)
        except (OSError, smtplib.SMTPException):
            # Logged without the address or the link: the reply to the player is the same either way.
            log.error("reset mail not sent", extra={"event": "reset_mail_failed", "outcome": "error"})


@dataclass
class RecordingMailer:
    """Keeps mail in a list instead of sending it. Used by the tests."""

    sent: list[Mail] = field(default_factory=list)

    def send(self, mail: Mail) -> None:
        self.sent.append(mail)


class DisabledMailer:
    def send(self, mail: Mail) -> None:  # noqa: ARG002
        log.info("reset mail skipped, mail is off", extra={"event": "reset_mail_skipped"})


def reset_mail(to: str, link: str, minutes: int) -> Mail:
    body = (
        "Someone asked to reset the password for your AI Arcade account.\n\n"
        f"Open this link within {minutes} minutes to choose a new password:\n{link}\n\n"
        "The link works once. If you did not ask for this, ignore this email; your password stays the same.\n"
    )
    return Mail(to=to, subject="Reset your AI Arcade password", body=body)
