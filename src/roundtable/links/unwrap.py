import asyncio
import json

import httpx

from roundtable.links.clearurls import clean_url
from roundtable.links.parser import MetaParser
from roundtable.links.ssrf import safe_fetch
from roundtable.media.images import process_thumbnail


# Anti-bot interstitials ("Just a moment…", Reddit's "please wait for verification",
# Cloudflare's "Attention Required") hand us a junk title and no real preview.
# Detect the common ones so we degrade to a clean domain-only card instead of
# baking the wall text into the post.
_INTERSTITIAL_MARKERS = (
    "just a moment",
    "please wait for verification",
    "attention required",
    "verifying you are human",
    "enable javascript and cookies to continue",
    "checking your browser",
)


def _is_interstitial(*texts: str | None) -> bool:
    blob = " ".join(t for t in texts if t).lower()
    return any(marker in blob for marker in _INTERSTITIAL_MARKERS)


def _empty_result(cleaned_url: str) -> dict:
    return {
        "cleaned_url": cleaned_url,
        "oembed_provider": None,
        "embed_html": None,
        "og_title": None,
        "og_description": None,
        "og_image_url": None,
        "og_site_name": None,
        "thumbnail_path": None,
        "og_image_width": None,
        "og_image_height": None,
    }


async def unwrap_url(url: str, media_root: str) -> dict:
    """Resolve a pasted URL into an OG/oEmbed card. SSRF-safe throughout.

    Raises UnsafeURLError / httpx errors on hard failures; the caller caches
    those as a short-lived failure row. Thumbnail and oEmbed sub-fetches are
    best-effort and never fail the whole unwrap.
    """
    loop = asyncio.get_event_loop()
    cleaned_input = clean_url(url)
    final_url, body, content_type = await safe_fetch(cleaned_input)
    # Clean the final landing URL too — redirects often re-add trackers.
    result = _empty_result(clean_url(final_url))

    if "html" not in content_type and "xml" not in content_type:
        # Direct image/pdf/etc. — no markup to parse; minimal card.
        return result

    parser = MetaParser()
    parser.feed(body.decode(errors="replace"))
    meta = parser.meta

    result["og_title"] = meta.get("og:title") or parser.title
    result["og_description"] = meta.get("og:description") or meta.get("description")
    result["og_site_name"] = meta.get("og:site_name")

    # Bot-wall page → drop the junk metadata (and skip its junk image/oembed) so
    # the card degrades to a clean domain-only link rather than showing the wall.
    if _is_interstitial(result["og_title"], result["og_description"]):
        result["og_title"] = None
        result["og_description"] = None
        result["og_site_name"] = None
        return result

    og_image = meta.get("og:image") or meta.get("og:image:url") or meta.get("twitter:image")
    if og_image:
        image_abs = str(httpx.URL(final_url).join(og_image))
        result["og_image_url"] = image_abs
        try:
            _, img_bytes, _ = await safe_fetch(image_abs)
            thumb_path, src_w, src_h = await loop.run_in_executor(
                None, process_thumbnail, img_bytes, media_root
            )
            result["thumbnail_path"] = thumb_path
            result["og_image_width"] = src_w
            result["og_image_height"] = src_h
        except Exception:
            # Thumbnail is a nicety — a broken/blocked image must not sink the card.
            pass

    if parser.oembed_href:
        oembed_abs = str(httpx.URL(final_url).join(parser.oembed_href))
        try:
            _, oe_bytes, oe_ct = await safe_fetch(oembed_abs)
            if "json" in oe_ct:
                data = json.loads(oe_bytes)
                if isinstance(data, dict) and data.get("html"):
                    result["embed_html"] = data["html"]
                    result["oembed_provider"] = data.get("provider_name")
        except Exception:
            pass

    return result
