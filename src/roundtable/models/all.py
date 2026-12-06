"""Imports every model module so the table set is registered on ``Base.metadata``.

This is the single source of truth for "which model modules exist". Alembic's
``env.py`` imports it (for autogenerate / migration metadata) and a unit test
imports it (so a model module that's deleted-but-still-referenced fails CI
instead of only blowing up at container launch). Keep these in sync with the
modules under ``roundtable/models/``.
"""

import roundtable.models.user  # noqa: F401
import roundtable.models.external_identity  # noqa: F401
import roundtable.models.auth_provider  # noqa: F401
import roundtable.models.patreon  # noqa: F401
import roundtable.models.rate_limit  # noqa: F401
import roundtable.models.link_cache  # noqa: F401
import roundtable.models.post  # noqa: F401
import roundtable.models.reaction  # noqa: F401
import roundtable.models.mention  # noqa: F401
import roundtable.models.notification  # noqa: F401
import roundtable.models.push_subscription  # noqa: F401
import roundtable.models.user_session  # noqa: F401
import roundtable.models.media_asset  # noqa: F401
import roundtable.models.photo_person  # noqa: F401
import roundtable.models.announcement  # noqa: F401
import roundtable.models.chat  # noqa: F401
import roundtable.models.chat_burst  # noqa: F401
import roundtable.models.vapid  # noqa: F401
import roundtable.models.site_settings  # noqa: F401
import roundtable.models.invite  # noqa: F401
import roundtable.models.custom_emoji  # noqa: F401
import roundtable.models.role  # noqa: F401
import roundtable.models.revision  # noqa: F401
import roundtable.models.report  # noqa: F401
import roundtable.models.appeal  # noqa: F401
import roundtable.models.community_rule  # noqa: F401
import roundtable.models.member_stats  # noqa: F401
import roundtable.models.content_score  # noqa: F401
import roundtable.models.job  # noqa: F401
import roundtable.models.log_record  # noqa: F401
import roundtable.models.badge  # noqa: F401
import roundtable.models.block  # noqa: F401
import roundtable.models.user_badge  # noqa: F401
import roundtable.models.handle_change_request  # noqa: F401
import roundtable.models.group  # noqa: F401
import roundtable.models.poll  # noqa: F401
import roundtable.models.post_promotion  # noqa: F401
import roundtable.models.post_highlight  # noqa: F401
import roundtable.models.group_offer  # noqa: F401
import roundtable.models.event  # noqa: F401
import roundtable.models.tag  # noqa: F401
import roundtable.models.soundboard  # noqa: F401
import roundtable.models.scheduled_run  # noqa: F401
