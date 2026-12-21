/**
 * Dates and times, always shown in the app's timezone (the server's APP_TIMEZONE,
 * default America/New_York) rather than the device's, so a laptop, a phone, or a
 * device abroad all show the same days.
 *
 * - Datetimes from the API are UTC ("...Z"); they're converted for display only.
 * - Date-only values (date_applied, "2026-11-24") are calendar days already and are
 *   never shifted.
 */

let appTimeZone = "America/New_York";

export function setAppTimeZone(tz: string) {
  try {
    new Intl.DateTimeFormat(undefined, { timeZone: tz });
    appTimeZone = tz;
  } catch {
    /* unknown zone: keep the default */
  }
}

export function getAppTimeZone() {
  return appTimeZone;
}

/** Parse an API datetime. Older values without a zone suffix are UTC. */
export function parseUTC(iso: string): Date {
  return new Date(/[zZ]$|[+-]\d\d:\d\d$/.test(iso) ? iso : iso + "Z");
}

/** "Nov 24" */
export function fmtDay(iso: string): string {
  return parseUTC(iso).toLocaleDateString(undefined, { month: "short", day: "numeric", timeZone: appTimeZone });
}

/** "Nov 24, 9:55 PM EST" */
export function fmtDateTime(iso: string): string {
  return parseUTC(iso).toLocaleString(undefined, {
    month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZoneName: "short", timeZone: appTimeZone,
  });
}

/**
 * Compact age: "just now", "45m", "3h" under a day, then "2d".
 * Durations don't depend on timezone, so this is the same on every device.
 */
export function age(iso: string, now: number = Date.now()): string {
  const mins = Math.max(0, Math.floor((now - parseUTC(iso).getTime()) / 60000));
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m`;
  if (mins < 24 * 60) return `${Math.floor(mins / 60)}h`;
  return `${Math.floor(mins / (24 * 60))}d`;
}

/** "3h ago" under a day, otherwise the date ("Nov 24"). For when something happened. */
export function whenShort(iso: string, now: number = Date.now()): string {
  const a = age(iso, now);
  if (a === "just now") return a;
  return a.endsWith("d") ? fmtDay(iso) : `${a} ago`;
}

/**
 * Time until a deadline: "in 45m", "in 5h", "in 3d", or "2h overdue" / "3d overdue".
 * Whole-day deadlines on today's date read "today".
 */
export function untilLabel(iso: string, hasTime: boolean, now: number = Date.now()): string {
  const ms = parseUTC(iso).getTime() - now;
  if (!hasTime && localDateOf(iso) === todayISO(new Date(now))) return ms >= 0 ? "today" : "overdue";
  const mins = Math.floor(Math.abs(ms) / 60000);
  const span = mins < 60 ? `${Math.max(mins, 1)}m` : mins < 24 * 60 ? `${Math.floor(mins / 60)}h` : `${Math.floor(mins / (24 * 60))}d`;
  return ms >= 0 ? `in ${span}` : `${span} overdue`;
}

/** The calendar day (app timezone) a UTC datetime falls on, as YYYY-MM-DD. */
export function localDateOf(iso: string): string {
  return parseUTC(iso).toLocaleDateString("en-CA", { timeZone: appTimeZone });
}

/** "Sun, Jan 11 · 11:59 PM CST" with a time, "Sun, Jan 11" for a whole day. */
export function fmtDue(iso: string, hasTime: boolean): string {
  const d = parseUTC(iso);
  const day = d.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric", timeZone: appTimeZone });
  if (!hasTime) return day;
  const t = d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit", timeZoneName: "short", timeZone: appTimeZone });
  return `${day} · ${t}`;
}

/** Today's calendar date in the app timezone, as YYYY-MM-DD. */
export function todayISO(now: Date = new Date()): string {
  // en-CA formats as YYYY-MM-DD.
  return now.toLocaleDateString("en-CA", { timeZone: appTimeZone });
}

/** Day of week in the app timezone: 0 = Sunday … 6 = Saturday. */
export function weekdayToday(now: Date = new Date()): number {
  const name = now.toLocaleDateString("en-US", { weekday: "short", timeZone: appTimeZone });
  return ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].indexOf(name);
}

/** Short zone label for the current date, e.g. "EST" or "EDT". */
export function zoneLabel(now: Date = new Date()): string {
  const part = new Intl.DateTimeFormat("en-US", { timeZone: appTimeZone, timeZoneName: "short" })
    .formatToParts(now).find((p) => p.type === "timeZoneName");
  return part?.value ?? appTimeZone;
}
