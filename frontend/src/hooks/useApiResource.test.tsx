import { act, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, test, vi } from "vitest";
import { ApiError } from "../api/client";
import { useApiResource } from "./useApiResource";

function Probe({
  resourceKey,
  load,
}: {
  resourceKey: string | null;
  load: (signal: AbortSignal) => Promise<string>;
}) {
  const [state, retry] = useApiResource(resourceKey, load);
  return (
    <div>
      <span data-testid="status">{state.status}</span>
      {state.status === "success" && <span data-testid="data">{state.data}</span>}
      {state.status === "error" && <span data-testid="error">{state.message}</span>}
      <button type="button" onClick={retry}>Retry</button>
    </div>
  );
}

describe("useApiResource", () => {
  test("ignores a slow out-of-order response from an older key", async () => {
    // The older request deliberately ignores AbortSignal so only the request-id
    // guard can protect against the late resolve (a true out-of-order race).
    let resolveFirst!: (value: string) => void;
    const first = new Promise<string>((resolve) => {
      resolveFirst = resolve;
    });
    const load = vi.fn((key: string) => {
      if (key === "old") return first;
      return Promise.resolve("new-data");
    });

    function Harness() {
      const [key, setKey] = useState("old");
      return (
        <>
          <button type="button" onClick={() => setKey("new")}>Switch</button>
          <Probe resourceKey={key} load={() => load(key)} />
        </>
      );
    }

    render(<Harness />);
    expect(screen.getByTestId("status").textContent).toBe("loading");

    await act(async () => {
      screen.getByRole("button", { name: "Switch" }).click();
    });

    await waitFor(() => expect(screen.getByTestId("data").textContent).toBe("new-data"));

    await act(async () => {
      resolveFirst("stale-data");
    });
    // Allow any queued microtasks from the stale resolve to run.
    await act(async () => {
      await Promise.resolve();
    });

    expect(screen.getByTestId("data").textContent).toBe("new-data");
    expect(screen.queryByText("stale-data")).toBeNull();
  });

  test("clears previous success data immediately when the key changes", async () => {
    let resolveSecond!: (value: string) => void;
    const second = new Promise<string>((resolve) => {
      resolveSecond = resolve;
    });
    const load = vi.fn((key: string) => {
      if (key === "mtg_1") return Promise.resolve("mtg_1");
      return second;
    });

    function Harness() {
      const [key, setKey] = useState("mtg_1");
      return (
        <>
          <button type="button" onClick={() => setKey("mtg_2")}>Next</button>
          <Probe resourceKey={key} load={() => load(key)} />
        </>
      );
    }

    render(<Harness />);
    await waitFor(() => expect(screen.getByTestId("data").textContent).toBe("mtg_1"));

    await act(async () => {
      screen.getByRole("button", { name: "Next" }).click();
    });
    // Must not briefly paint mtg_1 under the mtg_2 key (render-time reset, not
    // only the post-paint useEffect).
    expect(screen.getByTestId("status").textContent).toBe("loading");
    expect(screen.queryByTestId("data")).toBeNull();

    await act(async () => {
      resolveSecond("mtg_2");
    });
    await waitFor(() => expect(screen.getByTestId("data").textContent).toBe("mtg_2"));
  });

  test("does not show prior meeting detail under a newly selected meeting id", async () => {
    let resolveB!: (value: string) => void;
    const loadB = new Promise<string>((resolve) => {
      resolveB = resolve;
    });
    const load = vi.fn((id: string) => {
      if (id === "mtg_a") return Promise.resolve("detail-A");
      return loadB;
    });

    function DetailHarness() {
      const [meetingId, setMeetingId] = useState("mtg_a");
      return (
        <>
          <button type="button" onClick={() => setMeetingId("mtg_b")}>Open B</button>
          <Probe resourceKey={meetingId} load={() => load(meetingId)} />
        </>
      );
    }

    render(<DetailHarness />);
    await waitFor(() => expect(screen.getByTestId("data").textContent).toBe("detail-A"));

    await act(async () => {
      screen.getByRole("button", { name: "Open B" }).click();
    });
    expect(screen.getByTestId("status").textContent).toBe("loading");
    expect(screen.queryByText("detail-A")).toBeNull();

    await act(async () => {
      resolveB("detail-B");
    });
    await waitFor(() => expect(screen.getByTestId("data").textContent).toBe("detail-B"));
  });

  test("surfaces ApiError messages and supports retry", async () => {
    let fail = true;
    const load = vi.fn(async () => {
      if (fail) throw new ApiError("Could not reach the backend.");
      return "recovered";
    });

    render(<Probe resourceKey="health" load={load} />);
    await waitFor(() => expect(screen.getByTestId("error").textContent).toBe("Could not reach the backend."));

    fail = false;
    await act(async () => {
      screen.getByRole("button", { name: "Retry" }).click();
    });
    await waitFor(() => expect(screen.getByTestId("data").textContent).toBe("recovered"));
  });

  test("stays idle when key is null", () => {
    render(<Probe resourceKey={null} load={async () => "nope"} />);
    expect(screen.getByTestId("status").textContent).toBe("idle");
  });
});
