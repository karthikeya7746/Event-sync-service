import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, test, vi } from "vitest";
import { ApiError } from "../api/client";
import { disputedDetail, logisticsConflictDetail, relatedDetail } from "../test/fixtures";
import { MeetingDetailView } from "./MeetingDetailView";

const meeting = vi.fn();

vi.mock("../api/client", () => {
  class ApiError extends Error {
    status: number | undefined;
    constructor(message: string, status?: number) {
      super(message);
      this.status = status;
    }
  }
  return {
    api: {
      meeting: (...args: unknown[]) => meeting(...args),
    },
    ApiError,
  };
});

describe("MeetingDetailView", () => {
  beforeEach(() => {
    meeting.mockReset();
  });

  test("renders disputed cancellation, provenance, and matching evidence", async () => {
    meeting.mockResolvedValue(disputedDetail);
    render(
      <MeetingDetailView
        meetingId="mtg_board"
        timezone="America/New_York"
        onClose={() => undefined}
        onOpenMeeting={() => undefined}
      />,
    );

    await waitFor(() => expect(screen.getByRole("heading", { name: "Board Prep" })).toBeTruthy());
    expect(screen.getAllByText(/Disputed — review required/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/CRM says Cancelled; Calendar says confirmed/).length).toBeGreaterThan(0);

    // Overview Status must stay disputed — never pick Cancelled or confirmed as definitive.
    const overview = screen.getByRole("heading", { name: "Overview" }).parentElement as HTMLElement;
    expect(overview.textContent).toMatch(/Disputed — review required/);
    expect(overview.textContent).toMatch(/Start \(America\/New_York\)/);
    // Both raw sides remain visible for inspection in Review / provenance.
    expect(screen.getAllByText("Cancelled").length).toBeGreaterThan(0);
    expect(screen.getAllByText("confirmed").length).toBeGreaterThan(0);

    expect(screen.getByRole("heading", { name: "Field provenance" })).toBeTruthy();
    expect(screen.getAllByText("Relationship owner (CRM)").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Organizer (Calendar)").length).toBeGreaterThan(0);
    expect(screen.getAllByText("CRM notes").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Calendar description").length).toBeGreaterThan(0);
    expect(screen.getByText(/CRM CRM-T9/)).toBeTruthy();
    expect(screen.getByText(/Calendar CAL-T9/)).toBeTruthy();

    // Missing client is labelled as missing, not as a conflict.
    expect(screen.getByText("Not named")).toBeTruthy();
    expect(screen.getAllByText(/Missing in a source/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Conflict — review required/).length).toBeGreaterThan(0);

    // Provenance table: status conflict shows both source values and the disputed shown value.
    const provenance = screen.getByLabelText("Field provenance table");
    expect(provenance.textContent).toContain("Cancelled");
    expect(provenance.textContent).toContain("confirmed");
    expect(provenance.textContent).toMatch(/Disputed — review required/);
    expect(provenance.textContent).toContain("Alex Rivera");
    expect(provenance.textContent).toContain("alex.rivera@firma.com");
    expect(provenance.textContent).toContain("HQ - Boardroom");

    expect(screen.getByRole("heading", { name: "Why these records were matched" })).toBeTruthy();
    expect(screen.getByText(/Score 93\.41 \/ 100/)).toBeTruthy();
    const evidenceSection = screen.getByRole("heading", { name: "Why these records were matched" }).parentElement as HTMLElement;
    expect(evidenceSection.textContent).toMatch(/not\s+a probability/i);
    expect(screen.getByText(/Unavailable — not enough evidence/)).toBeTruthy();
    expect(screen.getByText("Client identity (name ↔ attendee email)")).toBeTruthy();
    // Unavailable signal value is an em-dash, never 0.
    const signalTable = screen.getByLabelText("Matching signals");
    expect(signalTable.textContent).toContain("—");
    expect(signalTable.textContent).not.toMatch(/participant[\s\S]*?\b0\.00\b/i);

    const originals = screen.getAllByText(/Original and normalized/)[0];
    await userEvent.click(originals);
    const crmOriginals = screen.getAllByLabelText("CRM original value").map((el) => el.textContent ?? "");
    const crmNormalized = screen.getAllByLabelText("CRM normalized value").map((el) => el.textContent ?? "");
    expect(crmOriginals.some((t) => t.includes("Board Prep"))).toBe(true);
    expect(crmOriginals.some((t) => t.includes("Cancelled"))).toBe(true);
    expect(crmNormalized.some((t) => t.includes("board prep"))).toBe(true);
    expect(crmNormalized.some((t) => t.includes("cancelled"))).toBe(true);
  });

  test("keeps preferred logistics values visible but marks them unverified when sources conflict", async () => {
    meeting.mockResolvedValue(logisticsConflictDetail);
    render(
      <MeetingDetailView
        meetingId="mtg_summit"
        timezone="America/New_York"
        onClose={() => undefined}
        onOpenMeeting={() => undefined}
      />,
    );

    await waitFor(() => expect(screen.getByRole("heading", {
      name: "Summit Advisors - Portfolio Discussion",
    })).toBeTruthy());

    const overview = screen.getByRole("heading", { name: "Overview" }).parentElement as HTMLElement;
    expect(overview.textContent).toMatch(/Unverified — sources conflict/);
    expect(overview.textContent).toMatch(/preferred display from Calendar \(not independently verified\)/);
    expect(overview.textContent).toContain("Zoom - https://zoom.us/j/98765432100");
    expect(overview.textContent).toMatch(/Also recorded in CRM: NYC Office - 30th Floor/);
    expect(overview.textContent).toContain("15:00");
    expect(overview.textContent).toMatch(/Also recorded in CRM/);
    expect(overview.textContent).toMatch(/Timezone America\/New_York was supplied by the source/);
    // Status stays a normal value — disputed cancellation path is separate.
    expect(overview.textContent).not.toMatch(/Disputed — review required/);
    expect(overview.textContent).toMatch(/Confirmed|confirmed/);
  });

  test("explains assumed timezone on start times that lacked an offset", async () => {
    meeting.mockResolvedValue(disputedDetail);
    render(
      <MeetingDetailView
        meetingId="mtg_board"
        timezone="America/New_York"
        onClose={() => undefined}
        onOpenMeeting={() => undefined}
      />,
    );
    await waitFor(() => expect(screen.getByRole("heading", { name: "Board Prep" })).toBeTruthy());
    expect(screen.getAllByText(/source did not supply a timezone/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/configured default/).length).toBeGreaterThan(0);
  });

  test("shows an error for an unknown meeting id", async () => {
    meeting.mockRejectedValue(new ApiError("Meeting 'mtg_unknown' not found.", 404));
    render(
      <MeetingDetailView
        meetingId="mtg_unknown"
        timezone="America/New_York"
        onClose={() => undefined}
        onOpenMeeting={() => undefined}
      />,
    );
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByText(/This meeting could not be loaded/)).toBeTruthy();
    expect(screen.getByText(/Meeting 'mtg_unknown' not found/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });

  test("renders possible-match and duplicate relationships with navigation", async () => {
    const onOpenMeeting = vi.fn();
    meeting.mockResolvedValue(relatedDetail);
    render(
      <MeetingDetailView
        meetingId="mtg_pinnacle_a"
        timezone="America/New_York"
        onClose={() => undefined}
        onOpenMeeting={onOpenMeeting}
      />,
    );

    await waitFor(() => expect(screen.getByText("Possible match — not merged")).toBeTruthy());
    expect(screen.getByText(/Possible duplicate \(candidate, not confirmed\)/)).toBeTruthy();
    expect(screen.getByText(/A stronger Calendar candidate already matched/)).toBeTruthy();
    expect(screen.getByText("Time ranges overlap")).toBeTruthy();

    const relatedButtons = screen.getAllByRole("button", { name: "Q1 Update - Pinnacle" });
    expect(relatedButtons.length).toBeGreaterThan(0);
    await userEvent.click(relatedButtons[0]);
    expect(onOpenMeeting).toHaveBeenCalledWith("mtg_pinnacle_b");
  });

  test("shows loading then replaces detail when switching meetings", async () => {
    let resolveSecond!: (value: typeof disputedDetail) => void;
    meeting
      .mockResolvedValueOnce(disputedDetail)
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            resolveSecond = resolve;
          }),
      );

    const { rerender } = render(
      <MeetingDetailView
        meetingId="mtg_board"
        timezone="America/New_York"
        onClose={() => undefined}
        onOpenMeeting={() => undefined}
      />,
    );
    await waitFor(() => expect(screen.getByRole("heading", { name: "Board Prep" })).toBeTruthy());

    rerender(
      <MeetingDetailView
        meetingId="mtg_pinnacle_a"
        timezone="America/New_York"
        onClose={() => undefined}
        onOpenMeeting={() => undefined}
      />,
    );
    expect(screen.getByRole("status").textContent).toMatch(/Loading meeting details/);
    expect(screen.queryByRole("heading", { name: "Board Prep" })).toBeNull();

    resolveSecond(relatedDetail);
    await waitFor(() =>
      expect(screen.getByRole("heading", { name: "Investor Update - Pinnacle" })).toBeTruthy(),
    );
  });
});
