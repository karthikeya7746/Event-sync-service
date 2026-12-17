import type { MeetingListItem, PageInfo } from "../api/types";
import { displayStartTime } from "../calendarUtils";
import { conflictFieldLabels } from "../format";
import { CompositionBadge, Missing } from "./common";

interface Props {
  items: MeetingListItem[];
  onOpen: (id: string) => void;
}

export function shortReviewNotes(item: MeetingListItem): string[] {
  const notes: string[] = [];
  const logistics = item.conflict_fields.filter((f) => f === "start" || f === "location");
  const otherConflicts = item.conflict_fields.filter((f) => f !== "start" && f !== "location");

  for (const name of logistics) {
    notes.push(`Review: ${conflictFieldLabels([name])[0]}`);
  }
  for (const name of otherConflicts) {
    if (name === "status" && item.status_disputed) notes.push("Disputed status");
    else notes.push(`Review: ${conflictFieldLabels([name])[0]}`);
  }
  if (item.conflict_count > 0 && item.conflict_fields.length === 0) {
    notes.push("Review needed");
  }
  if (item.has_possible_match) notes.push("Possible match");
  if (item.has_possible_duplicate) notes.push("Possible duplicate");
  return notes;
}

function DateBadge({ date }: { date: string | null }) {
  if (!date) {
    return (
      <div className="date-badge date-badge-missing" aria-hidden="true">
        <span className="date-badge-month">Date</span>
        <strong>—</strong>
        <span className="date-badge-weekday">n/a</span>
        <span className="date-badge-year">----</span>
      </div>
    );
  }
  const parsed = new Date(`${date}T12:00:00`);
  const month = parsed.toLocaleString("en-US", { month: "short" });
  const weekday = parsed.toLocaleString("en-US", { weekday: "short" });
  const day = String(parsed.getDate());
  const year = String(parsed.getFullYear());
  return (
    <div className="date-badge" aria-hidden="true">
      <span className="date-badge-month">{month}</span>
      <strong>{day}</strong>
      <span className="date-badge-weekday">{weekday}</span>
      <span className="date-badge-year">{year}</span>
    </div>
  );
}

function ClientLine({ item }: { item: MeetingListItem }) {
  if (!item.client_name && !item.client_company) {
    return <div className="muted"><Missing text="Client not available" /></div>;
  }
  const parts = [item.client_name, item.client_company].filter(Boolean);
  return <div className="muted meeting-row-client">{parts.join(" · ")}</div>;
}

/** Compact Grid list: date/time, title, client, source, short review flags, Review action. */
export function MeetingTable({ items, onOpen }: Props) {
  return (
    <ul className="meeting-grid" aria-label="Meetings list">
      {items.map((item) => {
        const time = displayStartTime(item.start_time);
        const notes = shortReviewNotes(item);
        const title = item.title ?? "Untitled meeting";
        return (
          <li key={item.id} className={`meeting-row${item.conflict_count > 0 ? " meeting-row-conflict" : ""}`}>
            <div className="meeting-row-when">
              <DateBadge date={item.date} />
              <div className="meeting-row-time">
                {time ? <strong>{time}</strong> : <span className="muted">Time unknown</span>}
              </div>
            </div>
            <div className="meeting-row-main">
              <button
                type="button"
                className="link-button meeting-row-title"
                data-meeting-id={item.id}
                onClick={() => onOpen(item.id)}
                aria-label={`Open details for ${title}`}
              >
                {title}
              </button>
              <ClientLine item={item} />
              {notes.length > 0 && (
                <ul className="meeting-row-flags">
                  {notes.map((note) => (
                    <li key={note} className={note.startsWith("Review") || note.startsWith("Disputed") ? "flag-review" : "flag-note"}>
                      {note}
                    </li>
                  ))}
                </ul>
              )}
            </div>
            <div className="meeting-row-meta">
              <CompositionBadge composition={item.composition} />
              <button type="button" className="review-button" onClick={() => onOpen(item.id)}>
                Review
              </button>
            </div>
          </li>
        );
      })}
    </ul>
  );
}

export function Pagination({ info, onPage }: { info: PageInfo; onPage: (page: number) => void }) {
  const { page, total_pages: totalPages, total_items: total, page_size: size } = info;
  const first = total === 0 ? 0 : Math.min((page - 1) * size + 1, total);
  const last = Math.min(page * size, total);
  return (
    <nav className="pagination" aria-label="Meeting list pages">
      <button type="button" onClick={() => onPage(page - 1)} disabled={page <= 1}>Previous</button>
      <span aria-live="polite">
        {total === 0 ? "No meetings" : page > totalPages
          ? `Page ${page} is past the last page (${totalPages})`
          : `Page ${page} of ${totalPages} · meetings ${first}–${last} of ${total}`}
      </span>
      <button type="button" className="btn-primary" onClick={() => onPage(page + 1)} disabled={page >= totalPages}>
        Next
      </button>
    </nav>
  );
}
