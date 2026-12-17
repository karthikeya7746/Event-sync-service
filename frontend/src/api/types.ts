// Hand-written mirror of the backend response models (see /openapi.json).
// Keep in sync with backend/app/api/schemas.py and the models it reuses.

export type SourceName = "crm" | "calendar";
export type Composition = "matched" | "crm_only" | "calendar_only";
export type ClassificationValue = "internal" | "client" | "multi_client" | "unknown";
export type ClassificationBasis = "explicit" | "derived" | "heuristic" | "insufficient" | "conflicting";
export type Modality = "in_person" | "virtual" | "unknown";
export type Confidence = "high" | "medium";
export type Agreement =
  | "exact_match"
  | "compatible"
  | "minor_discrepancy"
  | "conflict"
  | "missing"
  | "not_compared";
export type ComponentStatus = "ok" | "not_implemented" | "error";

/** Any JSON value exactly as it appeared in a source file. */
export type JsonValue = string | number | boolean | null | JsonValue[] | { [key: string]: JsonValue };

// ---- health -------------------------------------------------------------------------------

export interface SourceSummary {
  source: SourceName;
  file: string;
  records_loaded: number;
  normalized: number;
  unprocessable: number;
  clean: number;
  with_warnings: number;
  with_errors: number;
  warning_count: number;
  error_count: number;
}

export interface HealthResponse {
  status: "ok";
  service: string;
  version: string;
  generated_at: string;
  components: Record<string, ComponentStatus>;
  settings: { default_timezone: string; internal_domains: string[] };
  sources: SourceSummary[];
}

// ---- summary ------------------------------------------------------------------------------

export interface SummaryResponse {
  generated_at: string;
  records: { total: number; processable: number; unprocessable: number; by_source: SourceSummary[] };
  meetings: {
    total: number;
    matched: number;
    crm_only: number;
    calendar_only: number;
    with_conflicts: number;
    with_possible_match: number;
    with_possible_duplicate: number;
    disputed_cancellations: number;
    by_classification: Record<string, number>;
  };
  field_findings: {
    conflicts: number;
    minor_discrepancies: number;
    by_field: Record<string, Record<string, number>>;
  };
  relationships: { possible_matches: number; duplicates: number };
  issues: { data_quality_warnings: number; processing_errors: number };
  matching: { confidence: Record<string, number> };
  filter_options: { owners: string[]; earliest_date: string | null; latest_date: string | null };
}

// ---- meeting list -------------------------------------------------------------------------

export interface MeetingListItem {
  id: string;
  title: string | null;
  client_name: string | null;
  client_company: string | null;
  relationship_owner: string | null;
  date: string | null;
  start_time: string | null;
  end_time: string | null;
  timezone: string | null;
  location: string | null;
  modality: Modality;
  status: string | null;
  status_disputed: boolean;
  classification: ClassificationValue;
  classification_basis: ClassificationBasis;
  composition: Composition;
  source_ids: { crm?: string | null; calendar?: string | null };
  match_score: number | null;
  match_confidence: Confidence | null;
  conflict_count: number;
  /** Field names with agreement "conflict" (e.g. start, location, status). */
  conflict_fields: string[];
  minor_discrepancy_count: number;
  warning_count: number;
  error_count: number;
  has_possible_match: boolean;
  has_possible_duplicate: boolean;
}

export interface PageInfo {
  page: number;
  page_size: number;
  total_items: number;
  total_pages: number;
}

export interface MeetingListResponse {
  items: MeetingListItem[];
  pagination: PageInfo;
  applied_filters: Record<string, unknown>;
  total_meetings: number;
}

// ---- meeting detail -----------------------------------------------------------------------

export interface SourceValue {
  raw: JsonValue;
  normalized?: JsonValue;
}

export interface ReconciledField {
  value: JsonValue;
  value_source: SourceName | null;
  preferred_source: SourceName | null;
  agreement: Agreement;
  needs_review: boolean;
  values: Partial<Record<SourceName, SourceValue>>;
  details?: Record<string, string>;
  note: string;
  disputed?: boolean;
  dispute_reason?: string | null;
}

export interface Signal {
  name: "participant" | "time" | "title" | "owner" | "location";
  weight: number;
  value: number | null;
  explanation: string;
  available: boolean;
  evidence: "supporting" | "partial" | "negative" | "unavailable";
}

export interface Check {
  name: string;
  passed: boolean;
  detail: string;
}

export interface PairScore {
  crm_key: string;
  calendar_key: string;
  crm_id: string | null;
  calendar_id: string | null;
  date_relation: "same_date" | "adjacent_date";
  record_type: "client" | "multi_party" | "no_client_identity";
  signals: Signal[];
  score: number;
  coverage: number;
  time_gap_minutes: number | null;
  band: "high" | "medium" | "possible" | "below_threshold";
  link_checks: Check[];
  eligibility_checks: Check[];
  meaningful: boolean;
  eligible: boolean;
}

export interface Competitor {
  record_key: string;
  source_id: string | null;
  score: number;
  eligible: boolean;
  margin: number;
}

export interface AcceptedMatch {
  pair: PairScore;
  confidence: Confidence;
  crm_competitors: Competitor[];
  calendar_competitors: Competitor[];
  explanation: string[];
}

export interface Issue {
  kind: "data_quality_warning" | "processing_error";
  code: string;
  source: SourceName;
  record_key: string;
  field?: string | null;
  raw_value?: JsonValue;
  message: string;
}

export interface RelationshipLink {
  relationship_id: string;
  kind: "possible_match" | "possible_duplicate";
  other_meeting_id: string;
  other_source_ids: (string | null)[];
  summary: string;
}

export interface PossibleMatchRelationship {
  relationship_id: string;
  record_keys: string[];
  source_ids: (string | null)[];
  meeting_ids: string[];
  pair: PairScore;
  reasons: string[];
}

export interface DuplicateRelationship {
  relationship_id: string;
  source: SourceName;
  record_keys: string[];
  source_ids: (string | null)[];
  certainty: "identical_content" | "candidate";
  rule: string;
  evidence: string[];
  differences: string[];
  explanation: string;
}

export interface SourceRecord {
  source: SourceName;
  record_key: string;
  source_id: string | null;
  position: number;
  raw: Record<string, JsonValue>;
}

export interface MeetingDetail {
  id: string;
  composition: Composition;
  source_records: SourceRecord[];
  match: AcceptedMatch | null;
  matching_note: string | null;
  classification: { value: ClassificationValue; basis: ClassificationBasis; evidence: string[] };
  fields: Record<string, ReconciledField>;
  links: RelationshipLink[];
  issues: Issue[];
  flags: {
    has_conflicts: boolean;
    status_disputed: boolean;
    has_possible_match: boolean;
    has_possible_duplicate: boolean;
    has_warnings: boolean;
    has_errors: boolean;
  };
  conflict_count: number;
  minor_discrepancy_count: number;
  possible_match_relationships: PossibleMatchRelationship[];
  duplicate_relationships: DuplicateRelationship[];
  related_meetings: MeetingListItem[];
}

// ---- issues ------------------------------------------------------------------------------------

export interface IssueEntry extends Issue {
  severity: "warning" | "error";
  source_id: string | null;
  meeting_id: string | null;
}

export interface UnprocessableEntry {
  source: SourceName;
  record_key: string;
  position: number;
  raw: JsonValue;
  issues: Issue[];
}

export interface IssuesResponse {
  data_quality_warnings: IssueEntry[];
  processing_errors: IssueEntry[];
  unprocessable_records: UnprocessableEntry[];
}
