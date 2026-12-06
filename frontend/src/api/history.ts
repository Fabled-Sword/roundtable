import { api } from "./client";
import type { Author } from "./posts";

export type ContentTargetType = "post" | "message";

export interface ContentVersion {
  body_html: string;
  at: string | null;
  author: Author | null;
  current: boolean;
}

export const historyApi = {
  get: (targetType: ContentTargetType, targetId: string) =>
    api.get<{ items: ContentVersion[] }>(`/api/history/${targetType}/${targetId}`),
  restore: (targetType: ContentTargetType, targetId: string) =>
    api.post(`/api/restore/${targetType}/${targetId}`),
};
