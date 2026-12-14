import logging
from email.message import EmailMessage

import aiosmtplib
import resend
from fastapi.templating import Jinja2Templates

from src.config import settings

logger = logging.getLogger(__name__)
templates = Jinja2Templates(directory="src/templates")


def _format_sender() -> str:
    mail_from = settings.mail_from.strip()
    mail_from_name = settings.mail_from_name.strip()
    if mail_from_name and "<" not in mail_from:
        return f"{mail_from_name} <{mail_from}>"
    return mail_from


async def send_email(
    to_email: str,
    subject: str,
    plain_text: str,
    html_content: str | None = None,
) -> None:
    api_key = (
        settings.resend_api_key.get_secret_value().strip()
        if settings.resend_api_key
        else ""
    )

    if api_key:
        resend.api_key = api_key
        params: resend.Emails.SendParams = {
            "from": _format_sender(),
            "to": [to_email],
            "subject": subject,
            "text": plain_text,
        }
        if html_content:
            params["html"] = html_content

        try:
            response = await resend.Emails.send_async(params)
            email_id = response.get("id") if isinstance(response, dict) else response
            logger.info(
                "Email sent via Resend to=%s subject=%r id=%s",
                to_email,
                subject,
                email_id,
            )
        except Exception:
            logger.exception(
                "Failed to send email via Resend to=%s subject=%r",
                to_email,
                subject,
            )
            raise
        return

    if settings.is_production:
        error_msg = "RESEND_API_KEY is not configured for production email delivery."
        logger.error(error_msg)
        raise RuntimeError(error_msg)

    message = EmailMessage()
    message["From"] = _format_sender()
    message["To"] = to_email
    message["Subject"] = subject

    message.set_content(plain_text)

    if html_content:
        message.add_alternative(html_content, subtype="html")

    await aiosmtplib.send(
        message,
        hostname=settings.mail_server,
        port=settings.mail_port,
        username=settings.mail_username or None,
        password=settings.mail_password.get_secret_value() or None,
        start_tls=settings.mail_use_tls,
    )


async def send_password_reset_email(to_email: str, username: str, token: str) -> None:
    reset_url = f"{settings.frontend_url}/reset-password?token={token}"

    template = templates.env.get_template("email/password_reset.html")
    html_content = template.render(reset_url=reset_url, username=username)

    plain_text = f"""Hi {username},

You requested to reset your password. Click the link below to set a new password:

{reset_url}

This link will expire in 1 hour.

If you didn't request this, you can safely ignore this email.

Best regards,
Dangon.com
"""

    await send_email(
        to_email=to_email,
        subject="Reset Your Password - Dangon.com",
        plain_text=plain_text,
        html_content=html_content,
    )


async def send_verification_email(
    to_email: str,
    username: str,
    token: str,
    code: str,
) -> None:
    verify_url = f"{settings.frontend_url}/verify-email?token={token}"
    expiration_minutes = settings.verification_code_expiration_minutes

    template = templates.env.get_template("email/verify_email.html")
    html_content = template.render(
        verify_url=verify_url,
        code=code,
        username=username,
        expiration_minutes=expiration_minutes,
    )

    plain_text = f"""Hi {username},

Thanks for creating an account on Dangon.com! Please confirm your email address using the verification code below:

Verification code: {code}

Or click the link below to verify automatically:
{verify_url}

This code and link will expire in {expiration_minutes} minutes.

If you didn't request this, you can safely ignore this email.

Best regards,
Dangon.com
"""

    await send_email(
        to_email=to_email,
        subject="Your Verification Code - Dangon.com",
        plain_text=plain_text,
        html_content=html_content,
    )
