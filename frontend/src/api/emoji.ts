import { ApiError, api } from "./client";

export interface CustomEmoji {
  id: string;
  shortcode: string;
  name: string;
  url: string;
  animated: boolean;
}

export const emojiApi = {
  list: () => api.get<{ items: CustomEmoji[] }>("/api/emoji"),
  // Multipart upload — bypasses the JSON client so the browser sets the boundary.
  async create(shortcode: string, file: File, name?: string): Promise<CustomEmoji> {
    const form = new FormData();
    form.append("shortcode", shortcode);
    if (name) form.append("name", name);
    form.append("file", file);
    const res = await fetch("/api/emoji", { method: "POST", credentials: "same-origin", body: form });
    const text = await res.text();
    const parsed = text ? JSON.parse(text) : null;
    if (!res.ok) throw new ApiError(res.status, parsed);
    return parsed as CustomEmoji;
  },
  remove: (id: string) => api.delete(`/api/emoji/${id}`),
};
