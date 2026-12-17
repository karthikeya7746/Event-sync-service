import { describe, expect, test } from "vitest";
import {
  EMPTY_FILTERS,
  activeFilterCount,
  buildMeetingQuery,
  dateRangeError,
  type MeetingFilters,
} from "./query";

describe("buildMeetingQuery", () => {
  test("omits empty filters and always sends page_size", () => {
    expect(buildMeetingQuery(EMPTY_FILTERS, "start", 1, 10)).toBe("page_size=10");
  });

  test("trims whitespace and omits whitespace-only text", () => {
    const filters: MeetingFilters = {
      ...EMPTY_FILTERS,
      q: "  pinnacle  ",
      owner: "   ",
      composition: "matched",
    };
    const query = buildMeetingQuery(filters, "start", 1, 25);
    const params = new URLSearchParams(query);
    expect(params.get("q")).toBe("pinnacle");
    expect(params.has("owner")).toBe(false);
    expect(params.get("composition")).toBe("matched");
    expect(params.get("page_size")).toBe("25");
  });

  test("sends false-valued tri-state filters", () => {
    const filters: MeetingFilters = {
      ...EMPTY_FILTERS,
      has_conflicts: "false",
      has_possible_match: "false",
      has_duplicate: "true",
      has_issues: "false",
    };
    const params = new URLSearchParams(buildMeetingQuery(filters, "-start", 2, 10));
    expect(params.get("has_conflicts")).toBe("false");
    expect(params.get("has_possible_match")).toBe("false");
    expect(params.get("has_duplicate")).toBe("true");
    expect(params.get("has_issues")).toBe("false");
    expect(params.get("sort")).toBe("-start");
    expect(params.get("page")).toBe("2");
  });

  test("includes the full filter set used by the list UI", () => {
    const filters: MeetingFilters = {
      q: "summit",
      composition: "crm_only",
      status: "disputed",
      classification: "client",
      owner: "Alex Rivera",
      date_from: "2025-03-10",
      date_to: "2025-03-20",
      confidence: "high",
      has_conflicts: "true",
      has_possible_match: "",
      has_duplicate: "",
      has_issues: "",
    };
    const params = new URLSearchParams(buildMeetingQuery(filters, "title", 1, 50));
    expect(params.get("q")).toBe("summit");
    expect(params.get("composition")).toBe("crm_only");
    expect(params.get("status")).toBe("disputed");
    expect(params.get("classification")).toBe("client");
    expect(params.get("owner")).toBe("Alex Rivera");
    expect(params.get("date_from")).toBe("2025-03-10");
    expect(params.get("date_to")).toBe("2025-03-20");
    expect(params.get("confidence")).toBe("high");
    expect(params.get("has_conflicts")).toBe("true");
    expect(params.get("sort")).toBe("title");
  });
});

describe("dateRangeError", () => {
  test("rejects an inverted date range before a request is sent", () => {
    expect(dateRangeError({ ...EMPTY_FILTERS, date_from: "2025-03-20", date_to: "2025-03-10" }))
      .toBe("The start date must be on or before the end date.");
  });

  test("allows equal and ordered ranges", () => {
    expect(dateRangeError({ ...EMPTY_FILTERS, date_from: "2025-03-10", date_to: "2025-03-10" })).toBeNull();
    expect(dateRangeError({ ...EMPTY_FILTERS, date_from: "2025-03-10", date_to: "2025-03-20" })).toBeNull();
    expect(dateRangeError({ ...EMPTY_FILTERS, date_from: "2025-03-10", date_to: "" })).toBeNull();
  });
});

describe("activeFilterCount", () => {
  test("counts only non-blank filter values", () => {
    expect(activeFilterCount(EMPTY_FILTERS)).toBe(0);
    expect(activeFilterCount({ ...EMPTY_FILTERS, composition: "matched", has_conflicts: "false" })).toBe(2);
  });
});
