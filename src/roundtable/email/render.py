"""Email rendering — dependency-free so both the SMTP client and the example
generator (scripts/render_email_examples.py) share one source of truth.

Every HTML email is the same branded shell (templates/_layout.html: dark
obsidian card, Roundtable wordmark, slate-blue accent matching the app's
--fs-accent) wrapped around a per-email content fragment. Builders return
{"subject", "text", "html"} so callers only deliver — they never assemble markup.
"""
import html as _html
from pathlib import Path

TEMPLATES_DIR = Path(__file__).parent / "templates"

# Slate-blue accent used for links inside the footer (matches the app accent).
_FOOTER_LINK = "color:#8aa0c4; text-decoration:underline;"


def render(template_name: str, **context: object) -> str:
    """Flat `{{ key }}` substitution against a template file. Values are inserted
    verbatim — callers escape anything user-supplied before passing it in here."""
    text = (TEMPLATES_DIR / template_name).read_text(encoding="utf-8")
    for key, value in context.items():
        text = text.replace(f"{{{{ {key} }}}}", str(value))
    return text


def _wrap(fragment: str, *, title: str, preheader: str, footer_note: str, **context: object) -> str:
    """Render a content fragment and drop it into the shared branded layout."""
    content = render(fragment, **context)
    return render(
        "_layout.html", title=title, preheader=preheader, footer_note=footer_note, content=content
    )


def digest_item_html(who: str, phrase: str, url: str) -> str:
    """One styled <li> for the digest list. Shared by the digest builder and the
    example generator so the markup (incl. the theme-adaptive classes) stays in
    one place. `phrase` is trusted static copy; `who`/`url` are escaped."""
    return (
        '<li class="text" style="margin:0 0 10px; font-family:Arial,Helvetica,sans-serif; '
        'color:#e8e4d8; font-size:15px; line-height:1.5;">'
        f"{_html.escape(who)} {phrase} — "
        f'<a class="link" href="{_html.escape(url, quote=True)}" '
        'style="color:#8aa0c4; text-decoration:none;">view</a></li>'
    )


def build_verify_email(display_name: str, verify_url: str) -> dict:
    subject = "Confirm your Roundtable email"
    text = render("verify_email.txt", display_name=display_name, verify_url=verify_url)
    html = _wrap(
        "verify_email.html",
        title=subject,
        preheader="Confirm your email to finish setting up your Roundtable account.",
        footer_note=(
            "You received this email because this address was used to create a Roundtable "
            "account. If that wasn't you, you can safely ignore it."
        ),
        display_name=_html.escape(display_name),
        verify_url=_html.escape(verify_url, quote=True),
    )
    return {"subject": subject, "text": text, "html": html}


def build_password_reset(display_name: str, reset_url: str) -> dict:
    subject = "Reset your Roundtable password"
    text = render("password_reset.txt", display_name=display_name, reset_url=reset_url)
    html = _wrap(
        "password_reset.html",
        title=subject,
        preheader="Choose a new password for your Roundtable account.",
        footer_note=(
            "You received this email because a password reset was requested for this address "
            "on Roundtable. If it wasn't you, no changes were made."
        ),
        display_name=_html.escape(display_name),
        reset_url=_html.escape(reset_url, quote=True),
    )
    return {"subject": subject, "text": text, "html": html}


def build_invite(inviter_name: str, invite_url: str, note: str | None = None) -> dict:
    subject = f"{inviter_name} invited you to Roundtable"
    note_block_text = f'\nThey added a note: "{note}"\n' if note else ""
    note_block_html = (
        '<p class="note-box" style="margin:0 0 16px; padding:12px 16px; background-color:#14171a; '
        'border-left:3px solid #4a5d7e; border-radius:4px; font-family:Arial,Helvetica,sans-serif; '
        'color:#c2bfb4; font-size:15px; line-height:1.6; font-style:italic;">'
        f"&ldquo;{_html.escape(note)}&rdquo;</p>"
        if note
        else ""
    )
    text = render(
        "invite.txt", inviter_name=inviter_name, invite_url=invite_url, note_block=note_block_text
    )
    html = _wrap(
        "invite.html",
        title=subject,
        preheader=f"{inviter_name} invited you to join Roundtable.",
        footer_note="Roundtable is invitation-only. If you weren't expecting this, you can ignore it.",
        inviter_name=_html.escape(inviter_name),
        invite_url=_html.escape(invite_url, quote=True),
        note_block=note_block_html,
    )
    return {"subject": subject, "text": text, "html": html}


def build_digest(display_name: str, items_text: str, items_html: str, base_url: str) -> dict:
    subject = "Your Roundtable digest"
    text = render("digest.txt", display_name=display_name, items_text=items_text, base_url=base_url)
    html = _wrap(
        "digest.html",
        title=subject,
        preheader="Here's the unread activity waiting for you on Roundtable.",
        footer_note=(
            "You're getting this because the daily digest is on. "
            f'<a class="link" href="{_html.escape(base_url, quote=True)}/settings" style="{_FOOTER_LINK}">'
            "Manage your notifications</a>."
        ),
        display_name=_html.escape(display_name),
        items_html=items_html,  # pre-escaped per-item by the digest builder
        base_url=_html.escape(base_url, quote=True),
    )
    return {"subject": subject, "text": text, "html": html}


def build_smtp_test() -> dict:
    subject = "Roundtable SMTP test"
    body = "This is a test email from Roundtable — your SMTP settings work."
    text = f"{body}\n\n— Roundtable"
    html = _wrap(
        "smtp_test.html",
        title=subject,
        preheader=body,
        footer_note="You received this because someone sent a test from Roundtable's SMTP settings.",
    )
    return {"subject": subject, "text": text, "html": html}
