import type { MeetingFilters } from "../api/query";
import type { SummaryResponse } from "../api/types";
import type { ResourceState } from "../hooks/useApiResource";
import { ErrorMessage, LoadingMessage } from "./common";

interface Card {
  label: string;
  value: number;
  detail?: string;
  action: string; // accessible description of what clicking does
  onClick: () => void;
}

interface Props {
  state: ResourceState<SummaryResponse>;
  onRetry: () => void;
  onFilter: (filters: Partial<MeetingFilters>) => void;
  onShowIssues: () => void;
}

function CardIcon() {
  return (
    <svg className="ui-icon" viewBox="0 0 24 24" aria-hidden="true" fill="none"
      stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
      <path d="M4 19V5M4 19h16M8 15v-4M12 15V8M16 15v-6" />
    </svg>
  );
}

/** Global statistics from GET /api/summary. They never change when the list is filtered. */
export function SummaryCards({ state, onRetry, onFilter, onShowIssues }: Props) {
  if (state.status === "loading" || state.status === "idle") {
    return <LoadingMessage>Loading summary statistics…</LoadingMessage>;
  }
  if (state.status === "error") {
    // Never show zeros in place of numbers we could not load.
    return <ErrorMessage title="Summary statistics are unavailable" message={state.message} onRetry={onRetry} />;
  }
  const s = state.data;
  const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

  const cards: Card[] = [
    { label: "Unified meetings", value: s.meetings.total,
      detail: `from ${plural(s.records.total, "source record")}`,
      action: "Show all meetings", onClick: () => onFilter({}) },
    { label: "Matched (CRM + Calendar)", value: s.meetings.matched,
      action: "Show matched meetings", onClick: () => onFilter({ composition: "matched" }) },
    { label: "CRM only", value: s.meetings.crm_only,
      action: "Show CRM-only meetings", onClick: () => onFilter({ composition: "crm_only" }) },
    { label: "Calendar only", value: s.meetings.calendar_only,
      action: "Show Calendar-only meetings", onClick: () => onFilter({ composition: "calendar_only" }) },
    { label: "Meetings with conflicts", value: s.meetings.with_conflicts,
      detail: `${plural(s.field_findings.conflicts, "field conflict")} need review`,
      action: "Show meetings with conflicts", onClick: () => onFilter({ has_conflicts: "true" }) },
    { label: "Disputed cancellations", value: s.meetings.disputed_cancellations,
      action: "Show meetings with a disputed status", onClick: () => onFilter({ status: "disputed" }) },
    { label: "Possible-match relationships", value: s.relationships.possible_matches,
      detail: `${plural(s.meetings.with_possible_match, "meeting")} involved · not merged`,
      action: "Show meetings with a possible match", onClick: () => onFilter({ has_possible_match: "true" }) },
    { label: "Possible-duplicate relationships", value: s.relationships.duplicates,
      detail: `${plural(s.meetings.with_possible_duplicate, "meeting")} involved · not merged`,
      action: "Show meetings with a possible duplicate", onClick: () => onFilter({ has_duplicate: "true" }) },
    { label: "Data-quality issues", value: s.issues.data_quality_warnings + s.issues.processing_errors,
      detail: `${plural(s.issues.data_quality_warnings, "warning")} · ${plural(s.issues.processing_errors, "error")}`,
      action: "Open data-quality diagnostics", onClick: onShowIssues },
  ];

  return (
    <section aria-labelledby="summary-heading" className="summary">
      <h2 id="summary-heading" className="visually-hidden">Summary statistics</h2>
      <ul className="summary-cards">
        {cards.map((card) => (
          <li key={card.label}>
            <button type="button" className="summary-card" onClick={card.onClick}
              aria-label={`${card.label}: ${card.value}. ${card.action}.`}>
              <span className="summary-card-top">
                <span className="summary-icon-wrap"><CardIcon /></span>
                <span className="summary-value">{card.value}</span>
              </span>
              <span className="summary-label">{card.label}</span>
              {card.detail && <span className="summary-detail">{card.detail}</span>}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
