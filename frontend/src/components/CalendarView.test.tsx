import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import { listItem } from "../test/fixtures";
import { CalendarView } from "./CalendarView";

const marchItems = [
  listItem({
    id: "mtg_early",
    title: "Kickoff",
    date: "2025-03-03",
    start_time: "09:30",
    client_company: "Acme",
  }),
  listItem({
    id: "mtg_conflict",
    title: "Summit review",
    date: "2025-03-12",
    start_time: "14:00",
    conflict_count: 1,
    conflict_fields: ["location"],
    composition: "matched",
  }),
  listItem({
    id: "mtg_undated",
    title: "No date yet",
    date: null,
    start_time: null,
  }),
  listItem({
    id: "mtg_april",
    title: "April planning",
    date: "2025-04-02",
    start_time: "10:00",
  }),
];

describe("CalendarView", () => {
  test("opens the month that contains the earliest dated meeting", () => {
    render(
      <CalendarView
        items={marchItems}
        status="success"
        onRetry={() => undefined}
        onOpen={() => undefined}
        initialDateHint="2025-03-01"
      />,
    );
    expect(screen.getByRole("heading", { name: /March 2025/i })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Open details for Kickoff/i })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Open details for Summit review/i })).toBeTruthy();
    // Adjacent-month spillover cells may show early April dates; undated meetings stay off the calendar.
    expect(screen.queryByRole("button", { name: /Open details for No date yet/i })).toBeNull();
    expect(screen.getByText(/fall inside this month/i)).toBeTruthy();
    expect(screen.getByText(/1 meeting without a date is available in Grid view only/i)).toBeTruthy();
  });

  test("navigates previous/next periods and switches to week view", async () => {
    const user = userEvent.setup();
    render(
      <CalendarView
        items={marchItems}
        status="success"
        onRetry={() => undefined}
        onOpen={() => undefined}
        initialDateHint="2025-03-01"
      />,
    );
    await user.click(screen.getByRole("button", { name: "Next period" }));
    expect(screen.getByRole("heading", { name: /April 2025/i })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Open details for April planning/i })).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Previous period" }));
    expect(screen.getByRole("heading", { name: /March 2025/i })).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Week" }));
    expect(screen.getByRole("button", { name: "Week" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByRole("grid", { name: /week calendar/i })).toBeTruthy();
  });

  test("opens meeting details from a calendar chip and shows conflict markers", async () => {
    const user = userEvent.setup();
    const onOpen = vi.fn();
    render(
      <CalendarView
        items={marchItems}
        status="success"
        onRetry={() => undefined}
        onOpen={onOpen}
        initialDateHint="2025-03-01"
      />,
    );
    expect(screen.getByText("Review: location")).toBeTruthy();
    await user.click(screen.getByRole("button", { name: /Open details for Summit review/i }));
    expect(onOpen).toHaveBeenCalledWith("mtg_conflict");
  });

  test("shows loading, error and empty states", async () => {
    const user = userEvent.setup();
    const onRetry = vi.fn();
    const { rerender } = render(
      <CalendarView
        items={[]}
        status="loading"
        onRetry={onRetry}
        onOpen={() => undefined}
        initialDateHint={null}
      />,
    );
    expect(screen.getByText(/Loading calendar meetings/i)).toBeTruthy();

    rerender(
      <CalendarView
        items={[]}
        status="error"
        errorMessage="backend down"
        onRetry={onRetry}
        onOpen={() => undefined}
        initialDateHint={null}
      />,
    );
    expect(screen.getByRole("alert").textContent).toMatch(/Calendar meetings could not be loaded/);
    await user.click(within(screen.getByRole("alert")).getByRole("button", { name: /Try again|Retry/i }));
    expect(onRetry).toHaveBeenCalled();

    rerender(
      <CalendarView
        items={[]}
        status="success"
        onRetry={onRetry}
        onOpen={() => undefined}
        initialDateHint={null}
      />,
    );
    expect(screen.getByText(/No meetings match the current search and filters/i)).toBeTruthy();
  });
});
