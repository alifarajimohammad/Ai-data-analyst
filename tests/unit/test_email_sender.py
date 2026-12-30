"""Email delivery rejects unsafe recipients and attachment paths."""

from pathlib import Path

import pytest

from src.config.settings import EmailSettings
from src.services.email_sender import send_report_email


def _settings() -> EmailSettings:
    return EmailSettings(
        enabled=True,
        smtp_host="smtp.example.com",
        from_address="analyst@example.com",
        allowed_domains="example.com",
    )


def test_email_rejects_recipient_outside_allowlist(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="domain is not allowed"):
        send_report_email(_settings(), tmp_path, "person@outside.com", "Report", "Body", [])


def test_email_rejects_attachment_path_traversal(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Invalid attachment"):
        send_report_email(_settings(), tmp_path, "person@example.com", "Report", "Body", ["../secret.env"])
