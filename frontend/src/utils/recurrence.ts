// Client-side mirror of the backend recurrence subset: a small
// RepeatSpec the compose UI binds to, plus conversions to/from the stored RRULE
// string and the API's repeat_* payload fields.

export type Freq = "" | "DAILY" | "WEEKLY" | "MONTHLY" | "YEARLY";

export interface RepeatSpec {
  freq: Freq;
  interval: number;
  end: "never" | "until" | "count";
  until: string; // YYYY-MM-DD (date input); empty when unused
  count: number;
}

export function emptyRepeat(): RepeatSpec {
  return { freq: "", interval: 1, end: "never", until: "", count: 10 };
}

// RepeatSpec → the repeat_* fields the events API expects.
export function repeatPayload(r: RepeatSpec): Record<string, unknown> {
  if (!r.freq) return { repeat_freq: null };
  const p: Record<string, unknown> = {
    repeat_freq: r.freq,
    repeat_interval: Math.max(1, Math.floor(r.interval || 1)),
  };
  if (r.end === "until" && r.until) {
    // Inclusive through the end of the chosen day.
    p.repeat_until = new Date(`${r.until}T23:59:59`).toISOString();
  } else if (r.end === "count" && r.count > 0) {
    p.repeat_count = Math.floor(r.count);
  }
  return p;
}

// Stored RRULE string → RepeatSpec, for populating the edit form.
export function parseRepeat(text: string | null): RepeatSpec {
  const spec = emptyRepeat();
  if (!text) return spec;
  const m = /RRULE:([^\r\n]+)/i.exec(text);
  if (!m) return spec;
  const f: Record<string, string> = {};
  for (const part of m[1].split(";")) {
    const [k, v] = part.split("=");
    if (k) f[k.trim().toUpperCase()] = (v || "").trim();
  }
  const freq = (f.FREQ || "").toUpperCase();
  if (!["DAILY", "WEEKLY", "MONTHLY", "YEARLY"].includes(freq)) return spec;
  spec.freq = freq as Freq;
  spec.interval = Number(f.INTERVAL) || 1;
  if (f.UNTIL) {
    spec.end = "until";
    spec.until = `${f.UNTIL.slice(0, 4)}-${f.UNTIL.slice(4, 6)}-${f.UNTIL.slice(6, 8)}`;
  } else if (f.COUNT) {
    spec.end = "count";
    spec.count = Number(f.COUNT) || 10;
  }
  return spec;
}

// Route link to an event, carrying the occurrence date when it's one instance
// of a recurring series so the detail view can scope to that date.
export function eventLink(e: { id: string; occurrence_start: string | null }): string {
  return e.occurrence_start
    ? `/events/${e.id}?occ=${encodeURIComponent(e.occurrence_start)}`
    : `/events/${e.id}`;
}
