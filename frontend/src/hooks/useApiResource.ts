import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "../api/client";

export type ResourceState<T> =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "success"; data: T }
  | { status: "error"; message: string };

function initialState<T>(key: string | null): ResourceState<T> {
  return key === null ? { status: "idle" } : { status: "loading" };
}

/**
 * Load data for `key`. Whenever `key` changes:
 * - state resets to "loading" (or "idle") during that render, so data from an
 *   older key is never painted under the new key;
 * - the previous request is aborted;
 * - a response is only accepted if it belongs to the latest request, so slow
 *   out-of-order responses can never overwrite newer results.
 * `key = null` means "nothing to load" (idle).
 */
export function useApiResource<T>(
  key: string | null,
  load: (signal: AbortSignal) => Promise<T>,
): [ResourceState<T>, () => void] {
  const [state, setState] = useState<ResourceState<T>>(() => initialState(key));
  const [attempt, setAttempt] = useState(0);
  const loadRef = useRef(load);
  loadRef.current = load;
  const latestRequest = useRef(0);

  // Reset before paint when the key changes (React "adjusting state when a prop
  // changes"). Relying only on useEffect would leave one render where the new
  // key still showed the previous success payload.
  const [stateKey, setStateKey] = useState(key);
  if (key !== stateKey) {
    setStateKey(key);
    setState(initialState(key));
  }

  useEffect(() => {
    if (key === null) {
      setState({ status: "idle" });
      return;
    }
    const requestId = ++latestRequest.current;
    const controller = new AbortController();
    setState({ status: "loading" });

    loadRef.current(controller.signal).then(
      (data) => {
        if (requestId === latestRequest.current && !controller.signal.aborted) {
          setState({ status: "success", data });
        }
      },
      (error: unknown) => {
        if (requestId !== latestRequest.current || controller.signal.aborted) return;
        const message = error instanceof ApiError ? error.message : "Unexpected error while loading data.";
        setState({ status: "error", message });
      },
    );
    return () => controller.abort();
  }, [key, attempt]);

  const retry = useCallback(() => setAttempt((n) => n + 1), []);
  return [state, retry];
}
