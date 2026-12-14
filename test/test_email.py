from unittest.mock import AsyncMock, patch

import pytest
import resend
from pydantic import SecretStr

import email_utils


@pytest.mark.anyio
async def test_send_verification_email_uses_resend(monkeypatch):
    monkeypatch.setattr(
        email_utils.settings,
        "resend_api_key",
        SecretStr("re_test_123456"),
    )
    monkeypatch.setattr(email_utils.settings, "mail_from", "noreply@dangon.com")
    monkeypatch.setattr(email_utils.settings, "mail_from_name", "Dangon.com")
    monkeypatch.setattr(email_utils.settings, "frontend_url", "https://dangon.com")

    with patch.object(
        resend.Emails,
        "send_async",
        new_callable=AsyncMock,
        return_value={"id": "email_123"},
    ) as mock_resend_send:
        await email_utils.send_verification_email(
            to_email="user@example.com",
            username="dani",
            token="tok_abc123",
            code="482910",
        )

    assert resend.api_key == "re_test_123456"
    mock_resend_send.assert_awaited_once()
    params = mock_resend_send.call_args.args[0]
    assert params["from"] == "Dangon.com <noreply@dangon.com>"
    assert params["to"] == ["user@example.com"]
    assert params["subject"] == "Your Verification Code - Dangon.com"
    assert "482910" in params["text"]
    assert "https://dangon.com/verify-email?token=tok_abc123" in params["text"]
    assert "482910" in params["html"]
    assert "https://dangon.com/verify-email?token=tok_abc123" in params["html"]


@pytest.mark.anyio
async def test_send_password_reset_email_uses_resend(monkeypatch):
    monkeypatch.setattr(
        email_utils.settings,
        "resend_api_key",
        SecretStr("re_test_reset"),
    )
    monkeypatch.setattr(email_utils.settings, "mail_from", "noreply@dangon.com")
    monkeypatch.setattr(email_utils.settings, "mail_from_name", "Dangon.com")
    monkeypatch.setattr(email_utils.settings, "frontend_url", "https://dangon.com")

    with patch.object(
        resend.Emails,
        "send_async",
        new_callable=AsyncMock,
        return_value={"id": "email_456"},
    ) as mock_resend_send:
        await email_utils.send_password_reset_email(
            to_email="user@example.com",
            username="dani",
            token="reset_tok_999",
        )

    mock_resend_send.assert_awaited_once()
    params = mock_resend_send.call_args.args[0]
    assert params["from"] == "Dangon.com <noreply@dangon.com>"
    assert params["to"] == ["user@example.com"]
    assert params["subject"] == "Reset Your Password - Dangon.com"
    assert "https://dangon.com/reset-password?token=reset_tok_999" in params["text"]
    assert "https://dangon.com/reset-password?token=reset_tok_999" in params["html"]


@pytest.mark.anyio
async def test_send_email_raises_in_production_without_resend_key(monkeypatch):
    monkeypatch.setattr(email_utils.settings, "resend_api_key", None)
    monkeypatch.setattr(email_utils.settings, "environment", "production")

    with pytest.raises(RuntimeError, match="RESEND_API_KEY"):
        await email_utils.send_email(
            to_email="user@example.com",
            subject="Test",
            plain_text="Hello",
        )


@pytest.mark.anyio
async def test_send_email_falls_back_to_smtp_in_development(monkeypatch):
    monkeypatch.setattr(email_utils.settings, "resend_api_key", None)
    monkeypatch.setattr(email_utils.settings, "environment", "development")
    monkeypatch.setattr(email_utils.settings, "mail_from", "dev@dangon.com")
    monkeypatch.setattr(email_utils.settings, "mail_from_name", "Dangon Dev")

    with patch(
        "email_utils.aiosmtplib.send",
        new_callable=AsyncMock,
    ) as mock_smtp_send:
        await email_utils.send_email(
            to_email="user@example.com",
            subject="Dev Test",
            plain_text="Hello dev",
            html_content="<p>Hello dev</p>",
        )

    mock_smtp_send.assert_awaited_once()
    sent_message = mock_smtp_send.call_args.args[0]
    assert sent_message["From"] == "Dangon Dev <dev@dangon.com>"
    assert sent_message["To"] == "user@example.com"
    assert sent_message["Subject"] == "Dev Test"
