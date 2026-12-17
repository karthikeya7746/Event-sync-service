import { describe, expect, test } from "vitest";
import {
  buildMonthCells,
  buildWeekCells,
  earliestMeetingDate,
  formatYmd,
  groupMeetingsByDate,
  parseYmd,
  startOfMonth,
  startOfWeek,
} from "./calendarUtils";
import { listItem } from "./test/fixtures";

describe("calendarUtils", () => {
  test("builds a six-week month grid starting on Sunday", () => {
    const cells = buildMonthCells(parseYmd("2025-03-15"));
    expect(cells).toHaveLength(42);
    expect(cells[0].ymd).toBe("2025-02-23"); // Sunday on/before March 1 2025
    expect(cells.filter((cell) => cell.inMonth).length).toBe(31);
  });

  test("builds a seven-day week starting on Sunday", () => {
    const cells = buildWeekCells(parseYmd("2025-03-12")); // Wednesday
    expect(cells).toHaveLength(7);
    expect(cells[0].ymd).toBe("2025-03-09");
    expect(cells[6].ymd).toBe("2025-03-15");
  });

  test("groups dated meetings and ignores missing dates", () => {
    const map = groupMeetingsByDate([
      listItem({ id: "a", date: "2025-03-12", start_time: "11:00", title: "Later" }),
      listItem({ id: "b", date: "2025-03-12", start_time: "09:00", title: "Earlier" }),
      listItem({ id: "c", date: null, start_time: null, title: "Undated" }),
    ]);
    expect(map.has("2025-03-12")).toBe(true);
    expect(map.get("2025-03-12")?.map((item) => item.id)).toEqual(["b", "a"]);
    expect(earliestMeetingDate([
      listItem({ date: "2025-03-20" }),
      listItem({ date: null }),
      listItem({ date: "2025-03-05" }),
    ])).toBe("2025-03-05");
  });

  test("formats and parses local calendar dates without inventing times", () => {
    const date = parseYmd("2025-03-01");
    expect(formatYmd(startOfMonth(date))).toBe("2025-03-01");
    expect(formatYmd(startOfWeek(parseYmd("2025-03-01")))).toBe("2025-02-23");
  });
});
