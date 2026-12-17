import type { ClassificationValue, Composition } from "./types";

// Values accepted by GET /api/meetings (see backend app/api/queries.py).
export type StatusFilter =
  | "scheduled" | "confirmed" | "tentative" | "cancelled" | "completed" | "disputed" | "unknown";
export type ConfidenceFilter = "high" | "medium" | "none";
export type SortOrder = "start" | "-start" | "title";
/** "" = any, "true" = only meetings with the flag, "false" = only meetings without it. */
export type TriState = "" | "true" | "false";

export interface MeetingFilters {
  q: string;
  composition: Composition | "";
  status: StatusFilter | "";
  classification: ClassificationValue | "";
  owner: string;
  date_from: string; // YYYY-MM-DD or ""
  date_to: string;
  confidence: ConfidenceFilter | "";
  has_conflicts: TriState;
  has_possible_match: TriState;
  has_duplicate: TriState;
  has_issues: TriState;
}

export const EMPTY_FILTERS: MeetingFilters = {
  q: "",
  composition: "",
  status: "",
  classification: "",
  owner: "",
  date_from: "",
  date_to: "",
  confidence: "",
  has_conflicts: "",
  has_possible_match: "",
  has_duplicate: "",
  has_issues: "",
};

export function activeFilterCount(filters: MeetingFilters): number {
  return Object.values(filters).filter((value) => value.trim() !== "").length;
}

/** The API rejects date_from > date_to; we catch it before sending a request. */
export function dateRangeError(filters: MeetingFilters): string | null {
  if (filters.date_from && filters.date_to && filters.date_from > filters.date_to) {
    return "The start date must be on or before the end date.";
  }
  return null;
}

/**
 * Build the query string for GET /api/meetings.
 * Text values are trimmed; empty and whitespace-only values are omitted (the API
 * rejects whitespace-only text). "false" tri-state values ARE sent.
 */
export function buildMeetingQuery(
  filters: MeetingFilters,
  sort: SortOrder,
  page: number,
  pageSize: number,
): string {
  const params = new URLSearchParams();
  for (const [name, value] of Object.entries(filters) as [keyof MeetingFilters, string][]) {
    const trimmed = value.trim();
    if (trimmed !== "") params.set(name, trimmed);
  }
  if (sort !== "start") params.set("sort", sort);
  if (page !== 1) params.set("page", String(page));
  params.set("page_size", String(pageSize));
  return params.toString();
}
