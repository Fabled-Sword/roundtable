"""Shared body-building for chat messages and promotions.

Under `content/` beside the body VALIDATOR it pairs with (bodies.py), not under
`posts/`: a post has no composer of its own — the only thing that creates one
is a promotion — so this module's callers are the chat send path and the
promotion that lifts a stretch of it into the stream.

Resolves the entities a TipTap doc references (valid mention users, uploaded
media, link-unwrap cache rows) and renders safe body_html with that context.
Images and link cards are rendered INTO the html here; there is no separate
media table to materialize.

Callers want three things from it: the html, the mention set (for
notifications), and the referenced assets (so a photo can be filed in its
owner's gallery).
"""
from dataclasses import dataclass, field

from sqlalchemy import select

from roundtable.links.embed import safe_embed_html
from roundtable.models.link_cache import LinkUnwrapCache
from roundtable.chat.forwards import resolve_forwards
from roundtable.models.media_asset import MediaAsset
from roundtable.models.role import Role, UserRole
from roundtable.models.user import User
from roundtable.posts.render import (
    collect_media_and_cards,
    collect_mentions,
    collect_role_mentions,
    render_html,
)


@dataclass
class BuiltBody:
    body_html: str
    mention_users: dict  # {user_id_str: User}
    media_assets: dict  # {media_id_str: MediaAsset}
    # Everyone a `@role` in this body reaches, resolved HERE rather than at
    # delivery. Expanding at build time is what lets every downstream rule stay
    # exactly as it was: `notifiable_members` still intersects this with room
    # membership and each member's notify level, and `notify_many` still drops
    # anyone who blocked the sender. A role mention therefore cannot out-reach a
    # mute or a block, which is what makes it safe without a capability gate.
    role_member_ids: set = field(default_factory=set)

    @property
    def notify_user_ids(self) -> set:
        """Who this body is addressed to, however it named them."""
        return {u.id for u in self.mention_users.values()} | self.role_member_ids


def _as_uuids(values):
    import uuid

    out = []
    for v in values:
        try:
            out.append(uuid.UUID(str(v)))
        except (ValueError, AttributeError, TypeError):
            continue
    return out


async def build_body(db, body_json: dict, *, forwarder_id=None, previous=None) -> BuiltBody:
    """Resolve a document's references and render it to safe HTML.

    `forwarder_id` is who is SENDING this body, and is needed only by forwards:
    the snapshot in a forward card is filled in from the row here, never taken
    from the request, and the sender's own membership is what decides whether
    they may quote it.

    `previous` is the body this one REPLACES, on an edit. It is the only record
    of which quotations the message already had, and passing it is what keeps an
    edit from rewriting them — see chat/forwards.py. Omit it on a send: there is
    nothing to keep, so everything is built from the rows.

    The unfurl backfill re-renders an already-resolved body and passes neither,
    which leaves every forward exactly as it was stored.
    """
    # Before anything else: an unresolved forward has no words yet, and the
    # collectors below should see the finished document.
    await resolve_forwards(db, body_json, forwarder_id, previous)
    mention_ids = collect_mentions(body_json)
    media_and_cards = collect_media_and_cards(body_json)
    media_ids = {str(x["media_id"]) for x in media_and_cards if x["kind"] == "image" and x["media_id"]}
    file_ids = {str(x["media_id"]) for x in media_and_cards if x["kind"] == "file" and x["media_id"]}
    card_urls = [x["url"] for x in media_and_cards if x["kind"] == "card" and x["url"]]

    role_ids = collect_role_mentions(body_json)
    roles_ctx: dict = {}
    role_member_ids: set = set()
    if role_ids:
        # Only MENTIONABLE roles resolve. An unmentionable one renders as plain
        # text and reaches nobody — the same degradation as a deleted role, and
        # deliberately indistinguishable from it: the sender learns their ping
        # didn't land, not which roles an operator has closed off.
        rows = (
            await db.execute(
                select(Role).where(Role.id.in_(_as_uuids(role_ids)), Role.mentionable.is_(True))
            )
        ).scalars().all()
        roles_ctx = {str(r.id): {"name": r.name, "color": r.color} for r in rows}
        if rows:
            role_member_ids = set(
                (
                    await db.execute(
                        select(UserRole.user_id).where(UserRole.role_id.in_([r.id for r in rows]))
                    )
                ).scalars().all()
            )

    mention_users: dict = {}
    if mention_ids:
        rows = (await db.execute(select(User).where(User.id.in_(_as_uuids(mention_ids))))).scalars().all()
        mention_users = {str(u.id): u for u in rows}

    media_assets: dict = {}
    media_ctx: dict = {}
    if media_ids:
        rows = (await db.execute(select(MediaAsset).where(MediaAsset.id.in_(_as_uuids(media_ids))))).scalars().all()
        for a in rows:
            media_assets[str(a.id)] = a
            # TWO renditions, for two different jobs.
            #
            # The transcript draws a picture at a 280dp cap, so it gets a
            # smaller rendition than the 1600px one. The viewer is where full
            # resolution is wanted, and it opens one image at a time.
            #
            # 800 rather than 320 for the inline one: a phone at 3x draws that
            # 280dp cap with ~840 physical pixels, so 320 would arrive visibly
            # soft. 800 is sharp at the cap and roughly a quarter of 1600's
            # bytes — the saving is in not fetching 1600 fifty times down a
            # scroll, not in shaving the last few kilobytes off each one.
            inline = a.renditions.get("800") or a.renditions.get("1600")
            full = a.renditions.get("1600") or inline
            # A rendition map that has neither (an old asset, an odd source)
            # falls back to whatever it does have, so a body never loses its
            # picture over a naming assumption.
            inline = inline or next(iter(a.renditions.values()), None)
            # An animated upload that has not landed yet has NO PICTURE here,
            # deliberately — not the still, not a smaller still, nothing.
            #
            # The still exists on disk from the moment of upload, and shipping it
            # while the animation was queued or after it had failed was the
            # obvious thing to do: the member is not blocked, they get their
            # photograph. It is also the wrong thing: a still from a failed
            # transcode implies that something went right, which confuses. A
            # picture on screen IS the report that the upload worked.
            #
            # So the body carries the STATE instead, and the renderer draws a
            # spinner or a failure in the space the picture will or will not
            # occupy. `transcode` and `src` are mutually exclusive for this
            # reason; the renderer keys off which one it was given.
            if a.animated and a.transcode_state in ("pending", "failed"):
                media_ctx[str(a.id)] = {
                    "transcode": a.transcode_state,
                    # So the placeholder can hold the shape the picture would
                    # have had. Without it the message reflows when the
                    # transcode lands, which reads as the client glitching.
                    "width": a.width,
                    "height": a.height,
                }
                continue
            if inline:
                entry = {
                    "src": f"/media/{inline}",
                    "full": f"/media/{full or inline}",
                }
                # A THIRD rendition, for a third job: the one that moves.
                #
                # Read at render time rather than assumed, and re-read when the
                # transcode finishes (media/transcode.py re-renders the bodies
                # that already mention this asset). That is what keeps "does it
                # animate" from depending on how fast the member typed.
                #
                # An asset only reaches here `ready` (or not animated at all),
                # so a missing file is the one remaining case — an old row, a
                # reaped rendition. It renders as an ordinary still rather than
                # advertising a play control that would 404.
                if a.animated:
                    moving = a.renditions.get("animated")
                    if moving:
                        entry["animated"] = f"/media/{moving}"
                media_ctx[str(a.id)] = entry

    # Attachments. Loaded from the row rather than trusted from the document:
    # the name and size shown are the ones we stored, so a body cannot claim a
    # 3KB text file is a 2GB archive (or borrow another member's file id — an
    # id that isn't a file simply doesn't render).
    files_ctx: dict = {}
    if file_ids:
        rows = (
            await db.execute(select(MediaAsset).where(MediaAsset.id.in_(_as_uuids(file_ids))))
        ).scalars().all()
        for a in rows:
            if a.kind != "file":
                continue
            media_assets[str(a.id)] = a
            files_ctx[str(a.id)] = {
                "id": str(a.id),
                "filename": a.filename or "file",
                "byte_size": a.byte_size,
            }

    cards_ctx: dict = {}
    if card_urls:
        rows = (await db.execute(select(LinkUnwrapCache).where(LinkUnwrapCache.original_url.in_(card_urls)))).scalars().all()
        for c in rows:
            cards_ctx[c.original_url] = {
                "cleaned_url": c.cleaned_url,
                "title": c.og_title,
                "description": c.og_description,
                "thumbnail_url": f"/media/{c.thumbnail_path}" if c.thumbnail_path else None,
                # A cached oEmbed iframe gets a click-to-load play overlay ONLY if
                # its host is on the player allowlist — i.e. the embed endpoint would
                # actually return a sandboxed player. Sites whose oEmbed html points
                # off-allowlist (Pinterest → assets.pinterest.com, script-based embeds)
                # have embed_html but no playable host, so they stay clickable cards
                # rather than a dead play button that 404s and swallows the link.
                "embeddable": safe_embed_html(c.embed_html) is not None,
                # Source image size → hero (big image) vs compact (side thumb) layout.
                "image_width": c.og_image_width,
                "image_height": c.og_image_height,
            }

    body_html = render_html(
        body_json,
        mentions={k: {"handle": u.handle} for k, u in mention_users.items()},
        media=media_ctx,
        cards=cards_ctx,
        files=files_ctx,
        roles=roles_ctx,
    )
    return BuiltBody(body_html, mention_users, media_assets, role_member_ids)
