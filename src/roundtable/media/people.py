"""Who is in a photo, and who gets to say so.

The audience rule lives next door in `gallery.py` — `can_see_photo` — because a
tag must never widen a photo's reach: you may only say someone is in a picture
they could already see. What's decided *here* is the other half, consent: who
may end an entry, and the fact that ending one is permanent.

"In photos" is **visible to visitors** on a profile and **removable by you**.
That choice puts the entire consent story on the remove, so the remove has to
be real — one action, and no way for whoever added you to put you back.
"""
from sqlalchemy import select

from roundtable.media.gallery import can_see_photo
from roundtable.models.media_asset import MediaAsset
from roundtable.models.photo_person import PhotoPerson
from roundtable.models.user import User
from roundtable.users.loaders import name_match

# Picker result cap, matching the @mention picker's.
PICKER_LIMIT = 10


def may_remove(person_user_id, photo_owner_id, viewer_id, is_moderator: bool = False) -> bool:
    """May this viewer take this person out of this photo?

    Three parties, in order of how load-bearing they are:

    - **the person themselves** — non-negotiable, and the reason the feature is
      allowed to be public at all;
    - **the photo's owner** — it is their picture and their gallery, and someone
      has to be able to clear a wrong or malicious entry off it;
    - **a moderator** — the usual backstop for the case where neither of the
      above will act.

    Notably NOT whoever added the entry: an add is a claim about someone else, so
    the person it names outranks the person who made it. Un-adding your own
    mistake still works — via the photo owner or the person, both of whom can.
    """
    return (
        str(person_user_id) == str(viewer_id)
        or str(photo_owner_id) == str(viewer_id)
        or is_moderator
    )


def is_tombstoned(entry: PhotoPerson | None) -> bool:
    """Has this person already taken themselves out of this photo?

    A row with `removed_at` set is not "no entry" — it is a refusal that
    outlives the entry. Re-adding must fail on it, or "remove" is a suggestion
    and the consent model this feature rests on is fiction.
    """
    return entry is not None and entry.removed_at is not None


def entry_query(asset_id, user_id):
    """The one row, tombstoned or not, for this person in this photo.

    Deliberately does not filter on `removed_at`: a caller checking whether it
    can add someone needs to SEE the tombstone, and a query that hid it would
    report "not in this photo" and let the add through.
    """
    return select(PhotoPerson).where(
        PhotoPerson.media_asset_id == asset_id,
        PhotoPerson.user_id == user_id,
    )


def live_people_query(asset_id):
    """Everyone currently in a photo, oldest entry first."""
    return (
        select(PhotoPerson)
        .where(
            PhotoPerson.media_asset_id == asset_id,
            PhotoPerson.removed_at.is_(None),
        )
        .order_by(PhotoPerson.created_at)
    )


def candidates_query(asset_id, q: str):
    """People this photo can be shown to, minus everyone already answered for.

    **The filtering has to happen here, not in the client.** A picker that
    offered the whole directory and failed on submit would tell the tagger
    exactly who is in a private group — one refusal per name, which is an
    enumeration with extra steps. Offering only valid names means a refusal is
    something the caller has to go out of their way to provoke.

    "Already answered for" spans tombstones on purpose: someone who removed
    themselves must not reappear in the picker, or the feature would keep
    inviting people to re-do something the server will refuse.
    """
    answered = select(PhotoPerson.user_id).where(PhotoPerson.media_asset_id == asset_id)
    query = (
        select(User)
        .select_from(User, MediaAsset)
        .where(
            MediaAsset.id == asset_id,
            can_see_photo(User.id),
            User.id.not_in(answered),
        )
    )
    if q:
        query = query.where(name_match(q))
    return query.order_by(User.display_name).limit(PICKER_LIMIT)


def person_dict(entry: PhotoPerson, user: User | None, photo_owner_id, viewer_id, is_moderator):
    """One entry in "who's in this photo".

    `can_remove` is computed per viewer rather than left to the client to work
    out: the client would need the photo's owner and the viewer's capabilities to
    reach the same answer, and three clients deriving one permission rule is how
    they end up disagreeing about it.
    """
    return {
        "user": user.to_public_dict() if user is not None else None,
        "created_at": entry.created_at.isoformat() if entry.created_at else None,
        "can_remove": may_remove(entry.user_id, photo_owner_id, viewer_id, is_moderator),
    }
