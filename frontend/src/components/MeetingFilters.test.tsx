import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import { EMPTY_FILTERS } from "../api/query";
import { MeetingFilters } from "./MeetingFilters";

const options = {
  owners: ["Alex Rivera", "Sam Okonkwo"],
  earliest_date: "2025-03-10",
  latest_date: "2025-03-20",
};

function renderFilters(overrides: Partial<Parameters<typeof MeetingFilters>[0]> = {}) {
  const props = {
    searchText: "",
    onSearchChange: vi.fn(),
    filters: EMPTY_FILTERS,
    onChange: vi.fn(),
    onReset: vi.fn(),
    sort: "start" as const,
    onSortChange: vi.fn(),
    pageSize: 10,
    onPageSizeChange: vi.fn(),
    options,
    dateError: null as string | null,
    ...overrides,
  };
  const result = render(<MeetingFilters {...props} />);
  return { ...result, props };
}

describe("MeetingFilters", () => {
  test("exposes accessible labels for every form control", () => {
    renderFilters();
    for (const label of [
      "Search",
      "Sources",
      "Status",
      "Has conflicts",
      "Classification",
      "Relationship owner",
      "From date",
      "To date",
      "Match confidence",
      "Has possible match",
      "Has possible duplicate",
      "Has data-quality issues",
      "Sort by",
      "Per page",
    ]) {
      expect(screen.getByLabelText(label)).toBeTruthy();
    }
  });

  test("emits filter changes including false-valued tri-state values", async () => {
    const user = userEvent.setup();
    const { props } = renderFilters();
    await user.selectOptions(screen.getByLabelText("Sources"), "matched");
    expect(props.onChange).toHaveBeenCalledWith({ composition: "matched" });

    await user.selectOptions(screen.getByLabelText("Has conflicts"), "false");
    expect(props.onChange).toHaveBeenCalledWith({ has_conflicts: "false" });

    await user.selectOptions(screen.getByLabelText("Status"), "disputed");
    expect(props.onChange).toHaveBeenCalledWith({ status: "disputed" });
  });

  test("shows an invalid date-range error and keeps reset available when filters are active", () => {
    const { props } = renderFilters({
      filters: { ...EMPTY_FILTERS, date_from: "2025-03-20", date_to: "2025-03-10" },
      dateError: "The start date must be on or before the end date.",
      searchText: "pinnacle",
    });
    expect(screen.getByRole("alert").textContent).toMatch(/start date must be on or before/);
    expect(screen.getByLabelText("From date").getAttribute("aria-invalid")).toBe("true");
    expect((screen.getByRole("button", { name: "Reset filters" }) as HTMLButtonElement).disabled).toBe(false);

    screen.getByRole("button", { name: "Reset filters" }).click();
    expect(props.onReset).toHaveBeenCalled();
  });
});
