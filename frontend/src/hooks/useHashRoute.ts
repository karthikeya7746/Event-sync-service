import { useCallback, useEffect, useState } from "react";

export type Route =
  | { view: "meetings"; meetingId: null }
  | { view: "meetings"; meetingId: string }
  | { view: "issues"; meetingId: null };

/** Routes live in the URL hash (#/meetings, #/meetings/<id>, #/issues), so the
 * browser Back button and links between related meetings work without a router. */
export function parseHash(hash: string): Route {
  const path = hash.replace(/^#\/?/, "");
  if (path === "issues") return { view: "issues", meetingId: null };
  const match = /^meetings\/(.+)$/.exec(path);
  if (match) return { view: "meetings", meetingId: decodeURIComponent(match[1]) };
  return { view: "meetings", meetingId: null };
}

export function meetingHash(id: string): string {
  return `#/meetings/${encodeURIComponent(id)}`;
}

export function useHashRoute(): [Route, (hash: string) => void] {
  const [route, setRoute] = useState<Route>(() => parseHash(window.location.hash));
  useEffect(() => {
    const onChange = () => setRoute(parseHash(window.location.hash));
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  const navigate = useCallback((hash: string) => {
    if (window.location.hash === hash) return;
    window.location.hash = hash;
  }, []);
  return [route, navigate];
}
