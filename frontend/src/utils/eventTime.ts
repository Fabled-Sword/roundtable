// Date/time helpers for the calendar: bridging split date + time form inputs to
// stored ISO, plus display formatting.
const pad = (n: number) => String(n).padStart(2, "0");

// ── Split date/time model (separate date + time inputs) ──────────────────────
//
// Timed events are stored as an absolute instant: the local wall-clock the user
// typed is interpreted in their own timezone and converted to UTC. All-day
// events are stored as UTC midnight of the date, so they denote a timezone-free
// calendar date — read back via UTC parts they never shift across the day line
// (the bug with a single datetime-local + toISOString()).

// Combine local date (YYYY-MM-DD) + time (HH:mm) into a UTC instant ISO. Timed.
export function combineToIso(date: string, time: string): string {
  return date && time ? new Date(`${date}T${time}`).toISOString() : "";
}

// A bare date → UTC midnight ISO. All-day.
export function dateToUtcIso(date: string): string {
  return date ? `${date}T00:00:00.000Z` : "";
}

export function addMinutesIso(iso: string, minutes: number): string {
  return new Date(new Date(iso).getTime() + minutes * 60000).toISOString();
}

// Split an instant back into a <input type="date"> value. All-day reads UTC
// parts (the date is timezone-free); timed reads local parts.
export function isoToDateInput(iso: string | null, allDay: boolean): string {
  if (!iso) return "";
  const d = new Date(iso);
  return allDay
    ? `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`
    : `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

// Local HH:mm for a timed instant's <input type="time">.
export function isoToTimeInput(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  return `${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

// Day key (YYYY-MM-DD) for bucketing, all-day-aware: all-day uses its UTC date
// so it lands on the intended calendar day in any viewer timezone.
export function eventDayKey(iso: string, allDay: boolean): string {
  const d = new Date(iso);
  return allDay
    ? `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`
    : dayKeyOf(d);
}

// "Mon, Jun 24" group heading, all-day-aware.
export function eventDayLabel(iso: string, allDay: boolean): string {
  return new Date(iso).toLocaleDateString(undefined, {
    weekday: "short",
    month: "short",
    day: "numeric",
    ...(allDay ? { timeZone: "UTC" } : {}),
  });
}

// "Monday, June 24" full heading, all-day-aware.
export function eventFullDayLabel(iso: string, allDay: boolean): string {
  return new Date(iso).toLocaleDateString(undefined, {
    weekday: "long",
    month: "long",
    day: "numeric",
    ...(allDay ? { timeZone: "UTC" } : {}),
  });
}

// Duration choices for timed events; end = start + minutes. "Custom" reveals an
// h:m entry in the form.
export const DURATION_PRESETS: { label: string; minutes: number }[] = [
  { label: "15 min", minutes: 15 },
  { label: "30 min", minutes: 30 },
  { label: "45 min", minutes: 45 },
  { label: "1 hour", minutes: 60 },
  { label: "1.5 hours", minutes: 90 },
  { label: "2 hours", minutes: 120 },
  { label: "3 hours", minutes: 180 },
  { label: "4 hours", minutes: 240 },
];
export const DEFAULT_DURATION_MIN = 60;

export function timeLabel(iso: string): string {
  return new Date(iso).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

// ── Month-grid math ────────────────────────────────────────────────────────

export const WEEKDAY_LABELS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

// "June 2026" style heading for a given year + 0-based month.
export function monthLabel(year: number, month: number): string {
  return new Date(year, month, 1).toLocaleDateString(undefined, { month: "long", year: "numeric" });
}

// Local-day key (YYYY-MM-DD) used to bucket events into calendar cells.
export function dayKeyOf(d: Date): string {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

// 42 days (6 weeks × 7, weeks starting Sunday) covering the month plus its
// leading/trailing days. Date normalizes the out-of-range day arithmetic.
export function monthGridDays(year: number, month: number): Date[] {
  const lead = new Date(year, month, 1).getDay(); // weekday of the 1st (0 = Sun)
  return Array.from({ length: 42 }, (_, i) => new Date(year, month, 1 - lead + i));
}

// ISO from/to bounds spanning the whole visible grid, so adjacent-month days
// shown in the grid still get their events fetched.
export function gridRange(year: number, month: number): { from: string; to: string } {
  const days = monthGridDays(year, month);
  const start = days[0];
  const end = days[days.length - 1];
  return {
    from: new Date(start.getFullYear(), start.getMonth(), start.getDate(), 0, 0, 0).toISOString(),
    to: new Date(end.getFullYear(), end.getMonth(), end.getDate(), 23, 59, 59).toISOString(),
  };
}

// Long "Monday, June 24" heading for a selected day's event list.
export function fullDayLabel(d: Date): string {
  return d.toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
}
