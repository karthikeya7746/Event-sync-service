import type { MeetingFilters, SortOrder } from "./query";
import { buildMeetingQuery } from "./query";
import { api } from "./client";
import type { MeetingListItem } from "./types";

const PAGE_SIZE = 100;
const MAX_PAGES = 50;

/**
 * Walk GET /api/meetings pages until every filtered meeting is collected.
 * Used by the calendar so period views are not limited to the Grid page size.
 */
export async function fetchAllFilteredMeetings(
  filters: MeetingFilters,
  sort: SortOrder,
  signal: AbortSignal,
): Promise<MeetingListItem[]> {
  const items: MeetingListItem[] = [];
  let page = 1;
  let totalPages = 1;

  while (page <= totalPages && page <= MAX_PAGES) {
    const query = buildMeetingQuery(filters, sort, page, PAGE_SIZE);
    const response = await api.meetings(query, signal);
    items.push(...response.items);
    totalPages = Math.max(1, response.pagination.total_pages);
    if (response.items.length === 0) break;
    page += 1;
  }

  return items;
}
