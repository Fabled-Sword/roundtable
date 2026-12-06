"""Edit history: snapshot a content body before an edit overwrites it.

Shared by the edit routes (post / comment / message). The
caller passes the OLD body + the content's author; we keep every prior version
so the edit history is reconstructable."""
from roundtable.models.revision import ContentRevision


async def record_revision(db, target_type: str, target_id, body_json, body_html, author_id) -> None:
    db.add(
        ContentRevision(
            target_type=target_type,
            target_id=target_id,
            body_json=body_json,
            body_html=body_html,
            author_id=author_id,
        )
    )
