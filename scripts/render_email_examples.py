#!/usr/bin/env python3
"""Render every transactional email to standalone HTML + TXT files with sample
data — for previewing the design and for submitting samples to an ESP (Mailjet)
for transactional-template approval.

Pure rendering, no DB or network. Run from the repo root:

    PYTHONPATH=src python scripts/render_email_examples.py [output_dir]

Defaults to ./email-examples. Open the .html files in a browser to preview.
"""
import sys
from pathlib import Path

from roundtable.email import render

BASE = "https://roundtable.example.com"

# One representative payload per email type.
SAMPLES = {
    "verify_email": render.build_verify_email(
        "Ada Lovelace", f"{BASE}/verify?token=demo-verify-token-abc123"
    ),
    "password_reset": render.build_password_reset(
        "Ada Lovelace", f"{BASE}/reset?token=demo-reset-token-def456"
    ),
    "invite": render.build_invite(
        "Grace Hopper",
        f"{BASE}/register?invite=demo-invite-token-ghi789",
        note="We'd love to have you in the photography circle — come say hi!",
    ),
    "invite_no_note": render.build_invite(
        "Grace Hopper", f"{BASE}/register?invite=demo-invite-token-ghi789"
    ),
    "digest": render.build_digest(
        "Ada Lovelace",
        items_text=(
            "- Grace Hopper replied to your post: " + BASE + "/posts/1\n"
            "- Alan Turing reacted to your comment: " + BASE + "/posts/2"
        ),
        items_html=(
            render.digest_item_html("Grace Hopper", "replied to your post", f"{BASE}/posts/1")
            + render.digest_item_html("Alan Turing", "reacted to your comment", f"{BASE}/posts/2")
        ),
        base_url=BASE,
    ),
    "smtp_test": render.build_smtp_test(),
}


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("email-examples")
    out.mkdir(parents=True, exist_ok=True)
    for name, msg in SAMPLES.items():
        (out / f"{name}.html").write_text(msg["html"], encoding="utf-8")
        (out / f"{name}.txt").write_text(msg["text"], encoding="utf-8")
        print(f"{name:16}  subject: {msg['subject']}")
    print(f"\nWrote {len(SAMPLES) * 2} files to {out.resolve()}")


if __name__ == "__main__":
    main()
