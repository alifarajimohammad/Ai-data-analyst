"""Controlled SMTP delivery for generated analysis artifacts."""

from __future__ import annotations

import smtplib
from email.message import EmailMessage
from pathlib import Path

from src.config.settings import EmailSettings


def send_report_email(
    settings: EmailSettings,
    output_dir: Path,
    recipient: str,
    subject: str,
    message: str,
    filenames: list[str],
) -> None:
    if not settings.enabled or not settings.smtp_host or not settings.from_address:
        raise ValueError("Email delivery is not configured.")
    address = recipient.strip().lower()
    if "@" not in address:
        raise ValueError("A valid recipient email address is required.")
    allowed = settings.domains()
    if allowed and address.rsplit("@", 1)[1] not in allowed:
        raise ValueError("The recipient domain is not allowed.")

    email = EmailMessage()
    email["From"] = settings.from_address
    email["To"] = address
    email["Subject"] = subject.strip()[:200]
    email.set_content(message.strip())
    root = output_dir.resolve()
    for filename in filenames:
        if filename != Path(filename).name:
            raise ValueError("Invalid attachment name.")
        path = (root / filename).resolve()
        if path.parent != root or not path.is_file() or path.suffix.lower() not in {".png", ".xlsx", ".csv"}:
            raise ValueError(f"Attachment is unavailable: {filename}")
        subtype = "png" if path.suffix.lower() == ".png" else "vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        maintype = "image" if path.suffix.lower() == ".png" else "application"
        email.add_attachment(path.read_bytes(), maintype=maintype, subtype=subtype, filename=path.name)

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=30) as smtp:
        if settings.use_tls:
            smtp.starttls()
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(email)
