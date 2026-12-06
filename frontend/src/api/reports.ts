import { api } from "./client";
import type { ContentTargetType } from "./history";

export const REPORT_CATEGORIES = [
  { value: "spam", label: "Spam" },
  { value: "harassment", label: "Harassment" },
  { value: "inappropriate", label: "Inappropriate" },
  { value: "misinformation", label: "Misinformation" },
  { value: "other", label: "Other" },
] as const;

export type ReportCategory = (typeof REPORT_CATEGORIES)[number]["value"];

export interface Report {
  id: string;
  target_type: ContentTargetType;
  target_id: string;
  category: ReportCategory;
  note: string | null;
  status: "open" | "resolved" | "dismissed" | "withdrawn";
  created_at: string;
}

/**
 * What a suspension answers — the report it cites, resolved.
 *
 * Read by three surfaces that would otherwise each invent their own shape: the
 * exile screen (the member reading why), the appeals queue (the reviewer), and
 * the narrow moderation-state endpoint (a moderator checking another
 * moderator's work). Server: content/citation.py.
 *
 * It deliberately carries no reporter. Who flagged you is not part of
 * understanding why you were suspended.
 */
export interface SuspensionCitation {
  report_id: string;
  category: ReportCategory;
  target_type: ContentTargetType;
  target_id: string;
  /** The reported content, or null when it is gone entirely. */
  excerpt: string | null;
  removed: boolean;
  rule: { id: string; title: string } | null;
}

export const reportsApi = {
  create: (
    targetType: ContentTargetType,
    targetId: string,
    category: ReportCategory,
    note?: string,
    ruleId?: string,
  ) =>
    api.post("/api/reports", {
      target_type: targetType,
      target_id: targetId,
      category,
      note: note || undefined,
      rule_id: ruleId || undefined,
    }),

  // The caller's OWN open report on one target, or null. Asked when a menu that
  // can cancel one opens — never carried on every message, because being the
  // reporter of something is a rare state.
  mine: (targetType: ContentTargetType, targetId: string) =>
    api.get<{ report: Report | null }>(
      `/api/reports/mine?target_type=${encodeURIComponent(targetType)}` +
        `&target_id=${encodeURIComponent(targetId)}`,
    ),

  // Take back a report you filed. Refused once a moderator has ruled on it.
  withdraw: (reportId: string) => api.delete<Report>(`/api/reports/${reportId}`),
};
