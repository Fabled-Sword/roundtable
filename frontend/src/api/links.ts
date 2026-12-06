import { api } from "./client";

export interface LinkCardData {
  original_url: string;
  cleaned_url: string | null;
  tracking_removed: boolean;
  kind: "link" | "og_link" | "oembed_video";
  provider: string | null;
  embed_html: string | null;
  title: string | null;
  description: string | null;
  site_name: string | null;
  image_url: string | null;
  thumbnail_url: string | null;
  failed: boolean;
}

export function resolveLink(url: string) {
  return api.post<LinkCardData>("/api/links/resolve", { url });
}

export interface EmbedData {
  html: string;
  provider: string | null;
}

// Click-to-load: fetch the sandboxed player markup for an embeddable card.
export function fetchLinkEmbed(url: string) {
  return api.get<EmbedData>(`/api/links/embed?url=${encodeURIComponent(url)}`);
}
