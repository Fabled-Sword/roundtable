// The when-and-where part of an event form, shared by creating an event and
// editing one. A timed event is entered as a start plus a duration (a preset,
// or hours and minutes); an all-day event as a date and an optional end date.
import { DEFAULT_DURATION_MIN, addMinutesIso, combineToIso, isoToDateInput, timeLabel } from "./eventTime";

export interface EventFormState {
  title: string;
  allDay: boolean;
  startDate: string;
  startTime: string;
  /** Preset minutes as a string, or "custom" to use customH/customM. */
  durationSel: string;
  customH: number;
  customM: number;
  /** All-day only, and optional: the last day of a multi-day event. */
  endDate: string;
  location: string;
  description: string;
}

export function blankEventForm(): EventFormState {
  return {
    title: "",
    allDay: false,
    startDate: "",
    startTime: "",
    durationSel: String(DEFAULT_DURATION_MIN),
    customH: 1,
    customM: 0,
    endDate: "",
    location: "",
    description: "",
  };
}

/** How long a timed event runs, in minutes; never less than one. */
export function formDurationMinutes(form: EventFormState): number {
  return form.durationSel === "custom"
    ? Math.max(1, (form.customH || 0) * 60 + (form.customM || 0))
    : Number(form.durationSel);
}

/** "Ends 9:30 PM", with "(next day)" when the end crosses midnight; empty
 *  until a timed event has both a start date and a start time. */
export function formEndPreview(form: EventFormState): string {
  if (form.allDay || !form.startDate || !form.startTime) return "";
  const startIso = combineToIso(form.startDate, form.startTime);
  const endIso = addMinutesIso(startIso, formDurationMinutes(form));
  const sameDay = isoToDateInput(startIso, false) === isoToDateInput(endIso, false);
  return sameDay ? `Ends ${timeLabel(endIso)}` : `Ends ${timeLabel(endIso)} (next day)`;
}
