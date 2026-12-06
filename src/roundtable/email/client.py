import logging
from email.message import EmailMessage

import aiosmtplib

from roundtable.email import render
from roundtable.invites.service import get_settings
from roundtable.models import async_session
from roundtable.models.site_settings import SiteSettings

logger = logging.getLogger(__name__)

_DEFAULT_FROM = "Roundtable <noreply@example.com>"


def _build_message(settings: SiteSettings, to: str, subject: str, text: str, html: str) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = settings.smtp_from or _DEFAULT_FROM
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    return msg


async def _deliver(to: str, subject: str, text: str, html: str, action_url: str | None = None) -> None:
    """Send a message using the DB-configured SMTP settings. When SMTP isn't set
    up, log the actionable link (verify/reset/invite) so a fresh/SMTP-less
    instance still works; production sets SMTP, so the link is never logged there."""
    async with async_session() as db:
        settings = await get_settings(db)
        host = settings.smtp_host
        port = settings.smtp_port
        username = settings.smtp_username
        password = settings.smtp_password
        use_tls = settings.smtp_use_tls
        msg = _build_message(settings, to, subject, text, html)

    if not host:
        if action_url:
            logger.warning("SMTP not configured — %s: %s", subject, action_url)
        else:
            logger.warning("SMTP not configured; would have sent: %s", subject)
        return

    await aiosmtplib.send(
        msg,
        hostname=host,
        port=port,
        username=username or None,
        password=password or None,
        start_tls=use_tls,
    )


async def send_verify_email(to: str, display_name: str, verify_url: str) -> None:
    m = render.build_verify_email(display_name, verify_url)
    await _deliver(to, m["subject"], m["text"], m["html"], action_url=verify_url)


async def send_password_reset_email(to: str, display_name: str, reset_url: str) -> None:
    m = render.build_password_reset(display_name, reset_url)
    await _deliver(to, m["subject"], m["text"], m["html"], action_url=reset_url)


async def send_invite_email(
    to: str, inviter_name: str, invite_url: str, note: str | None = None
) -> None:
    m = render.build_invite(inviter_name, invite_url, note)
    await _deliver(to, m["subject"], m["text"], m["html"], action_url=invite_url)


async def send_digest_email(
    to: str, display_name: str, items_text: str, items_html: str, base_url: str
) -> None:
    m = render.build_digest(display_name, items_text, items_html, base_url)
    await _deliver(to, m["subject"], m["text"], m["html"])


class SmtpNotConfigured(RuntimeError):
    """Raised by the test path when no SMTP host is set."""


async def send_test_email(to: str) -> None:
    """Send a connectivity test using the saved SMTP settings. Unlike the normal
    senders this does NOT swallow failures — it raises SmtpNotConfigured when no
    host is set and propagates SMTP errors so the admin sees the real reason."""
    m = render.build_smtp_test()
    async with async_session() as db:
        settings = await get_settings(db)
        if not settings.smtp_host:
            raise SmtpNotConfigured("No SMTP host configured.")
        msg = _build_message(settings, to, m["subject"], m["text"], m["html"])
        await aiosmtplib.send(
            msg,
            hostname=settings.smtp_host,
            port=settings.smtp_port,
            username=settings.smtp_username or None,
            password=settings.smtp_password or None,
            start_tls=settings.smtp_use_tls,
        )
