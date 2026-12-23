"""Email: magic links and the reminder digest. The console backend captures messages in the dev
outbox instead of sending them."""

from __future__ import annotations

import html
import logging
import smtplib
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr

from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import OutboxMessage, ReminderChannel
from ..text import one_line
from . import Digest, SendResult

log = logging.getLogger(__name__)


def send_email(db: Session, *, to: str, subject: str, text: str, html_body: str | None = None,
               meta: dict | None = None) -> SendResult:
    settings = get_settings()
    if settings.email_backend == "console":
        db.add(OutboxMessage(channel="email", recipient=to, subject=subject, body=text,
                             html=html_body, meta=meta or {}))
        log.info("EMAIL to=%s subject=%s\n%s", to, subject, text)
        return SendResult(True)

    msg = build_message(to=to, subject=subject, text=text, html_body=html_body)
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
            if settings.smtp_starttls:
                smtp.starttls()
            if settings.smtp_username:
                smtp.login(settings.smtp_username, settings.smtp_password)
            smtp.send_message(msg)
    except (smtplib.SMTPException, OSError) as exc:
        return SendResult(False, error=f"smtp: {exc}"[:300])
    return SendResult(True)


def build_message(*, to: str, subject: str, text: str, html_body: str | None = None) -> EmailMessage:
    settings = get_settings()
    msg = EmailMessage()
    msg["From"] = settings.email_from
    msg["To"] = to
    msg["Subject"] = one_line(subject)
    # Mail without these is more likely to be filed as spam.
    msg["Date"] = formatdate(usegmt=True)
    sender_domain = parseaddr(settings.email_from)[1].rpartition("@")[2] or None
    msg["Message-ID"] = make_msgid(domain=sender_domain)
    msg["Auto-Submitted"] = "auto-generated"  # RFC 3834: no vacation auto-replies, please
    msg.set_content(text)
    if html_body:
        msg.add_alternative(html_body, subtype="html")
    return msg


def _wrap_html(inner: str) -> str:
    return (
        '<div style="font-family:-apple-system,Segoe UI,Roboto,sans-serif;max-width:480px;'
        'margin:0 auto;padding:24px;color:#23201d;background:#f3f0ea;border-radius:16px">'
        f"{inner}</div>"
    )


def _button(url: str, label: str) -> str:
    return (
        f'<a href="{html.escape(url)}" style="display:inline-block;background:#2f5443;color:#fff;'
        f'text-decoration:none;padding:10px 18px;border-radius:999px;font-weight:600">'
        f"{html.escape(label)}</a>"
    )


def magic_link_email(link: str, minutes: int, purpose: str = "login") -> tuple[str, str, str]:
    if purpose == "verify_email":
        # Distinct wording: confirming adds this address to an account someone else may have
        # started, so nobody should mistake it for an ordinary sign-in link.
        subject = "Confirm your email for StayClose"
        lead = "Confirm this email address for your StayClose account"
        action = "Confirm email"
        ignore = ("If you didn't ask to add this address to a StayClose account, ignore this email "
                  "and nothing will change.")
    else:
        subject = "Your StayClose sign-in link"
        lead = "Sign in to StayClose"
        action = "Sign in"
        ignore = "If you didn't ask for it, you can ignore this email."
    text = (
        f"{lead}:\n\n{link}\n\n"
        f"The link works once and expires in {minutes} minutes. {ignore}"
    )
    body = _wrap_html(
        f"<p style=\"font-size:18px\">{html.escape(lead)}</p>"
        f"<p>{_button(link, action)}</p>"
        f"<p style=\"color:#5a524b;font-size:13px\">The link works once and expires in {minutes} "
        f"minutes. {html.escape(ignore)}</p>"
    )
    return subject, text, body


def render_digest(digest: Digest) -> tuple[str, str, str]:
    lines = [digest.greeting, ""]
    parts = [f"<p style=\"font-size:18px\">{html.escape(digest.greeting)}</p>"]
    for person in digest.people:
        lines.append(f"• {person.name} might enjoy hearing from you this week.")
        parts.append(f"<p>• <strong>{html.escape(person.name)}</strong> might enjoy hearing "
                     "from you this week.</p>")
    if digest.more_count:
        lines.append(f"(+{digest.more_count} more in the app)")
        parts.append(f"<p>+{digest.more_count} more in the app</p>")
    for conf in digest.confirmations:
        lines.append(f"Did you and {conf.name} catch up? You can say so in the app.")
        parts.append(f"<p>Did you and {html.escape(conf.name)} catch up?</p>")
    for name in digest.nudges_from:
        lines.append(f"{name} is thinking of you 💛")
        parts.append(f"<p>{html.escape(name)} is thinking of you 💛</p>")
    for person in digest.slower:
        line = f"Want to make the rhythm with {person.name} a little slower? You can in the app."
        lines.append(line)
        parts.append(f"<p>{html.escape(line)}</p>")
    if digest.caught_up_line:
        lines.append(digest.caught_up_line)
        parts.append(f"<p>{html.escape(digest.caught_up_line)}</p>")
    if digest.reassurance:
        lines.extend(["", digest.reassurance])
        parts.append(f"<p style=\"color:#5a524b\">{html.escape(digest.reassurance)}</p>")
    lines.extend(["", f"Open StayClose: {digest.open_url}"])
    parts.append(f"<p>{_button(digest.open_url, 'Open StayClose')}</p>")
    settings_url = digest.open_url.rsplit("/", 1)[0] + "/settings"
    lines.append(f"Change how often StayClose writes, or turn email reminders off: {settings_url}")
    parts.append("<p style=\"color:#6f665d;font-size:12px\">Change how often StayClose writes, or "
                 f"turn email reminders off, in <a href=\"{html.escape(settings_url)}\" "
                 "style=\"color:#6f665d\">Settings</a>.</p>")
    return digest.title, "\n".join(lines), _wrap_html("".join(parts))


def send_digest(db: Session, channel: ReminderChannel, digest: Digest) -> SendResult:
    subject, text, body = render_digest(digest)
    return send_email(db, to=channel.address["email"], subject=subject, text=text, html_body=body,
                      meta={"kind": "digest"})
