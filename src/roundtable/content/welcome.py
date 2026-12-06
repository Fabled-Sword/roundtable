"""What this place does with a member's things — and what it does not.

A new member is told all of it, because silence about it has two costs, and
the second is the serious one.

The first is small: several behaviours are surprising enough to read as faults.
A picture takes a moment to appear because it is being re-encoded. A pasted link
comes back shorter than it went in. An embedded video shows a still until it is
clicked.

The second is that somebody who half-notices the protections can conclude they
are protected in ways they are not. Stripping `?si=` off a YouTube link does
nothing at all about *going* to YouTube — Google still gets the request, the IP,
the browser, and the account already signed in there. A disclosure that lists
what we remove without saying where that stops is worse than none, because it
manufactures a confidence the software cannot support.

So this module owns the VERSION, the operator's intro, and — since there are two
clients — the disclosure copy itself. Each client renders it; neither writes it.
Bumping `WELCOME_VERSION` is what shows it to everybody again.
"""
from quart import Blueprint, jsonify

from roundtable.auth.guards import require_auth
from roundtable.auth.sessions import current_user_id
from roundtable.invites.service import get_settings
from roundtable.models import async_session
from roundtable.models.user import User

welcome_bp = Blueprint("welcome", __name__, url_prefix="/api/welcome")

# Bump when the disclosure changes in a way a member who already read it would
# want to know about — a new thing we do to their content, or a change in what
# it does or does not protect. NOT for wording, a typo, or a layout pass:
# resurfacing it for those teaches people to dismiss it unread, which costs the
# one time it actually matters.
#
# The copy this numbers is DISCLOSURE_SECTIONS, below in this file, so the two
# cannot be changed apart. The version is here because the server is what
# decides whether a member is behind, and a client that could answer that about
# itself is a first-run screen that can silently never appear.
#
# What each bump was for, so the next one can be judged against real precedent
# rather than against the paragraph above:
#   2 — admins can see the day a member was last here. This is not a new thing
#       the software does; `last_active_on` has been written on every visit
#       since the streaks work. It earned a bump because the Insights tab turns
#       a column nobody looked at into a screen somebody reads, and a member who
#       read version 1 had no reason to expect that. Capability, not mechanism,
#       is what a disclosure is about.
WELCOME_VERSION = 2


# ---------------------------------------------------------------- the copy

# THE DISCLOSURE ITSELF, and it lives here rather than in a client because there
# are two clients.
#
# A hand-written copy in each client would be two sets of claims about what
# this code does, free to drift apart, and a drifted privacy claim is the exact
# failure this page exists to prevent. It sits beside `WELCOME_VERSION` on
# purpose, so the number and the text it numbers change together.
#
# Every claim is one a file can be pointed at: media/images.py,
# media/transcode.py, media/sandbox.py, media/audio.py, media/files.py,
# links/clearurls.py, links/unwrap.py, links/embed.py.
#
# Plain text only, never markup. Clients render these as text — which is what
# lets the operator's `welcome_intro` be rendered by the same path without
# becoming a hole through which an admin-supplied string could claim something
# the code does not do.

# What a section IS, not how it looks. The clients choose the styling; a server
# that shipped "border-l-warning" would be deciding Android's layout from
# Python. "caveat" is the one that matters — it marks the half of the page that
# takes something back, and neither client may render it as quietly as the rest.
TONE_NEUTRAL = "neutral"
TONE_THESIS = "thesis"
TONE_CAVEAT = "caveat"

DISCLOSURE_TITLE = "What happens to what you post"
DISCLOSURE_LEDE = (
    "A few things here work differently from most places, and one of them is easy to "
    "misread as more protection than it is. This is the whole of it, in plain terms."
)
# Shown under the last section on the permanent page. The first-run takeover
# offers a dismiss instead, so this would be a lie there.
DISCLOSURE_FOOTER = "This page stays here. It is linked from Settings whenever you want to re-read it."

# Every section carries both `paragraphs` and `items`, either of which may be
# empty. One uniform shape means each client writes ONE renderer and a section
# added later needs no client change — which is the only way this stays true of
# both clients at once.
DISCLOSURE_SECTIONS = [
    {
        # The thesis, above everything: the measures below are not a claim to
        # have solved privacy, they are what a small self-hosted instance can
        # actually do. Saying that first is what makes the caveat section read
        # as candour rather than as a retraction of what precedes it.
        "key": "why",
        "heading": "Why any of this",
        "tone": TONE_THESIS,
        "paragraphs": [
            "This community runs on its own server rather than somebody else's. That is the "
            "whole idea, and it buys something real: there is no advertising business here, no "
            "analytics, no third party being paid in your attention or your data. It also "
            "buys nothing automatically — self-hosting moves who holds your things, it does "
            "not encrypt them or make the rest of the internet forget you.",
            "So the honest version is this: none of what follows makes you anonymous, and it "
            "is not trying to. It is a set of specific, deliberate improvements in the places "
            "where this software actually has a say — and a plain account of where its say "
            "runs out.",
        ],
        "items": [],
    },
    {
        "key": "does",
        "heading": "What happens automatically",
        "tone": TONE_NEUTRAL,
        "paragraphs": [],
        "items": [
            {
                "title": "Pictures are rebuilt, not stored",
                "body": 
                    "Every image you post is decoded and re-encoded before anyone sees it. Nothing you upload is "
                    "handed back to the room byte for byte. That is deliberate: a file built to exploit whoever "
                    "opens it does not survive being taken apart and written out again.",
            },
            {
                "title": "Camera data is dropped",
                "body": 
                    "Rebuilding discards what the file arrived with — camera model, settings, timestamps, and the "
                    "GPS coordinates a phone may have written into it.",
            },
            {
                "title": "Animations are converted in a sandbox",
                "body": 
                    "A GIF or animated WebP is converted in a separate, isolated process with a time limit on it. "
                    "That is why an animation shows a spinner for a moment rather than appearing at once — and why, "
                    "if the conversion fails, you get a plain failure you can act on instead of a still picture "
                    "pretending everything worked.",
            },
            {
                "title": "Clips and attachments are checked, not rebuilt",
                "body": 
                    "Audio clips and file attachments are validated and size-limited, and anything runnable is "
                    "refused — but they are stored exactly as you sent them. The rebuilding above applies to "
                    "pictures only.",
            },
            {
                "title": "Tracking parameters are stripped from links",
                "body": 
                    "When you post a link, the parts of it that exist only to identify you — utm_source, fbclid, "
                    "gclid and a set of site-specific ones — are removed before it reaches anybody.",
            },
            {
                "title": "Link previews are fetched by the server, not by you",
                "body": 
                    "When a preview card appears, this server went and got it. Your browser never contacts the "
                    "linked site to build the card, and the preview picture is downloaded, stripped and re-hosted "
                    "here — so opening a conversation full of links does not announce you to any of them.",
            },
            {
                "title": "Embedded players do not load until you click",
                "body": 
                    "A YouTube or Spotify card is a picture and a play button. Nothing from that provider loads "
                    "into the page until you press it.",
            },
        ],
    },
    {
        # The section this page exists for.
        "key": "does_not",
        "heading": "What none of that protects you from",
        "tone": TONE_CAVEAT,
        # Plain words, no markup: serving markup would mean each client parsing
        # it, and "on this server" carries the contrast on its own.
        "paragraphs": [
            "Everything above shapes what happens on this server. Almost none of it changes "
            "what happens when you leave.",
        ],
        "items": [
            {
                "title": "Following a link is still going there",
                "body": 
                    "Stripping utm_source off a YouTube link does not make watching the video private. The moment "
                    "you click, YouTube gets the request: your IP address, your browser, and whatever account you "
                    "are already signed into with them. Cookies they set previously are still in your browser and "
                    "still theirs. A cleaned link carries less attribution — it is not a private one.",
            },
            {
                "title": "Pressing play on an embed loads their player",
                "body": 
                    "That is exactly why it takes a click: the decision is yours. Once you make it, the provider's "
                    "code is running in the frame and can see you much as visiting their site would.",
            },
            {
                "title": "Only the trackers we know about are removed",
                "body": 
                    "The list is a maintained set, not a guarantee, and it is refreshed periodically rather than "
                    "continuously. Something new survives until it is added. Treat the stripping as a courtesy, not "
                    "a shield.",
            },
            {
                "title": "Dropping metadata does not anonymise a photo",
                "body": 
                    "The GPS tag is gone. What is actually visible in the picture is not — a street, a window, a "
                    "face, a screen with your name on it. The file was cleaned; the photograph was not.",
            },
            {
                "title": "Nothing here is end-to-end encrypted",
                "body": 
                    "Messages, pictures and files are stored on this server in a form whoever runs it can read. "
                    "This is a small self-hosted community, not a secure messenger. Post accordingly.",
            },
        ],
    },
    {
        "key": "audience",
        "heading": "Who sees what you do here",
        "tone": TONE_NEUTRAL,
        "paragraphs": [],
        "items": [
            {
                "title": "Whoever is in the room",
                "body": 
                    "A message reaches the people who can read that channel or that conversation, and there is no "
                    "narrower audience than that.",
            },
            {
                "title": "Admins can see that you were here",
                "body": 
                    "Roundtable records the day you last showed up — visiting is enough, you do not have to post — "
                    "and the people running this community can see it, so they can tell whether the place is being "
                    "used and notice when a regular goes quiet. Your reading position in each channel is stored "
                    "too, because that is what the unread markers are made of; what admins see of it is which "
                    "channels are going unread, not a record of what you read or when.",
            },
            {
                "title": "Hiding a photo does not unshare it",
                "body": 
                    "Your profile gallery has its own visibility setting, and it governs the gallery. Marking a "
                    "photo private takes it off your profile; it does not retract it from the channel or the DM "
                    "where you posted it. Nothing can.",
            },
        ],
    },
]


def disclosure() -> dict:
    """The whole page, as data, for whichever client asked."""
    return {
        "title": DISCLOSURE_TITLE,
        "lede": DISCLOSURE_LEDE,
        "footer": DISCLOSURE_FOOTER,
        "sections": DISCLOSURE_SECTIONS,
    }

@welcome_bp.route("", methods=["GET"])
@require_auth
async def read_welcome():
    """The operator's intro, and whether this member is behind on the rest.

    `needs_ack` is the server's answer rather than something the client works
    out from a stored version — a first-run screen that a client could decide
    it had already shown is a first-run screen that silently never appears.
    """
    user_id = current_user_id()
    async with async_session() as db:
        settings = await get_settings(db)
        user = await db.get(User, user_id)
        return jsonify(
            {
                "version": WELCOME_VERSION,
                "needs_ack": bool(user and user.welcome_ack_version < WELCOME_VERSION),
                "intro": settings.welcome_intro,
                # The page itself, so both clients render one text. Sent whole
                # on every read rather than behind an ETag or a version check:
                # it is a few KB read about once per session, and a client that
                # had to decide when its copy was stale is a client that can be
                # wrong about it.
                "disclosure": disclosure(),
            }
        ), 200


@welcome_bp.route("/ack", methods=["POST"])
@require_auth
async def ack_welcome():
    """Record that this member has seen the current disclosure.

    Idempotent, and never moves BACKWARDS: acknowledging an older version — a
    stale tab, a client that has not reloaded since a bump — must not un-see a
    newer one the member has already been shown.
    """
    user_id = current_user_id()
    async with async_session() as db:
        user = await db.get(User, user_id)
        if user is None:
            return jsonify({"error": "not_found"}), 404
        user.welcome_ack_version = max(user.welcome_ack_version, WELCOME_VERSION)
        await db.commit()
        return jsonify({"version": WELCOME_VERSION, "needs_ack": False}), 200
