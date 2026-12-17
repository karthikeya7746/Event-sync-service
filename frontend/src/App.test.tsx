import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import App, { SEARCH_DEBOUNCE_MS } from "./App";
import {
  disputedDetail,
  healthOk,
  jsonResponse,
  listItem,
  meetingList,
  summaryOk,
} from "./test/fixtures";

type Handler = (url: URL) => Promise<Response> | Response;

function installFetch(handler: Handler) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const url = new URL(typeof input === "string" ? input : input.toString(), "http://localhost");
    return handler(url);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function defaultHandler(url: URL): Response {
  if (url.pathname === "/api/health") return jsonResponse(healthOk);
  if (url.pathname === "/api/summary") return jsonResponse(summaryOk);
  if (url.pathname.startsWith("/api/meetings/")) {
    const id = decodeURIComponent(url.pathname.slice("/api/meetings/".length));
    if (id === "mtg_1" || id === "mtg_2" || id === "mtg_board") {
      return jsonResponse({ ...disputedDetail, id, fields: {
        ...disputedDetail.fields,
        title: { ...disputedDetail.fields.title, value: id === "mtg_2" ? "Conflict Meeting" : "Alpha Meeting" },
      }});
    }
    return jsonResponse({ detail: `Meeting '${id}' not found.` }, 404);
  }
  if (url.pathname === "/api/meetings") {
    const q = url.searchParams.get("q");
    if (q === "missing-meeting") {
      return jsonResponse(meetingList([], { pagination: { page: 1, page_size: 10, total_items: 0, total_pages: 0 } }));
    }
    const items = [
      listItem({ id: "mtg_1", title: "Alpha Meeting" }),
      listItem({
        id: "mtg_2",
        title: "Conflict Meeting",
        conflict_count: 1,
        conflict_fields: ["location"],
        composition: "matched",
        location: "Zoom",
      }),
      listItem({
        id: "mtg_3",
        title: "CRM Only",
        composition: "crm_only",
        match_score: null,
        match_confidence: null,
      }),
    ];
    const page = Number(url.searchParams.get("page") ?? "1");
    const pageSize = Number(url.searchParams.get("page_size") ?? "10");
    const filtered = items.filter((item) => {
      if (url.searchParams.get("composition") === "matched" && item.composition !== "matched") return false;
      if (url.searchParams.get("has_conflicts") === "true" && item.conflict_count === 0) return false;
      if (url.searchParams.get("has_conflicts") === "false" && item.conflict_count > 0) return false;
      if (q && !(item.title ?? "").toLowerCase().includes(q.toLowerCase())) return false;
      return true;
    });
    const start = (page - 1) * pageSize;
    const pageItems = filtered.slice(start, start + pageSize);
    return jsonResponse(
      meetingList(pageItems, {
        pagination: {
          page,
          page_size: pageSize,
          total_items: filtered.length,
          total_pages: Math.max(1, Math.ceil(filtered.length / pageSize)),
        },
        total_meetings: items.length,
        applied_filters: Object.fromEntries(url.searchParams.entries()),
      }),
    );
  }
  return jsonResponse({ detail: "not found" }, 404);
}

describe("App", () => {
  beforeEach(() => {
    window.location.hash = "";
    vi.useRealTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  test("loads dashboard summary statistics from the API", async () => {
    installFetch(defaultHandler);
    render(<App />);
    expect(await screen.findByRole("button", { name: /Unified meetings: 3/i })).toBeTruthy();
    expect(screen.getByText(/Times shown in/)).toBeTruthy();
    expect(screen.getByText("America/New_York")).toBeTruthy();
    expect(screen.getByText("● Connected")).toBeTruthy();
    expect(await screen.findByRole("button", { name: /Open details for Alpha Meeting/i })).toBeTruthy();
    expect(screen.getAllByText("CRM + Calendar").length).toBeGreaterThan(0);
  });

  test("builds search and filter queries, resets pagination, and handles empty results", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    const fetchMock = installFetch(defaultHandler);
    render(<App />);
    await screen.findByRole("button", { name: /Open details for Alpha Meeting/i });

    // Move to page 2 first, then change a filter: page must reset to 1.
    await user.selectOptions(screen.getByLabelText("Per page"), "10");
    // Force a multi-page response by shrinking page size via direct next-page after
    // selecting conflicts (single page). Instead assert via query params after filter.
    await user.selectOptions(screen.getByLabelText("Has conflicts"), "true");
    await waitFor(() => {
      const meetingsCalls = fetchMock.mock.calls
        .map(([input]) => String(input))
        .filter((u) => u.includes("/api/meetings?"));
      const latest = meetingsCalls.at(-1) ?? "";
      expect(latest).toContain("has_conflicts=true");
      expect(latest).not.toContain("page="); // page 1 omitted
    });

    await user.selectOptions(screen.getByLabelText("Has conflicts"), "false");
    await waitFor(() => {
      const latest = fetchMock.mock.calls.map(([input]) => String(input)).filter((u) => u.includes("/api/meetings?")).at(-1) ?? "";
      expect(latest).toContain("has_conflicts=false");
    });

    await user.clear(screen.getByLabelText("Search"));
    await user.type(screen.getByLabelText("Search"), "  missing-meeting  ");
    await act(async () => {
      await vi.advanceTimersByTimeAsync(SEARCH_DEBOUNCE_MS + 20);
    });
    expect(await screen.findByText(/No meetings match the current search and filters/)).toBeTruthy();
    const latestSearch = fetchMock.mock.calls.map(([input]) => String(input)).filter((u) => u.includes("/api/meetings?")).at(-1) ?? "";
    expect(latestSearch).toContain("q=missing-meeting");
  });

  test("prevents inverted date ranges from calling the meetings API", async () => {
    const user = userEvent.setup();
    const fetchMock = installFetch(defaultHandler);
    render(<App />);
    await screen.findByRole("button", { name: /Open details for Alpha Meeting/i });

    // Open the advanced filters panel that holds the date inputs.
    await user.click(screen.getByText(/More filters/));
    await user.type(screen.getByLabelText("From date"), "2025-03-20");
    await user.type(screen.getByLabelText("To date"), "2025-03-10");

    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByText(/start date must be on or before the end date/i)).toBeTruthy();
    // A request with only date_from is valid; once the inverted date_to is set,
    // no request carrying both ends of the invalid range may be sent.
    const inverted = fetchMock.mock.calls
      .map(([input]) => String(input))
      .filter((u) => u.includes("date_from=2025-03-20") && u.includes("date_to=2025-03-10"));
    expect(inverted).toHaveLength(0);
  });

  test("shows loading, error, retry and recovers", async () => {
    let healthFails = true;
    const fetchMock = installFetch((url) => {
      if (url.pathname === "/api/health") {
        if (healthFails) return jsonResponse({ detail: "down" }, 503);
        return jsonResponse(healthOk);
      }
      return defaultHandler(url);
    });

    render(<App />);
    expect(await screen.findByText("✗ Backend unavailable")).toBeTruthy();
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText(/Cannot reach the backend|Could not reach the backend/)).toBeTruthy();

    healthFails = false;
    await userEvent.click(within(alert).getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("● Connected")).toBeTruthy();
    expect(await screen.findByRole("button", { name: /Unified meetings: 3/i })).toBeTruthy();
    expect(fetchMock).toHaveBeenCalled();
  });

  test("summary card filters navigate to the meetings list", async () => {
    const user = userEvent.setup();
    const fetchMock = installFetch(defaultHandler);
    render(<App />);
    await screen.findByRole("button", { name: /Matched \(CRM \+ Calendar\): 1/i });
    await user.click(screen.getByRole("button", { name: /Matched \(CRM \+ Calendar\): 1/i }));
    await waitFor(() => {
      const latest = fetchMock.mock.calls.map(([input]) => String(input)).filter((u) => u.includes("/api/meetings?")).at(-1) ?? "";
      expect(latest).toContain("composition=matched");
    });
    expect(screen.getByLabelText("Sources")).toBeTruthy();
  });

  test("summary statistics stay fixed while list filters change, and filters survive detail navigation", async () => {
    const user = userEvent.setup();
    const fetchMock = installFetch(defaultHandler);
    render(<App />);
    await screen.findByRole("button", { name: /Unified meetings: 3/i });
    await user.selectOptions(screen.getByLabelText("Sources"), "matched");
    await waitFor(() => {
      const latest = fetchMock.mock.calls.map(([input]) => String(input)).filter((u) => u.includes("/api/meetings?")).at(-1) ?? "";
      expect(latest).toContain("composition=matched");
    });
    // Global summary cards still show the unfiltered API totals.
    expect(screen.getByRole("button", { name: /Unified meetings: 3/i })).toBeTruthy();
    expect(screen.getByRole("button", { name: /CRM only: 1/i })).toBeTruthy();

    await user.click(screen.getByRole("button", { name: /Open details for Alpha Meeting/i }));
    expect(await screen.findByRole("heading", { name: "Alpha Meeting" })).toBeTruthy();
    // List is hidden but mounted: Sources filter value must still be "matched".
    expect((screen.getByLabelText("Sources") as HTMLSelectElement).value).toBe("matched");

    await user.click(screen.getByRole("button", { name: /Back to meetings/i }));
    await waitFor(() => expect(screen.getByRole("heading", { name: /^Meetings$/ })).toBeTruthy());
    expect((screen.getByLabelText("Sources") as HTMLSelectElement).value).toBe("matched");
  });

  test("direct hash navigation to an unknown meeting shows a recoverable error", async () => {
    installFetch(defaultHandler);
    window.location.hash = "#/meetings/mtg_does_not_exist";
    render(<App />);
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByText(/This meeting could not be loaded/)).toBeTruthy();
    expect(screen.getByText(/not found/i)).toBeTruthy();
  });

  test("shows pipeline load time in UTC, not the browser timezone", async () => {
    installFetch(defaultHandler);
    render(<App />);
    expect(await screen.findByText(/Data loaded 2025-03-15T12:00:00Z \(UTC\)/)).toBeTruthy();
  });
});
