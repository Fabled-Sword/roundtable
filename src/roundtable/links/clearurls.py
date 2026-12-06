from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# Vendored subset of the ClearURLs ruleset (https://github.com/ClearURLs/Rules,
# data/data.min.json). The full ruleset is large and regex-driven; this captures
# the high-value global trackers plus a few provider rules. REFRESH QUARTERLY
# from upstream (spec: vendored + quarterly refresh). Param names compared
# case-insensitively.
GLOBAL_PARAMS = frozenset({
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "utm_id", "utm_name", "utm_cid", "utm_reader", "utm_referrer", "utm_source_platform",
    "fbclid", "gclid", "dclid", "gclsrc", "gbraid", "wbraid", "msclkid",
    "mc_eid", "mc_cid", "igshid", "igsh", "yclid", "_openstat", "wickedid",
    "twclid", "vero_id", "vero_conv", "oly_anon_id", "oly_enc_id", "ref_src",
    "ref_url", "hsa_cam", "hsa_grp", "hsa_ad", "hsa_src", "hsa_tgt", "hsa_kw",
    "hsa_mt", "hsa_net", "hsa_ver", "_hsenc", "_hsmi", "mkt_tok", "ml_subscriber",
    "ml_subscriber_hash", "trk_contact", "trk_msg", "trk_module", "trk_sid",
})
# host substring -> extra params to strip for that provider.
PROVIDER_PARAMS = {
    "amazon.": frozenset({"pd_rd_w", "pf_rd_p", "pf_rd_r", "pd_rd_r", "pd_rd_wg", "pf_rd_s", "pf_rd_t", "pf_rd_i", "_encoding", "psc", "ref", "ref_", "th"}),
    "youtube.": frozenset({"feature", "kw", "si", "pp"}),
    "youtu.be": frozenset({"si"}),
    "twitter.": frozenset({"s", "t", "ref_src", "ref_url"}),
    "x.com": frozenset({"s", "t"}),
    "google.": frozenset({"ved", "ei", "gs_lcp", "sclient", "sourceid", "sca_esv", "uact"}),
    "ebay.": frozenset({"_trkparms", "_trksid", "hash"}),
}


def clean_url(url: str) -> str:
    """Strip known tracking query params. Pure function — no network."""
    parts = urlsplit(url)
    if not parts.query:
        return url
    host = (parts.hostname or "").lower()
    strip = set(GLOBAL_PARAMS)
    for token, params in PROVIDER_PARAMS.items():
        if token in host:
            strip |= params
    kept = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if k.lower() not in strip
    ]
    new_query = urlencode(kept)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, new_query, parts.fragment))
