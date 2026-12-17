import { afterEach, describe, expect, test, vi } from "vitest";
import { EMPTY_FILTERS } from "./query";
import { fetchAllFilteredMeetings } from "./fetchAllMeetings";
import { listItem, meetingList } from "../test/fixtures";

describe("fetchAllFilteredMeetings", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  test("pages through the API until every filtered meeting is collected", async () => {
    const pages = [
      meetingList([listItem({ id: "a" }), listItem({ id: "b" })], {
        pagination: { page: 1, page_size: 100, total_items: 3, total_pages: 2 },
      }),
      meetingList([listItem({ id: "c" })], {
        pagination: { page: 2, page_size: 100, total_items: 3, total_pages: 2 },
      }),
    ];
    let call = 0;
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(String(input), "http://localhost");
      expect(url.pathname).toBe("/api/meetings");
      expect(url.searchParams.get("page_size")).toBe("100");
      if (call === 0) expect(url.searchParams.get("page")).toBeNull();
      if (call === 1) expect(url.searchParams.get("page")).toBe("2");
      const body = pages[call++];
      return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
    }));

    const items = await fetchAllFilteredMeetings(
      { ...EMPTY_FILTERS, has_conflicts: "true" },
      "start",
      new AbortController().signal,
    );
    expect(items.map((item) => item.id)).toEqual(["a", "b", "c"]);
    expect(call).toBe(2);
  });
});
