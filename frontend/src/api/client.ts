import type {
  HealthResponse,
  IssuesResponse,
  MeetingDetail,
  MeetingListResponse,
  SummaryResponse,
} from "./types";

const REQUEST_TIMEOUT_MS = 10_000;

/** An error whose message is safe and useful to show to the user. */
export class ApiError extends Error {
  readonly status: number | undefined;

  constructor(message: string, status?: number) {
    super(message);
    this.status = status;
  }
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

// Minimal shape checks: enough to reject an HTML page or an unrelated JSON body
// instead of rendering garbage. The full contract is documented in /openapi.json.
const isHealth = (d: unknown): d is HealthResponse => isObject(d) && d.status === "ok" && isObject(d.settings);
const isSummary = (d: unknown): d is SummaryResponse =>
  isObject(d) && isObject(d.meetings) && isObject(d.filter_options) && isObject(d.issues);
const isMeetingList = (d: unknown): d is MeetingListResponse =>
  isObject(d) && Array.isArray(d.items) && isObject(d.pagination);
const isMeetingDetail = (d: unknown): d is MeetingDetail =>
  isObject(d) && typeof d.id === "string" && isObject(d.fields) && Array.isArray(d.source_records);
const isIssues = (d: unknown): d is IssuesResponse =>
  isObject(d) && Array.isArray(d.data_quality_warnings) && Array.isArray(d.processing_errors) &&
  Array.isArray(d.unprocessable_records);

function detailMessage(body: unknown): string | null {
  if (isObject(body) && typeof body.detail === "string") return body.detail;
  return null;
}

async function getJson<T>(path: string, signal: AbortSignal, isValid: (d: unknown) => d is T): Promise<T> {
  const timeout = AbortSignal.timeout(REQUEST_TIMEOUT_MS);
  let response: Response;
  try {
    response = await fetch(path, { signal: AbortSignal.any([signal, timeout]) });
  } catch (error) {
    if (signal.aborted) throw error; // cancelled by the caller: not a failure
    if (timeout.aborted) throw new ApiError("The backend did not respond in time.");
    throw new ApiError("Could not reach the backend. Is the API server running?");
  }

  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  if ([502, 503, 504].includes(response.status)) {
    throw new ApiError(detailMessage(body) ?? "Could not reach the backend. Is the API server running?",
      response.status);
  }
  if (!response.ok) {
    throw new ApiError(detailMessage(body) ?? `The backend responded with HTTP ${response.status}.`,
      response.status);
  }
  if (!isValid(body)) {
    throw new ApiError("The backend returned an unexpected response.", response.status);
  }
  return body;
}

export const api = {
  health: (signal: AbortSignal) => getJson("/api/health", signal, isHealth),
  summary: (signal: AbortSignal) => getJson("/api/summary", signal, isSummary),
  meetings: (query: string, signal: AbortSignal) =>
    getJson(`/api/meetings${query ? `?${query}` : ""}`, signal, isMeetingList),
  meeting: (id: string, signal: AbortSignal) =>
    getJson(`/api/meetings/${encodeURIComponent(id)}`, signal, isMeetingDetail),
  issues: (signal: AbortSignal) => getJson("/api/issues", signal, isIssues),
};
