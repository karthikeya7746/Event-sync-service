import { describe, expect, test } from "vitest";
import {
  AGREEMENT_LABEL,
  UNVERIFIED_CONFLICT_LABEL,
  conflictFieldLabels,
  formatDateTime,
  formatFieldValue,
  formatGeneratedAtUtc,
  formatRaw,
  formatScore,
  formatTimezoneAssumption,
  statusLabel,
} from "./format";

describe("statusLabel", () => {
  test("never shows a disputed meeting as unknown", () => {
    expect(statusLabel(null, true)).toBe("Disputed — review required");
    expect(statusLabel("confirmed", true)).toBe("Disputed — review required");
    expect(statusLabel(null, false)).toBe("Unknown");
    expect(statusLabel("confirmed", false)).toBe("Confirmed");
  });
});

describe("formatFieldValue", () => {
  test("distinguishes missing values from structured start times", () => {
    expect(formatFieldValue(null)).toBeNull();
    expect(formatFieldValue("")).toBeNull();
    expect(formatFieldValue({ date: "2025-03-12", time: "10:00", time_known: true }))
      .toBe("2025-03-12 10:00");
    expect(formatFieldValue({ date: "2025-03-12", time: null, time_known: false }))
      .toBe("2025-03-12 (time unknown)");
  });
});

describe("format helpers", () => {
  test("formatRaw keeps empty strings inspectable", () => {
    expect(formatRaw("")).toBe('"" (empty text)');
    expect(formatRaw(undefined)).toBe("(not present)");
    expect(formatRaw({ a: 1 })).toBe('{"a":1}');
  });

  test("formatDateTime and formatScore stay compact", () => {
    expect(formatDateTime(null, "10:00")).toBeNull();
    expect(formatDateTime("2025-03-12", null)).toBe("2025-03-12 · time unknown");
    expect(formatScore(74.5)).toBe("74.5");
    expect(formatScore(98)).toBe("98");
  });

  test("agreement labels distinguish missing from conflict", () => {
    expect(AGREEMENT_LABEL.missing.text).toMatch(/Missing/);
    expect(AGREEMENT_LABEL.conflict.text).toMatch(/Conflict/);
    expect(AGREEMENT_LABEL.missing.help).toMatch(/Not a conflict/);
  });

  test("formatGeneratedAtUtc stays in UTC", () => {
    expect(formatGeneratedAtUtc("2025-03-15T12:00:00Z")).toBe("2025-03-15T12:00:00Z (UTC)");
    expect(formatGeneratedAtUtc("not-a-date")).toBe("not-a-date");
  });

  test("conflict and timezone helpers stay explicit", () => {
    expect(UNVERIFIED_CONFLICT_LABEL).toMatch(/Unverified/);
    expect(conflictFieldLabels(["start", "location"])).toEqual(["start time", "location"]);
    expect(formatTimezoneAssumption(
      { date: "2025-03-12", time: "14:00", timezone: "America/New_York", timezone_assumed: true },
      "America/New_York",
    )).toMatch(/source did not supply a timezone/);
    expect(formatTimezoneAssumption(
      { date: "2025-03-12", time: "15:00", timezone: "America/New_York", timezone_assumed: false },
      "America/New_York",
    )).toMatch(/supplied by the source/);
  });
});
