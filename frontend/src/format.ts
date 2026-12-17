import type { Agreement, ClassificationValue, Composition, JsonValue, Modality, SourceName } from "./api/types";

export const SOURCE_LABEL: Record<SourceName, string> = { crm: "CRM", calendar: "Calendar" };

export const COMPOSITION_LABEL: Record<Composition, string> = {
  matched: "CRM + Calendar",
  crm_only: "CRM only",
  calendar_only: "Calendar only",
};

export const CLASSIFICATION_LABEL: Record<ClassificationValue, string> = {
  internal: "Internal",
  client: "Client",
  multi_client: "Multi-client",
  unknown: "Unknown",
};

export const MODALITY_LABEL: Record<Modality, string> = {
  in_person: "In person",
  virtual: "Virtual",
  unknown: "Unknown modality",
};

/** Agreement categories decided by the backend; the frontend only labels them. */
export const AGREEMENT_LABEL: Record<Agreement, { text: string; symbol: string; help: string }> = {
  exact_match: { text: "Agree", symbol: "✓", help: "Both sources give the same value." },
  compatible: {
    text: "Compatible",
    symbol: "≈",
    help: "Same meaning written differently, or one source is more specific.",
  },
  minor_discrepancy: {
    text: "Minor difference",
    symbol: "△",
    help: "A small difference shown for information; no review needed.",
  },
  conflict: { text: "Conflict — review required", symbol: "⚠", help: "The sources contradict each other." },
  missing: {
    text: "Missing in a source",
    symbol: "∅",
    help: "One source has no usable value, so the values could not be compared. Not a conflict.",
  },
  not_compared: {
    text: "Not compared",
    symbol: "–",
    help: "The field exists in one source only, or describes a different role.",
  },
};

export const FIELD_LABEL: Record<string, string> = {
  title: "Title",
  start: "Start",
  end: "End",
  location: "Location",
  status: "Status",
  classification: "Classification",
  client_name: "Client",
  client_company: "Company",
  relationship_owner: "Relationship owner (CRM)",
  organizer: "Organizer (Calendar)",
  attendees: "Attendees",
  crm_notes: "CRM notes",
  calendar_description: "Calendar description",
  is_recurring: "Recurring",
};

export function capitalize(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export const DISPUTED_LABEL = "Disputed — review required";

/** Preferred logistics value is shown for usability, but is not independently verified. */
export const UNVERIFIED_CONFLICT_LABEL = "Unverified — sources conflict";

const CONFLICT_FIELD_LABEL: Record<string, string> = {
  start: "start time",
  location: "location",
  status: "status",
  classification: "classification",
  title: "title",
  end: "end time",
};

/** Human-readable conflict field list for the meeting table. */
export function conflictFieldLabels(fields: string[]): string[] {
  return fields.map((name) => CONFLICT_FIELD_LABEL[name] ?? name);
}

/** Status shown in lists and headers. A dispute is never displayed as "unknown". */
export function statusLabel(status: string | null, disputed: boolean): string {
  if (disputed) return DISPUTED_LABEL;
  if (!status) return "Unknown";
  return capitalize(status);
}

function isRecord(value: JsonValue | undefined): value is { [key: string]: JsonValue } {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** Human-readable form of a reconciled field value (start/end objects, lists, booleans). */
export function formatFieldValue(value: JsonValue | undefined): string | null {
  if (value === null || value === undefined || value === "") return null;
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (Array.isArray(value)) return value.length ? value.map((v) => formatFieldValue(v) ?? "—").join(", ") : null;
  if (isRecord(value) && "date" in value) {
    const date = typeof value.date === "string" ? value.date : null;
    const time = typeof value.time === "string" ? value.time : null;
    if (!date) return null;
    return time ? `${date} ${time}` : `${date} (time unknown)`;
  }
  if (isRecord(value)) return JSON.stringify(value);
  return String(value);
}

/** Extra timezone wording for a start/end display object (never invents a zone). */
export function formatTimezoneAssumption(
  value: JsonValue | undefined,
  configuredTimezone: string | null,
): string | null {
  if (!isRecord(value) || typeof value.timezone !== "string") return null;
  const zone = value.timezone;
  if (value.timezone_assumed === true) {
    const configured = configuredTimezone ?? zone;
    return `Interpreted as ${zone} using the configured default (${configured}); the source did not supply a timezone.`;
  }
  return `Timezone ${zone} was supplied by the source (explicit offset or Z).`;
}

/** Compact JSON for an original source value (strings shown without quotes). */
export function formatRaw(value: JsonValue | undefined): string {
  if (value === undefined) return "(not present)";
  if (typeof value === "string") return value === "" ? '"" (empty text)' : value;
  return JSON.stringify(value);
}

export function formatDateTime(date: string | null, time: string | null): string | null {
  if (!date) return null;
  return time ? `${date} · ${time}` : `${date} · time unknown`;
}

/** Up to two decimals, without trailing zeros (74.9, not 74.90). */
export function formatScore(score: number): string {
  return String(Number(score.toFixed(2)));
}

/** Show a pipeline timestamp in UTC. Do not convert it with the browser's local timezone. */
export function formatGeneratedAtUtc(iso: string): string {
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
  return `${parsed.toISOString().replace(/\.\d{3}Z$/, "Z")} (UTC)`;
}
