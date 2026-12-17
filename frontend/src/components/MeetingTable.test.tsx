import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import { listItem } from "../test/fixtures";
import { MeetingTable, Pagination, shortReviewNotes } from "./MeetingTable";

describe("MeetingTable", () => {
  test("renders a compact grid row with date, title, client, source and review action", () => {
    render(
      <MeetingTable
        items={[
          listItem(),
          listItem({
            id: "mtg_crm",
            title: "CRM only lunch",
            composition: "crm_only",
            match_score: null,
            match_confidence: null,
            conflict_count: 2,
            conflict_fields: ["location", "status"],
            location: "Zoom",
            status_disputed: true,
            status: null,
            has_possible_match: true,
            has_possible_duplicate: true,
            warning_count: 1,
          }),
        ]}
        onOpen={() => undefined}
      />,
    );

    expect(screen.getByRole("button", { name: /Open details for Portfolio Review/i })).toBeTruthy();
    expect(screen.getAllByText("10:00").length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Jordan Lee · North Peak/).length).toBeGreaterThan(0);
    expect(screen.getByText("CRM + Calendar")).toBeTruthy();
    expect(screen.getByText("CRM only")).toBeTruthy();
    expect(screen.getByText("Review: location")).toBeTruthy();
    expect(screen.getByText("Disputed status")).toBeTruthy();
    expect(screen.getByText("Possible match")).toBeTruthy();
    expect(screen.getByText("Possible duplicate")).toBeTruthy();
    // Dense columns removed from the Grid list.
    expect(screen.queryByText("Conference Room A")).toBeNull();
    expect(screen.queryByText(/score 92\/100/)).toBeNull();
    expect(screen.getAllByRole("button", { name: "Review" }).length).toBe(2);
  });

  test("names start-time conflicts briefly without inventing verified times", () => {
    render(
      <MeetingTable
        items={[listItem({
          id: "mtg_time",
          conflict_count: 1,
          conflict_fields: ["start"],
          start_time: "15:00",
        })]}
        onOpen={() => undefined}
      />,
    );
    expect(screen.getByText("15:00")).toBeTruthy();
    expect(screen.getByText("Review: start time")).toBeTruthy();
    expect(shortReviewNotes(listItem({ conflict_fields: ["start"], conflict_count: 1 }))).toEqual(["Review: start time"]);
  });

  test("keeps meetings with missing dates in the Grid list", () => {
    render(
      <MeetingTable
        items={[listItem({ id: "mtg_undated", date: null, start_time: null, title: "Undated catch-up" })]}
        onOpen={() => undefined}
      />,
    );
    expect(screen.getByRole("button", { name: /Open details for Undated catch-up/i })).toBeTruthy();
    expect(screen.getByText("Time unknown")).toBeTruthy();
  });

  test("opens a meeting when its title button is activated", async () => {
    const user = userEvent.setup();
    const onOpen = vi.fn();
    render(<MeetingTable items={[listItem({ id: "mtg_open" })]} onOpen={onOpen} />);
    await user.click(screen.getByRole("button", { name: /Open details for Portfolio Review/i }));
    expect(onOpen).toHaveBeenCalledWith("mtg_open");
  });
});

describe("Pagination", () => {
  test("reports the current page range and disables edges", async () => {
    const user = userEvent.setup();
    const onPage = vi.fn();
    render(
      <Pagination
        info={{ page: 2, page_size: 10, total_items: 25, total_pages: 3 }}
        onPage={onPage}
      />,
    );
    expect(screen.getByText(/Page 2 of 3 · meetings 11–20 of 25/)).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Previous" }));
    expect(onPage).toHaveBeenCalledWith(1);
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(onPage).toHaveBeenCalledWith(3);
  });
});
