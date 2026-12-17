import type {
  HealthResponse,
  IssuesResponse,
  MeetingDetail,
  MeetingListItem,
  MeetingListResponse,
  SummaryResponse,
} from "../api/types";

/** Synthetic fixtures for frontend tests. Not the supplied dataset. */

export const healthOk: HealthResponse = {
  status: "ok",
  service: "event-sync-service",
  version: "0.1.0",
  generated_at: "2025-03-15T12:00:00Z",
  components: {
    api: "ok",
    ingestion: "ok",
    normalization: "ok",
    matching: "ok",
    duplicate_detection: "ok",
    reconciliation: "ok",
  },
  settings: { default_timezone: "America/New_York", internal_domains: ["firma.com"] },
  sources: [
    {
      source: "crm",
      file: "crm_events.json",
      records_loaded: 2,
      normalized: 2,
      unprocessable: 0,
      clean: 2,
      with_warnings: 0,
      with_errors: 0,
      warning_count: 0,
      error_count: 0,
    },
    {
      source: "calendar",
      file: "calendar_events.json",
      records_loaded: 2,
      normalized: 2,
      unprocessable: 0,
      clean: 1,
      with_warnings: 1,
      with_errors: 0,
      warning_count: 1,
      error_count: 0,
    },
  ],
};

export const summaryOk: SummaryResponse = {
  generated_at: "2025-03-15T12:00:00Z",
  records: {
    total: 4,
    processable: 4,
    unprocessable: 0,
    by_source: healthOk.sources,
  },
  meetings: {
    total: 3,
    matched: 1,
    crm_only: 1,
    calendar_only: 1,
    with_conflicts: 1,
    with_possible_match: 1,
    with_possible_duplicate: 1,
    disputed_cancellations: 1,
    by_classification: { client: 2, internal: 1 },
  },
  field_findings: {
    conflicts: 1,
    minor_discrepancies: 2,
    by_field: { location: { conflict: 1 }, title: { minor_discrepancy: 2 } },
  },
  relationships: { possible_matches: 1, duplicates: 1 },
  issues: { data_quality_warnings: 2, processing_errors: 0 },
  matching: { confidence: { high: 1, medium: 0 } },
  filter_options: {
    owners: ["Alex Rivera", "Sam Okonkwo"],
    earliest_date: "2025-03-10",
    latest_date: "2025-03-20",
  },
};

export function listItem(overrides: Partial<MeetingListItem> = {}): MeetingListItem {
  return {
    id: "mtg_alpha",
    title: "Portfolio Review",
    client_name: "Jordan Lee",
    client_company: "North Peak",
    relationship_owner: "Alex Rivera",
    date: "2025-03-12",
    start_time: "10:00",
    end_time: "11:00",
    timezone: "America/New_York",
    location: "Conference Room A",
    modality: "in_person",
    status: "confirmed",
    status_disputed: false,
    classification: "client",
    classification_basis: "derived",
    composition: "matched",
    source_ids: { crm: "CRM-T1", calendar: "CAL-T1" },
    match_score: 92,
    match_confidence: "high",
    conflict_count: 0,
    conflict_fields: [],
    minor_discrepancy_count: 1,
    warning_count: 0,
    error_count: 0,
    has_possible_match: false,
    has_possible_duplicate: false,
    ...overrides,
  };
}

export function meetingList(
  items: MeetingListItem[],
  overrides: Partial<MeetingListResponse> = {},
): MeetingListResponse {
  return {
    items,
    pagination: {
      page: 1,
      page_size: 10,
      total_items: items.length,
      total_pages: items.length === 0 ? 0 : 1,
    },
    applied_filters: {},
    total_meetings: 3,
    ...overrides,
  };
}

export const disputedDetail: MeetingDetail = {
  id: "mtg_board",
  composition: "matched",
  source_records: [
    {
      source: "crm",
      record_key: "crm:CRM-T9",
      source_id: "CRM-T9",
      position: 0,
      raw: { crm_id: "CRM-T9", subject: "Board Prep", status: "Cancelled" },
    },
    {
      source: "calendar",
      record_key: "calendar:CAL-T9",
      source_id: "CAL-T9",
      position: 0,
      raw: { event_id: "CAL-T9", title: "Board Prep", status: "confirmed" },
    },
  ],
  match: {
    pair: {
      crm_key: "crm:CRM-T9",
      calendar_key: "calendar:CAL-T9",
      crm_id: "CRM-T9",
      calendar_id: "CAL-T9",
      date_relation: "same_date",
      record_type: "no_client_identity",
      signals: [
        {
          name: "participant",
          weight: 35,
          value: null,
          explanation: "No named client to compare.",
          available: false,
          evidence: "unavailable",
        },
        {
          name: "time",
          weight: 30,
          value: 1,
          explanation: "Both start at the same instant.",
          available: true,
          evidence: "supporting",
        },
        {
          name: "title",
          weight: 15,
          value: 0.9,
          explanation: "Titles share the words Board Prep.",
          available: true,
          evidence: "supporting",
        },
        {
          name: "owner",
          weight: 10,
          value: 1,
          explanation: "Owner matches the organizer.",
          available: true,
          evidence: "supporting",
        },
        {
          name: "location",
          weight: 10,
          value: 1,
          explanation: "Same room text.",
          available: true,
          evidence: "supporting",
        },
      ],
      score: 93.41,
      coverage: 65,
      time_gap_minutes: 0,
      band: "high",
      link_checks: [{ name: "same_date", passed: true, detail: "Same local date." }],
      eligibility_checks: [{ name: "minimum_score", passed: true, detail: "Score 93.41 ≥ 70." }],
      meaningful: true,
      eligible: true,
    },
    confidence: "high",
    crm_competitors: [],
    calendar_competitors: [],
    explanation: ["Auto-matched: eligible; mutual best; margin satisfied."],
  },
  matching_note: null,
  classification: {
    value: "internal",
    basis: "explicit",
    evidence: ["CRM meeting_type Internal"],
  },
  fields: {
    title: {
      value: "Board Prep",
      value_source: "calendar",
      preferred_source: "calendar",
      agreement: "exact_match",
      needs_review: false,
      values: {
        crm: { raw: "Board Prep", normalized: "board prep" },
        calendar: { raw: "Board Prep", normalized: "board prep" },
      },
      note: "Calendar value shown by display policy.",
    },
    status: {
      value: null,
      value_source: null,
      preferred_source: "crm",
      agreement: "conflict",
      needs_review: true,
      disputed: true,
      dispute_reason: "CRM says Cancelled; Calendar says confirmed. Neither is shown as definitive.",
      values: {
        crm: { raw: "Cancelled", normalized: "cancelled" },
        calendar: { raw: "confirmed", normalized: "confirmed" },
      },
      note: "Status disputed.",
    },
    location: {
      value: "HQ - Boardroom",
      value_source: "calendar",
      preferred_source: "calendar",
      agreement: "exact_match",
      needs_review: false,
      values: {
        crm: { raw: "HQ - Boardroom", normalized: { text: "hq boardroom", modality: "in_person" } },
        calendar: { raw: "HQ - Boardroom", normalized: { text: "hq boardroom", modality: "in_person" } },
      },
      note: "Both sources agree.",
    },
    start: {
      value: {
        date: "2025-03-19",
        time: "09:00",
        timezone: "America/New_York",
        time_known: true,
        timezone_assumed: true,
      },
      value_source: "calendar",
      preferred_source: "calendar",
      agreement: "exact_match",
      needs_review: false,
      values: {
        crm: {
          raw: "09:00",
          normalized: {
            local_date: "2025-03-19",
            wall_time: "09:00:00",
            timezone_assumed: true,
          },
        },
        calendar: {
          raw: "2025-03-19T09:00:00",
          normalized: {
            local_date: "2025-03-19",
            wall_time: "09:00:00",
            timezone_assumed: true,
          },
        },
      },
      note: "Both sources agree.",
    },
    relationship_owner: {
      value: "Alex Rivera",
      value_source: "crm",
      preferred_source: "crm",
      agreement: "not_compared",
      needs_review: false,
      values: { crm: { raw: "Alex Rivera", normalized: "alex rivera" } },
      note: "CRM-only field.",
    },
    organizer: {
      value: "alex.rivera@firma.com",
      value_source: "calendar",
      preferred_source: "calendar",
      agreement: "not_compared",
      needs_review: false,
      values: { calendar: { raw: "alex.rivera@firma.com", normalized: "alex.rivera@firma.com" } },
      note: "Calendar-only field.",
    },
    crm_notes: {
      value: "CANCELLED — rescheduled",
      value_source: "crm",
      preferred_source: "crm",
      agreement: "not_compared",
      needs_review: false,
      values: { crm: { raw: "CANCELLED — rescheduled", normalized: "CANCELLED — rescheduled" } },
      note: "CRM-only field.",
    },
    calendar_description: {
      value: "Prepare board pack",
      value_source: "calendar",
      preferred_source: "calendar",
      agreement: "not_compared",
      needs_review: false,
      values: { calendar: { raw: "Prepare board pack", normalized: "Prepare board pack" } },
      note: "Calendar-only field.",
    },
    client_name: {
      value: null,
      value_source: null,
      preferred_source: "crm",
      agreement: "missing",
      needs_review: false,
      values: { crm: { raw: null, normalized: null } },
      note: "No client named.",
    },
  },
  links: [],
  issues: [],
  flags: {
    has_conflicts: true,
    status_disputed: true,
    has_possible_match: false,
    has_possible_duplicate: false,
    has_warnings: false,
    has_errors: false,
  },
  conflict_count: 1,
  minor_discrepancy_count: 0,
  possible_match_relationships: [],
  duplicate_relationships: [],
  related_meetings: [],
};

/** Matched meeting with start + location conflicts; preferred Calendar values remain shown. */
export const logisticsConflictDetail: MeetingDetail = {
  ...disputedDetail,
  id: "mtg_summit",
  flags: {
    ...disputedDetail.flags,
    status_disputed: false,
    has_conflicts: true,
  },
  conflict_count: 2,
  classification: {
    value: "client",
    basis: "derived",
    evidence: ["CRM names a client"],
  },
  fields: {
    ...disputedDetail.fields,
    title: {
      value: "Summit Advisors - Portfolio Discussion",
      value_source: "calendar",
      preferred_source: "calendar",
      agreement: "minor_discrepancy",
      needs_review: false,
      values: {
        crm: { raw: "Portfolio Walkthrough", normalized: "portfolio walkthrough" },
        calendar: {
          raw: "Summit Advisors - Portfolio Discussion",
          normalized: "summit advisors portfolio discussion",
        },
      },
      note: "Calendar title shown by display policy.",
    },
    status: {
      value: "confirmed",
      value_source: "crm",
      preferred_source: "crm",
      agreement: "exact_match",
      needs_review: false,
      disputed: false,
      dispute_reason: null,
      values: {
        crm: { raw: "Confirmed", normalized: "confirmed" },
        calendar: { raw: "confirmed", normalized: "confirmed" },
      },
      note: "Both sources agree.",
    },
    location: {
      value: "Zoom - https://zoom.us/j/98765432100",
      value_source: "calendar",
      preferred_source: "calendar",
      agreement: "conflict",
      needs_review: true,
      values: {
        crm: {
          raw: "NYC Office - 30th Floor",
          normalized: { text_norm: "nyc office 30th floor", modality: "in_person" },
        },
        calendar: {
          raw: "Zoom - https://zoom.us/j/98765432100",
          normalized: { text_norm: "zoom", modality: "virtual", platform: "zoom" },
        },
      },
      note: "Calendar value shown (preferred source for location). Source preference is a display policy, not proof of correctness.",
      details: { modality: "differ" },
    },
    start: {
      value: {
        date: "2025-03-12",
        time: "15:00",
        timezone: "America/New_York",
        time_known: true,
        timezone_assumed: false,
      },
      value_source: "calendar",
      preferred_source: "calendar",
      agreement: "conflict",
      needs_review: true,
      values: {
        crm: {
          raw: { meeting_date: "2025-03-12", meeting_time: "14:00" },
          normalized: { timezone_assumed: true, wall_time: "14:00:00" },
        },
        calendar: {
          raw: "2025-03-12T19:00:00Z",
          normalized: {
            timezone_assumed: false,
            source_utc_offset: "+00:00",
            wall_time: "15:00:00",
          },
        },
      },
      note: "Start times differ by 60 minutes. The Calendar value was given with UTC offset +00:00. The CRM timestamp had no timezone; it was interpreted as America/New_York (configured default, not supplied by the source). Source preference is a display policy, not proof of correctness.",
      details: { gap_minutes: "60" },
    },
    client_name: {
      value: "Mark Johnson",
      value_source: "crm",
      preferred_source: "crm",
      agreement: "not_compared",
      needs_review: false,
      values: { crm: { raw: "Mark Johnson", normalized: "mark johnson" } },
      note: "CRM-only field.",
    },
  },
};

export const relatedDetail: MeetingDetail = {
  ...disputedDetail,
  id: "mtg_pinnacle_a",
  flags: {
    ...disputedDetail.flags,
    status_disputed: false,
    has_conflicts: false,
    has_possible_match: true,
    has_possible_duplicate: true,
  },
  conflict_count: 0,
  fields: {
    ...disputedDetail.fields,
    status: {
      value: "confirmed",
      value_source: "crm",
      preferred_source: "crm",
      agreement: "compatible",
      needs_review: false,
      disputed: false,
      dispute_reason: null,
      values: {
        crm: { raw: "Confirmed", normalized: "confirmed" },
        calendar: { raw: "confirmed", normalized: "confirmed" },
      },
      note: "Compatible lifecycle statuses.",
    },
    title: {
      value: "Investor Update - Pinnacle",
      value_source: "calendar",
      preferred_source: "calendar",
      agreement: "compatible",
      needs_review: false,
      values: {
        crm: { raw: "Investor Update", normalized: "investor update" },
        calendar: { raw: "Investor Update - Pinnacle", normalized: "investor update pinnacle" },
      },
      note: "Calendar title shown.",
    },
  },
  links: [
    {
      relationship_id: "pm_1",
      kind: "possible_match",
      other_meeting_id: "mtg_pinnacle_b",
      other_source_ids: ["CAL-T6"],
      summary: "Possible match with CAL-T6",
    },
    {
      relationship_id: "dup_1",
      kind: "possible_duplicate",
      other_meeting_id: "mtg_pinnacle_b",
      other_source_ids: ["CAL-T6"],
      summary: "Possible duplicate of CAL-T6",
    },
  ],
  possible_match_relationships: [
    {
      relationship_id: "pm_1",
      record_keys: ["crm:CRM-T5", "calendar:CAL-T6"],
      source_ids: ["CRM-T5", "CAL-T6"],
      meeting_ids: ["mtg_pinnacle_a", "mtg_pinnacle_b"],
      pair: disputedDetail.match!.pair,
      reasons: ["A stronger Calendar candidate already matched this CRM record."],
    },
  ],
  duplicate_relationships: [
    {
      relationship_id: "dup_1",
      source: "calendar",
      record_keys: ["calendar:CAL-T5", "calendar:CAL-T6"],
      source_ids: ["CAL-T5", "CAL-T6"],
      certainty: "candidate",
      rule: "same_organizer_overlapping_time_shared_attendee",
      evidence: ["Same organizer", "Shared external attendee", "Time ranges overlap"],
      differences: ["Start times differ by 30 minutes"],
      explanation: "Candidate duplicate; not merged.",
    },
  ],
  related_meetings: [
    listItem({
      id: "mtg_pinnacle_b",
      title: "Q1 Update - Pinnacle",
      composition: "calendar_only",
      date: "2025-03-17",
      start_time: "11:30",
    }),
  ],
};

export const issuesOk: IssuesResponse = {
  data_quality_warnings: [
    {
      kind: "data_quality_warning",
      code: "NONSTANDARD_DATE_FORMAT",
      source: "crm",
      record_key: "crm:CRM-T8",
      field: "meeting_date",
      raw_value: "03-15/2025",
      message: "Recovered an unambiguous non-ISO date.",
      severity: "warning",
      source_id: "CRM-T8",
      meeting_id: "mtg_alpha",
    },
    {
      kind: "data_quality_warning",
      code: "EMAIL_AT_NORMALIZED",
      source: "calendar",
      record_key: "calendar:CAL-T16",
      field: "attendees",
      raw_value: "raj.patel[at]atlasvc.com",
      message: "Normalized [at] to @ for matching only.",
      severity: "warning",
      source_id: "CAL-T16",
      meeting_id: null,
    },
  ],
  processing_errors: [],
  unprocessable_records: [
    {
      source: "crm",
      record_key: "crm~deadbeef",
      position: 99,
      raw: 42,
      issues: [
        {
          kind: "processing_error",
          code: "NOT_AN_OBJECT",
          source: "crm",
          record_key: "crm~deadbeef",
          message: "Array entry is not a JSON object.",
        },
      ],
    },
  ],
};

/** Build a JSON Response for fetch stubs. */
export function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}
