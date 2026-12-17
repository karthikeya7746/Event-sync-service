import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import { summaryOk } from "../test/fixtures";
import { SummaryCards } from "./SummaryCards";

describe("SummaryCards", () => {
  test("renders API-provided summary statistics", () => {
    render(
      <SummaryCards
        state={{ status: "success", data: summaryOk }}
        onRetry={() => undefined}
        onFilter={() => undefined}
        onShowIssues={() => undefined}
      />,
    );
    expect(screen.getByRole("button", { name: /Unified meetings: 3/i })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Matched \(CRM \+ Calendar\): 1/i })).toBeTruthy();
    expect(screen.getByRole("button", { name: /CRM only: 1/i })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Calendar only: 1/i })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Meetings with conflicts: 1/i })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Possible-match relationships: 1/i })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Possible-duplicate relationships: 1/i })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Data-quality issues: 2/i })).toBeTruthy();
  });

  test("does not invent zeros while loading or after an error", () => {
    const { rerender } = render(
      <SummaryCards
        state={{ status: "loading" }}
        onRetry={() => undefined}
        onFilter={() => undefined}
        onShowIssues={() => undefined}
      />,
    );
    expect(screen.getByRole("status").textContent).toMatch(/Loading summary/);
    expect(screen.queryByText("Unified meetings")).toBeNull();

    const onRetry = vi.fn();
    rerender(
      <SummaryCards
        state={{ status: "error", message: "backend down" }}
        onRetry={onRetry}
        onFilter={() => undefined}
        onShowIssues={() => undefined}
      />,
    );
    expect(screen.getByRole("alert").textContent).toMatch(/Summary statistics are unavailable/);
    expect(screen.queryByText("0")).toBeNull();
  });

  test("clicking a card applies the matching filter", async () => {
    const user = userEvent.setup();
    const onFilter = vi.fn();
    render(
      <SummaryCards
        state={{ status: "success", data: summaryOk }}
        onRetry={() => undefined}
        onFilter={onFilter}
        onShowIssues={() => undefined}
      />,
    );
    await user.click(screen.getByRole("button", { name: /Meetings with conflicts: 1/i }));
    expect(onFilter).toHaveBeenCalledWith({ has_conflicts: "true" });
  });
});
