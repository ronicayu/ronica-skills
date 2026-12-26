const MIN = 60_000;
const HOUR = 60 * MIN;
const DAY = 24 * HOUR;

const clock = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hour12: false });
const weekday = new Intl.DateTimeFormat("en-GB", { weekday: "short" });
const dayMonth = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short" });

export function parse(iso: string | null | undefined): number | null {
  if (!iso) return null;
  const t = Date.parse(iso);
  return Number.isNaN(t) ? null : t;
}

export function hhmm(iso: string | null | undefined): string {
  const t = parse(iso);
  return t === null ? "" : clock.format(t);
}

export function span(ms: number): string {
  const abs = Math.abs(ms);
  if (abs < MIN) return "1 min";
  if (abs < HOUR) return `${Math.round(abs / MIN)} min`;
  if (abs < DAY) return `${Math.round(abs / HOUR)} h`;
  return `${Math.round(abs / DAY)} d`;
}

export function ago(iso: string | null | undefined, now: number): string {
  const t = parse(iso);
  if (t === null) return "";
  return now - t < 45_000 ? "just now" : `${span(now - t)} ago`;
}

export function sameDay(a: number, b: number): boolean {
  return new Date(a).toDateString() === new Date(b).toDateString();
}

// "Today", "Yesterday", "Wed 24 Dec"
export function dayName(start: number, now: number): string {
  if (sameDay(start, now)) return "Today";
  if (sameDay(start, new Date(now).setHours(0, 0, 0, 0) - HOUR)) return "Yesterday";
  return `${weekday.format(start)} ${dayMonth.format(start)}`;
}

// "today 14:00", "Wed 18:00", "12 Dec 18:00"
export function when(iso: string | null | undefined, now: number): string {
  const t = parse(iso);
  if (t === null) return "";
  if (sameDay(t, now)) return `today ${clock.format(t)}`;
  if (sameDay(t, now - DAY)) return `yesterday ${clock.format(t)}`;
  if (Math.abs(t - now) < 6 * DAY) return `${weekday.format(t)} ${clock.format(t)}`;
  return `${dayMonth.format(t)} ${clock.format(t)}`;
}
