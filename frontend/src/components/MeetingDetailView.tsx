import { useEffect, useRef } from "react";
import type { ReactNode, RefObject } from "react";
import { api } from "../api/client";
import type { JsonValue, MeetingDetail, ReconciledField, SourceName } from "../api/types";
import {
  AGREEMENT_LABEL,
  CLASSIFICATION_LABEL,
  DISPUTED_LABEL,
  FIELD_LABEL,
  MODALITY_LABEL,
  SOURCE_LABEL,
  UNVERIFIED_CONFLICT_LABEL,
  formatFieldValue,
  formatRaw,
  formatTimezoneAssumption,
} from "../format";
import { useApiResource } from "../hooks/useApiResource";
import { AgreementBadge, CompositionBadge, ErrorMessage, JsonBlock, LoadingMessage, Missing } from "./common";
import { MatchEvidence } from "./MatchEvidence";
import { Relationships } from "./Relationships";

const SOURCES: SourceName[] = ["crm", "calendar"];
// Fields the two sources actually compare, then the single-source / role fields.
const PROVENANCE_ORDER = [
  "title", "start", "end", "location", "status", "classification", "client_name", "client_company",
  "relationship_owner", "organizer", "attendees", "is_recurring", "crm_notes", "calendar_description",
];

interface Props {
  meetingId: string;
  timezone: string | null;
  onClose: () => void;
  onOpenMeeting: (id: string) => void;
}

function modalityOf(field: ReconciledField | undefined): string | null {
  if (!field) return null;
  const sources = field.value_source ? [field.value_source] : SOURCES;
  for (const source of sources) {
    const normalized = field.values[source]?.normalized;
    if (normalized && typeof normalized === "object" && !Array.isArray(normalized)) {
      const modality = normalized.modality;
      if (modality === "in_person" || modality === "virtual") return MODALITY_LABEL[modality];
    }
  }
  return null;
}

/** Alternate source raw value for a logistics conflict (preferred value remains shown). */
function alternateSourceLine(field: ReconciledField): ReactNode {
  if (!field.value_source || field.agreement !== "conflict" || field.disputed) return null;
  const other: SourceName = field.value_source === "crm" ? "calendar" : "crm";
  const otherValue = field.values[other];
  if (!otherValue) return null;
  return (
    <div className="field-caution" role="note">
      Also recorded in {SOURCE_LABEL[other]}: <span className="wrap">{formatRaw(otherValue.raw)}</span>
    </div>
  );
}

/** A displayed value plus where it came from. Conflicts keep the preferred value but mark it unverified. */
function Shown({
  field,
  missingText,
  timezone,
}: {
  field: ReconciledField | undefined;
  missingText?: string;
  timezone?: string | null;
}) {
  if (!field) return <Missing />;
  if (field.disputed) return <span className="badge disputed">⚠ {DISPUTED_LABEL}</span>;
  const value = field.value;
  const text = typeof value === "string" && value in CLASSIFICATION_LABEL && field.preferred_source === null
    ? CLASSIFICATION_LABEL[value as keyof typeof CLASSIFICATION_LABEL] // derived classification field
    : formatFieldValue(value);
  if (text === null) return <Missing text={missingText} />;
  const logisticsConflict = field.agreement === "conflict" && !field.disputed;
  const tzNote = timezone !== undefined
    ? formatTimezoneAssumption(value as JsonValue, timezone)
    : null;
  return (
    <>
      <span className="wrap">{text}</span>
      {field.value_source && (
        <span className="source-tag">
          {logisticsConflict
            ? `preferred display from ${SOURCE_LABEL[field.value_source]} (not independently verified)`
            : `from ${SOURCE_LABEL[field.value_source]}`}
        </span>
      )}
      {logisticsConflict && (
        <div className="field-caution" role="note">
          ⚠ {UNVERIFIED_CONFLICT_LABEL}. Confirm before relying on this value.
        </div>
      )}
      {alternateSourceLine(field)}
      {tzNote && <div className="muted timezone-note">{tzNote}</div>}
    </>
  );
}

function SourceCell({ field, source }: { field: ReconciledField; source: SourceName }) {
  const value = field.values[source];
  if (!value) return <Missing text={`No ${SOURCE_LABEL[source]} record`} />;
  const shown = formatRaw(value.raw);
  return (
    <div>
      <span className="wrap">{value.raw === null ? <Missing text="Empty (null)" /> : shown}</span>
      <details className="inline-details">
        <summary>Original and normalized</summary>
        <JsonBlock label={`${SOURCE_LABEL[source]} original value`} value={value.raw} />
        <JsonBlock label={`${SOURCE_LABEL[source]} normalized value`} value={value.normalized} />
      </details>
    </div>
  );
}

function ReviewItems({ detail }: { detail: MeetingDetail }) {
  const entries = PROVENANCE_ORDER.map((name) => [name, detail.fields[name]] as const).filter(([, f]) => f);
  const conflicts = entries.filter(([, f]) => f.agreement === "conflict");
  const minor = entries.filter(([, f]) => f.agreement === "minor_discrepancy");
  return (
    <section aria-labelledby="review-heading">
      <h3 id="review-heading" className="detail-section-heading">
        <span className="detail-section-icon" aria-hidden="true">!</span>
        Review
      </h3>
      {conflicts.length === 0 ? (
        <p>No conflicts between the sources need review.</p>
      ) : (
        <ul className="conflict-list">
          {conflicts.map(([name, f]) => (
            <li key={name} className="conflict">
              <strong>⚠ {FIELD_LABEL[name] ?? name}: {f.disputed ? DISPUTED_LABEL : "conflict — review required"}</strong>
              <dl className="pairs">
                {SOURCES.map((source) => (
                  <div key={source}>
                    <dt>{SOURCE_LABEL[source]}</dt>
                    <dd className="wrap">{f.values[source] ? formatRaw(f.values[source]?.raw) : <Missing />}</dd>
                  </div>
                ))}
                <div>
                  <dt>Shown</dt>
                  <dd>
                    {f.disputed
                      ? "No single value (disputed)"
                      : (
                        <>
                          {formatFieldValue(f.value) ?? <Missing />}
                          {!f.disputed && f.agreement === "conflict" && (
                            <div className="field-caution">⚠ {UNVERIFIED_CONFLICT_LABEL}</div>
                          )}
                        </>
                      )}
                  </dd>
                </div>
              </dl>
              <p>{f.disputed && f.dispute_reason ? f.dispute_reason : f.note}</p>
            </li>
          ))}
        </ul>
      )}
      {minor.length > 0 && (
        <>
          <h4>Informational differences (no review needed)</h4>
          <ul>
            {minor.map(([name, f]) => (
              <li key={name}>
                <span aria-hidden="true">△ </span><strong>{FIELD_LABEL[name] ?? name}:</strong>{" "}
                {SOURCES.map((s) => `${SOURCE_LABEL[s]} "${formatRaw(f.values[s]?.raw)}"`).join(" vs ")}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

function ProvenanceTable({ detail, timezone }: { detail: MeetingDetail; timezone: string | null }) {
  const names = [...PROVENANCE_ORDER, ...Object.keys(detail.fields).filter((n) => !PROVENANCE_ORDER.includes(n))]
    .filter((name) => detail.fields[name]);
  return (
    <section aria-labelledby="provenance-heading">
      <h3 id="provenance-heading" className="detail-section-heading">
        <span className="detail-section-icon" aria-hidden="true">≡</span>
        Field provenance
      </h3>
      <p className="hint">
        For every field: the value shown, which source it came from, both sources' values (original and
        normalized), and how they compare. The preferred source decides which value is <em>shown</em>; it does
        not establish which source is correct.
      </p>
      <div className="table-scroll" tabIndex={0} aria-label="Field provenance table">
        <table className="provenance">
          <thead>
            <tr>
              <th scope="col">Field</th>
              <th scope="col">Shown value</th>
              <th scope="col">CRM</th>
              <th scope="col">Calendar</th>
              <th scope="col">Comparison</th>
            </tr>
          </thead>
          <tbody>
            {names.map((name) => {
              const f = detail.fields[name];
              return (
                <tr key={name} className={f.agreement === "conflict" ? "row-conflict" : undefined}>
                  <th scope="row">{FIELD_LABEL[name] ?? name}</th>
                  <td><Shown field={f} timezone={name === "start" || name === "end" ? timezone : undefined} /></td>
                  {SOURCES.map((source) => <td key={source}><SourceCell field={f} source={source} /></td>)}
                  <td>
                    <AgreementBadge agreement={f.agreement} />
                    <p className="note">{f.disputed && f.dispute_reason ? f.dispute_reason : f.note}</p>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="hint">
        {Object.values(AGREEMENT_LABEL).map((a) => `${a.symbol} ${a.text}: ${a.help}`).join(" ")}
      </p>
    </section>
  );
}

function Overview({ detail, timezone }: { detail: MeetingDetail; timezone: string | null }) {
  const f = detail.fields;
  const ids = detail.source_records.map((r) => `${SOURCE_LABEL[r.source]} ${r.source_id ?? r.record_key}`);
  const rows: [string, ReactNode][] = [
    ["Client", <Shown field={f.client_name} missingText="Not named" />],
    ["Company", <Shown field={f.client_company} />],
    ["Relationship owner (CRM)", <Shown field={f.relationship_owner} />],
    ["Organizer (Calendar)", <Shown field={f.organizer} />],
    ["Attendees (Calendar)", <Shown field={f.attendees} />],
    [`Start (${timezone ?? "local time"})`, <Shown field={f.start} timezone={timezone} />],
    ["End", <Shown field={f.end} timezone={timezone} />],
    ["Location", <>
      <Shown field={f.location} />
      {modalityOf(f.location) && <span className="muted"> · {modalityOf(f.location)}</span>}
    </>],
    ["Status", <Shown field={f.status} missingText="Unknown" />],
    ["Classification", <>{CLASSIFICATION_LABEL[detail.classification.value]}
      <span className="muted"> ({detail.classification.basis})</span></>],
    ["Recurring", <Shown field={f.is_recurring} missingText="Not stated" />],
    ["CRM notes", <Shown field={f.crm_notes} missingText="None" />],
    ["Calendar description", <Shown field={f.calendar_description} missingText="None" />],
    ["Source records", <>{ids.join(" · ")}</>],
  ];
  return (
    <section aria-labelledby="overview-heading">
      <h3 id="overview-heading" className="detail-section-heading">
        <span className="detail-section-icon" aria-hidden="true">i</span>
        Overview
      </h3>
      <dl className="overview">
        {rows.map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      {detail.matching_note && <p className="hint">Not matched: {detail.matching_note}</p>}
    </section>
  );
}

function IssuesForMeeting({ detail }: { detail: MeetingDetail }) {
  return (
    <section aria-labelledby="meeting-issues-heading">
      <h3 id="meeting-issues-heading">Data-quality issues in the source records</h3>
      <p className="hint">Problems found while reading the source data. These are not cross-source conflicts.</p>
      {detail.issues.length === 0 ? <p>None.</p> : (
        <ul>
          {detail.issues.map((issue, i) => (
            <li key={`${issue.record_key}-${issue.code}-${i}`}>
              <strong>{issue.kind === "processing_error" ? "Error" : "Warning"}</strong>{" "}
              <code>{issue.code}</code> · {SOURCE_LABEL[issue.source]} {issue.field ? `field "${issue.field}"` : ""}:{" "}
              {issue.message}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function MeetingDetailView({ meetingId, timezone, onClose, onOpenMeeting }: Props) {
  const [state, retry] = useApiResource(meetingId, (signal) => api.meeting(meetingId, signal));
  const headingRef = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    if (state.status === "success") headingRef.current?.focus();
  }, [state.status, meetingId]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <article className="detail" aria-labelledby="detail-heading">
      <button type="button" className="back" onClick={onClose}>← Back to meetings</button>
      {state.status === "loading" || state.status === "idle" ? (
        <LoadingMessage>Loading meeting details…</LoadingMessage>
      ) : state.status === "error" ? (
        <ErrorMessage title="This meeting could not be loaded" message={state.message} onRetry={retry} />
      ) : (
        <DetailBody detail={state.data} timezone={timezone} headingRef={headingRef} onOpenMeeting={onOpenMeeting} />
      )}
    </article>
  );
}

function DetailBody({ detail, timezone, headingRef, onOpenMeeting }: {
  detail: MeetingDetail;
  timezone: string | null;
  headingRef: RefObject<HTMLHeadingElement | null>;
  onOpenMeeting: (id: string) => void;
}) {
  const title = formatFieldValue(detail.fields.title?.value as JsonValue) ?? "Untitled meeting";
  return (
    <>
      <header className="detail-header">
        <h2 id="detail-heading" tabIndex={-1} ref={headingRef}>{title}</h2>
        <p>
          <CompositionBadge composition={detail.composition} />{" "}
          {detail.flags.status_disputed && <span className="badge disputed">⚠ {DISPUTED_LABEL}</span>}{" "}
          {detail.conflict_count > 0 && (
            <span className="badge review">⚠ {detail.conflict_count} conflict{detail.conflict_count === 1 ? "" : "s"}</span>
          )}
        </p>
        <p className="muted">Meeting ID <code>{detail.id}</code></p>
      </header>
      <Overview detail={detail} timezone={timezone} />
      <ReviewItems detail={detail} />
      <ProvenanceTable detail={detail} timezone={timezone} />
      <MatchEvidence detail={detail} />
      <Relationships detail={detail} onOpenMeeting={onOpenMeeting} />
      <IssuesForMeeting detail={detail} />
      <section aria-labelledby="raw-heading">
        <h3 id="raw-heading">Original source records</h3>
        {detail.source_records.map((record) => (
          <details key={record.record_key}>
            <summary>{SOURCE_LABEL[record.source]} record {record.source_id ?? record.record_key} (raw JSON)</summary>
            <JsonBlock label={`${SOURCE_LABEL[record.source]} raw record`} value={record.raw} />
          </details>
        ))}
      </section>
    </>
  );
}
