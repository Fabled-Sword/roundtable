export interface ApiResponse<T> {
  data: T;
  status: number;
}

export class ApiError extends Error {
  constructor(public status: number, public body: unknown) {
    super(`API error ${status}`);
  }
}

async function request<T>(method: string, url: string, body?: unknown): Promise<ApiResponse<T>> {
  const init: RequestInit = {
    method,
    headers: { "Content-Type": "application/json" },
    // same-origin so the session cookie rides along on API calls but never leaks cross-site.
    credentials: "same-origin",
  };
  if (body !== undefined) init.body = JSON.stringify(body);
  const response = await fetch(url, init);
  const text = await response.text();
  const parsed = text ? JSON.parse(text) : null;
  if (!response.ok) {
    throw new ApiError(response.status, parsed);
  }
  return { data: parsed as T, status: response.status };
}

/**
 * The server's own words for a refusal, when it sent any.
 *
 * `ApiError.body` is deliberately `unknown` — the client doesn't know what any
 * given endpoint returns — so reading a message out of it needs narrowing, and
 * half a dozen views each wrote their own `(e.body as { error: unknown }).error`
 * cast to do it. This is that, once, and it reads both shapes the server uses:
 * `detail` for a sentence written for a person, `error` for a code.
 *
 * Prefer showing this over inventing wording locally: when the server refuses,
 * its reason is the rule that actually applied.
 */
export function apiDetail(err: unknown): string | null {
  const body = err instanceof ApiError ? err.body : null;
  if (!body || typeof body !== "object") return null;
  const record = body as Record<string, unknown>;
  const message = record.detail ?? record.error;
  return typeof message === "string" && message ? message : null;
}

/** An API error as a sentence to put in front of somebody.
 *
 * [apiDetail] is the primitive — it answers "did the server say anything?" and
 * null means it did not. This is the answer a VIEW wants: always a string, and
 * the server's `not_a_member` shaped into `not a member`, which is as far as
 * the underscores can be taken without a phrasebook.
 *
 * Was a private `describe()` copied into AdminView and InvitesView, each
 * reading `error` and ignoring `detail` — so a server that sent prose had it
 * dropped in favour of nothing. Going through apiDetail is what fixes that.
 */
export function apiMessage(err: unknown, fallback = "Something went wrong."): string {
  const detail = apiDetail(err);
  return detail ? detail.replace(/_/g, " ") : fallback;
}

/** Append a pagination cursor to a URL that may already carry a query string.
 *
 * Cursor paging is one idea, so it gets one implementation: this was duplicated
 * byte-for-byte in the chat and posts clients, which is two places for the
 * `?`-vs-`&` decision to be got right.
 */
export function withCursor(base: string, cursor?: string): string {
  if (!cursor) return base;
  const sep = base.includes("?") ? "&" : "?";
  return `${base}${sep}cursor=${encodeURIComponent(cursor)}`;
}

export const api = {
  get: <T>(url: string) => request<T>("GET", url),
  post: <T>(url: string, body?: unknown) => request<T>("POST", url, body),
  put: <T>(url: string, body?: unknown) => request<T>("PUT", url, body),
  patch: <T>(url: string, body?: unknown) => request<T>("PATCH", url, body),
  delete: <T>(url: string) => request<T>("DELETE", url),
};
