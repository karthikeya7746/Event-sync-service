import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import { issuesOk } from "../test/fixtures";
import { IssuesView } from "./IssuesView";

describe("IssuesView", () => {
  test("renders severity, source, field, code, original value and explanation", async () => {
    const user = userEvent.setup();
    const onOpenMeeting = vi.fn();
    render(
      <IssuesView
        state={{ status: "success", data: issuesOk }}
        onRetry={() => undefined}
        onOpenMeeting={onOpenMeeting}
      />,
    );

    expect(screen.getAllByText("△ Warning").length).toBe(2);
    expect(screen.getByText(/CRM CRM-T8/)).toBeTruthy();
    expect(screen.getByText("meeting_date")).toBeTruthy();
    expect(screen.getByText("NONSTANDARD_DATE_FORMAT")).toBeTruthy();
    expect(screen.getByText("03-15/2025")).toBeTruthy();
    expect(screen.getByText(/Recovered an unambiguous non-ISO date/)).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Open meeting" }));
    expect(onOpenMeeting).toHaveBeenCalledWith("mtg_alpha");

    expect(screen.getByText(/Unprocessable source entries/)).toBeTruthy();
    expect(screen.getByText("NOT_AN_OBJECT")).toBeTruthy();
    expect(screen.getByLabelText("Original entry").textContent).toContain("42");
  });

  test("filters by severity using an accessible control", async () => {
    const user = userEvent.setup();
    render(
      <IssuesView
        state={{ status: "success", data: issuesOk }}
        onRetry={() => undefined}
        onOpenMeeting={() => undefined}
      />,
    );
    expect(screen.getByLabelText("Severity")).toBeTruthy();
    expect(screen.getByLabelText("Source")).toBeTruthy();
    await user.selectOptions(screen.getByLabelText("Severity"), "error");
    expect(screen.getByText("No issues match these filters.")).toBeTruthy();
  });
});
