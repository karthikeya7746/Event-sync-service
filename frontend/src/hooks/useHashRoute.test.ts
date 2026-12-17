import { describe, expect, test } from "vitest";
import { meetingHash, parseHash } from "./useHashRoute";

describe("parseHash", () => {
  test("maps known routes and defaults unknown hashes to the meeting list", () => {
    expect(parseHash("")).toEqual({ view: "meetings", meetingId: null });
    expect(parseHash("#/meetings")).toEqual({ view: "meetings", meetingId: null });
    expect(parseHash("#/issues")).toEqual({ view: "issues", meetingId: null });
    expect(parseHash("#/meetings/mtg_abc")).toEqual({ view: "meetings", meetingId: "mtg_abc" });
    expect(parseHash("#/meetings/mtg%2Fweird")).toEqual({ view: "meetings", meetingId: "mtg/weird" });
    expect(parseHash("#/unknown")).toEqual({ view: "meetings", meetingId: null });
  });
});

describe("meetingHash", () => {
  test("encodes meeting ids for the URL", () => {
    expect(meetingHash("mtg_abc")).toBe("#/meetings/mtg_abc");
    expect(meetingHash("a/b")).toBe("#/meetings/a%2Fb");
  });
});
