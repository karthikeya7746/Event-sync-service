import { useEffect, useMemo, useState } from "react";
import type { MeetingListItem } from "../api/types";
import {
  addDays,
  addMonths,
  buildMonthCells,
  buildWeekCells,
  displayStartTime,
  earliestMeetingDate,
  groupMeetingsByDate,
  monthHeading,
  parseYmd,
  startOfMonth,
  startOfWeek,
  weekHeading,
} from "../calendarUtils";
import { CompositionBadge, ErrorMessage, LoadingMessage } from "./common";
import { shortReviewNotes } from "./MeetingTable";

export type CalendarMode = "month" | "week";

interface Props {
  items: MeetingListItem[];
  status: "idle" | "loading" | "success" | "error";
  errorMessage?: string;
  onRetry: () => void;
  onOpen: (id: string) => void;
  /** Preferred initial YYYY-MM-DD (e.g. summary earliest_date). */
  initialDateHint: string | null;
}

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

function resolveAnchor(hint: string | null, items: MeetingListItem[]): Date {
  const fromItems = earliestMeetingDate(items);
  const ymd = fromItems || hint;
  if (ymd) return startOfMonth(parseYmd(ymd));
  return startOfMonth(new Date());
}

function EventChip({ item, onOpen }: { item: MeetingListItem; onOpen: (id: string) => void }) {
  const time = displayStartTime(item.start_time);
  const notes = shortReviewNotes(item);
  const conflictNote = notes.find((n) => n.startsWith("Review") || n.startsWith("Disputed"));
  const title = item.title ?? "Untitled meeting";
  return (
    <button
      type="button"
      className={`calendar-event-chip${item.conflict_count > 0 ? " has-conflict" : ""}`}
      data-meeting-id={item.id}
      onClick={() => onOpen(item.id)}
      aria-label={`Open details for ${title}`}
    >
      {time && <span className="event-time">{time}</span>}
      <strong>{title}</strong>
      <span className="event-meta"><CompositionBadge composition={item.composition} /></span>
      {conflictNote && <span className="calendar-conflict">{conflictNote}</span>}
    </button>
  );
}

export function CalendarView({ items, status, errorMessage, onRetry, onOpen, initialDateHint }: Props) {
  const [mode, setMode] = useState<CalendarMode>("month");
  const [anchor, setAnchor] = useState<Date>(() => resolveAnchor(initialDateHint, items));
  const [periodReady, setPeriodReady] = useState(false);

  useEffect(() => {
    if (status !== "success" || periodReady) return;
    setAnchor(resolveAnchor(initialDateHint, items));
    setPeriodReady(true);
  }, [status, items, initialDateHint, periodReady]);

  const byDate = useMemo(() => groupMeetingsByDate(items), [items]);
  const undatedCount = useMemo(() => items.filter((item) => !item.date).length, [items]);
  const cells = mode === "month" ? buildMonthCells(anchor) : buildWeekCells(anchor);
  const heading = mode === "month" ? monthHeading(anchor) : weekHeading(startOfWeek(anchor));

  const periodMeetingCount = useMemo(() => {
    let count = 0;
    for (const cell of cells) {
      if (mode === "month" && !cell.inMonth) continue;
      count += byDate.get(cell.ymd)?.length ?? 0;
    }
    return count;
  }, [cells, byDate, mode]);

  function goPrevious() {
    setAnchor((current) => (mode === "month" ? addMonths(current, -1) : addDays(current, -7)));
  }
  function goNext() {
    setAnchor((current) => (mode === "month" ? addMonths(current, 1) : addDays(current, 7)));
  }
  function goToFirstMeeting() {
    const ymd = earliestMeetingDate(items) || initialDateHint;
    if (ymd) setAnchor(mode === "month" ? startOfMonth(parseYmd(ymd)) : startOfWeek(parseYmd(ymd)));
  }

  if (status === "loading" || status === "idle") {
    return <LoadingMessage>Loading calendar meetings…</LoadingMessage>;
  }
  if (status === "error") {
    return (
      <ErrorMessage
        title="Calendar meetings could not be loaded"
        message={errorMessage ?? "Unknown error"}
        onRetry={onRetry}
      />
    );
  }
  if (items.length === 0) {
    return (
      <div className="empty">
        <p>No meetings match the current search and filters.</p>
      </div>
    );
  }

  return (
    <div className={`calendar-shell${mode === "week" ? " calendar-week" : ""}`}>
      <div className="calendar-toolbar">
        <div className="calendar-navigation">
          <button type="button" aria-label="Previous period" onClick={goPrevious}>‹</button>
          <button type="button" onClick={goToFirstMeeting}>Today / first meeting</button>
          <button type="button" aria-label="Next period" onClick={goNext}>›</button>
          <h3>{heading}</h3>
        </div>
        <div className="calendar-controls" role="group" aria-label="Calendar period">
          <button type="button" aria-pressed={mode === "month"} onClick={() => setMode("month")}>Month</button>
          <button type="button" aria-pressed={mode === "week"} onClick={() => setMode("week")}>Week</button>
        </div>
      </div>

      <div className="calendar-grid" role="grid" aria-label={`${mode} calendar`}>
        {WEEKDAYS.map((label) => (
          <div key={label} className="calendar-weekday" role="columnheader">{label}</div>
        ))}
        {cells.map((cell) => {
          const dayItems = byDate.get(cell.ymd) ?? [];
          return (
            <div
              key={`${mode}-${cell.ymd}`}
              className={`calendar-day${cell.inMonth ? "" : " outside-month"}`}
              role="gridcell"
              aria-label={cell.ymd}
            >
              <h4>
                <time dateTime={cell.ymd}>{cell.day}</time>
                {dayItems.length > 0 && <span className="day-event-count">{dayItems.length}</span>}
              </h4>
              <div className="calendar-day-events">
                {dayItems.map((item) => (
                  <EventChip key={item.id} item={item} onOpen={onOpen} />
                ))}
              </div>
            </div>
          );
        })}
      </div>

      <p className="calendar-legend">
        {mode === "month"
          ? `Showing ${periodMeetingCount} dated meeting${periodMeetingCount === 1 ? "" : "s"} that fall inside this month. Adjacent-month days are shown for layout and may also list meetings; those are not included in the count.`
          : `Showing ${periodMeetingCount} dated meeting${periodMeetingCount === 1 ? "" : "s"} in this week.`}
        {undatedCount > 0
          ? ` ${undatedCount} meeting${undatedCount === 1 ? "" : "s"} without a date ${undatedCount === 1 ? "is" : "are"} available in Grid view only.`
          : ""}
        {" "}Times are shown only when the source provides them.
      </p>
    </div>
  );
}
