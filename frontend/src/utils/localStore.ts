/**
 * localStorage that never throws.
 *
 * Four places had grown their own `try { localStorage… } catch {}` around a
 * JSON round-trip — the theme choice, dismissed bursts, quick-reaction habits,
 * and now unsent drafts. They agree on the important part: *storage failing is
 * never worth telling anyone about*. Private modes throw on access, quotas
 * throw on write, and every one of these is a convenience whose worst failure
 * is that a preference doesn't outlive the session.
 *
 * What belongs here: personal, per-device state with no server meaning. Anything
 * an operator tunes belongs in site_settings and the admin UI; any
 * user data that must survive a new laptop belongs in the database.
 */

/** Parsed JSON at `key`, or `fallback` when it's missing, corrupt, or unreadable. */
export function readJson<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key);
    return raw === null ? fallback : (JSON.parse(raw) as T);
  } catch {
    return fallback;
  }
}

export function writeJson(key: string, value: unknown): void {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // See the module note: a failed write is a preference that doesn't persist.
  }
}

export function writeText(key: string, value: string): void {
  try {
    localStorage.setItem(key, value);
  } catch {
    // As above.
  }
}

export function removeKey(key: string): void {
  try {
    localStorage.removeItem(key);
  } catch {
    // As above.
  }
}

/** Every stored key under `prefix` — for sweeping a family of them. */
export function keysWithPrefix(prefix: string): string[] {
  try {
    const out: string[] = [];
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i);
      if (key?.startsWith(prefix)) out.push(key);
    }
    return out;
  } catch {
    return [];
  }
}
