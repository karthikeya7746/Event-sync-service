import type { MeetingListItem } from "./api/types";

/** Parse YYYY-MM-DD as a local calendar date (noon avoids DST edge cases). */
export function parseYmd(ymd: string): Date {
  const [y, m, d] = ymd.split("-").map(Number);
  return new Date(y, m - 1, d, 12, 0, 0, 0);
}

export function formatYmd(date: Date): string {
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

export function startOfMonth(date: Date): Date {
  return new Date(date.getFullYear(), date.getMonth(), 1, 12, 0, 0, 0);
}

export function addMonths(date: Date, delta: number): Date {
  return new Date(date.getFullYear(), date.getMonth() + delta, 1, 12, 0, 0, 0);
}

export function addDays(date: Date, delta: number): Date {
  const next = new Date(date);
  next.setDate(next.getDate() + delta);
  return next;
}

/** Week starts on Sunday (common US calendar layout). */
export function startOfWeek(date: Date): Date {
  const start = new Date(date.getFullYear(), date.getMonth(), date.getDate(), 12, 0, 0, 0);
  start.setDate(start.getDate() - start.getDay());
  return start;
}

export function monthHeading(date: Date): string {
  return date.toLocaleString("en-US", { month: "long", year: "numeric" });
}

export function weekHeading(weekStart: Date): string {
  const end = addDays(weekStart, 6);
  const left = weekStart.toLocaleString("en-US", { month: "short", day: "numeric", year: "numeric" });
  const right = end.toLocaleString("en-US", { month: "short", day: "numeric", year: "numeric" });
  return `${left} – ${right}`;
}

export interface CalendarCell {
  ymd: string;
  day: number;
  inMonth: boolean;
}

/** Six-week month grid starting from the Sunday on or before the 1st. */
export function buildMonthCells(anchor: Date): CalendarCell[] {
  const monthStart = startOfMonth(anchor);
  const gridStart = startOfWeek(monthStart);
  const cells: CalendarCell[] = [];
  for (let i = 0; i < 42; i++) {
    const date = addDays(gridStart, i);
    cells.push({
      ymd: formatYmd(date),
      day: date.getDate(),
      inMonth: date.getMonth() === monthStart.getMonth(),
    });
  }
  return cells;
}

export function buildWeekCells(anchor: Date): CalendarCell[] {
  const weekStart = startOfWeek(anchor);
  return Array.from({ length: 7 }, (_, i) => {
    const date = addDays(weekStart, i);
    return { ymd: formatYmd(date), day: date.getDate(), inMonth: true };
  });
}

export function groupMeetingsByDate(items: MeetingListItem[]): Map<string, MeetingListItem[]> {
  const map = new Map<string, MeetingListItem[]>();
  for (const item of items) {
    if (!item.date) continue;
    const list = map.get(item.date) ?? [];
    list.push(item);
    map.set(item.date, list);
  }
  for (const list of map.values()) {
    list.sort((a, b) => (a.start_time ?? "").localeCompare(b.start_time ?? "") || (a.title ?? "").localeCompare(b.title ?? ""));
  }
  return map;
}

/** Earliest YYYY-MM-DD among items, or null when none have a date. */
export function earliestMeetingDate(items: MeetingListItem[]): string | null {
  let earliest: string | null = null;
  for (const item of items) {
    if (!item.date) continue;
    if (earliest === null || item.date < earliest) earliest = item.date;
  }
  return earliest;
}

export function displayStartTime(startTime: string | null): string | null {
  if (!startTime) return null;
  return startTime.length >= 5 ? startTime.slice(0, 5) : startTime;
}
