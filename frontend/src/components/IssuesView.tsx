import { useState } from "react";
import type { IssueEntry, IssuesResponse, SourceName } from "../api/types";
import { SOURCE_LABEL, formatRaw } from "../format";
import type { ResourceState } from "../hooks/useApiResource";
import { ErrorMessage, Field, JsonBlock, LoadingMessage, Missing } from "./common";

interface Props {
  state: ResourceState<IssuesResponse>;
  onRetry: () => void;
  onOpenMeeting: (id: string) => void;
}

type SeverityFilter = "" | "warning" | "error";

/** Data-quality diagnostics from GET /api/issues. Client-side filtering only narrows
 * this already-complete list (the endpoint has no server-side filters). */
export function IssuesView({ state, onRetry, onOpenMeeting }: Props) {
  const [severity, setSeverity] = useState<SeverityFilter>("");
  const [source, setSource] = useState<SourceName | "">("");

  if (state.status === "loading" || state.status === "idle") return <LoadingMessage>Loading diagnostics…</LoadingMessage>;
  if (state.status === "error") {
    return <ErrorMessage title="Diagnostics are unavailable" message={state.message} onRetry={onRetry} />;
  }
  const all: IssueEntry[] = [...state.data.processing_errors, ...state.data.data_quality_warnings];
  const shown = all.filter((i) => (!severity || i.severity === severity) && (!source || i.source === source));
  const unprocessable = state.data.unprocessable_records;

  return (
    <section aria-labelledby="issues-heading" className="issues">
      <div className="issues-title">
        <div className="issues-title-icon" aria-hidden="true">
          <svg className="ui-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
            strokeLinecap="round" strokeLinejoin="round">
            <path d="M12 3 2.8 20h18.4L12 3Z" />
            <path d="M12 9v4m0 3h.01" />
          </svg>
        </div>
        <div>
          <h2 id="issues-heading">Data-quality diagnostics</h2>
          <p>Source-record warnings and errors from ingestion</p>
        </div>
      </div>
      <p className="hint">
        Problems found while reading each source record (for example a malformed date or email). These are
        <strong> not</strong> conflicts between the CRM and the Calendar; conflicts are shown on each meeting.
        Warnings: the value was still used. Errors: a value or record could not be used.
      </p>
      <div className="filter-row">
        <Field id="issue-severity" label="Severity">
          <select id="issue-severity" value={severity} onChange={(e) => setSeverity(e.target.value as SeverityFilter)}>
            <option value="">All</option>
            <option value="error">Errors</option>
            <option value="warning">Warnings</option>
          </select>
        </Field>
        <Field id="issue-source" label="Source">
          <select id="issue-source" value={source} onChange={(e) => setSource(e.target.value as SourceName | "")}>
            <option value="">All</option>
            <option value="crm">CRM</option>
            <option value="calendar">Calendar</option>
          </select>
        </Field>
        <p className="result-count" aria-live="polite">
          {shown.length} of {all.length} issue{all.length === 1 ? "" : "s"}
        </p>
      </div>

      {all.length === 0 ? <p>No data-quality issues were found.</p> : shown.length === 0 ? (
        <p>No issues match these filters.</p>
      ) : (
        <div className="table-scroll" tabIndex={0} aria-label="Data-quality issues table">
          <table className="issues-table">
            <thead>
              <tr>
                <th scope="col">Severity</th>
                <th scope="col">Source record</th>
                <th scope="col">Field</th>
                <th scope="col">Code</th>
                <th scope="col">Original value</th>
                <th scope="col">Explanation</th>
                <th scope="col">Meeting</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((issue, i) => (
                <tr key={`${issue.record_key}-${issue.code}-${issue.field ?? ""}-${i}`}>
                  <td className={issue.severity === "error" ? "severity-error" : "severity-warning"}>
                    {issue.severity === "error" ? "✗ Error" : "△ Warning"}
                  </td>
                  <td>{SOURCE_LABEL[issue.source]} {issue.source_id ?? <Missing text="(no ID)" />}</td>
                  <td>{issue.field ?? <Missing text="—" />}</td>
                  <td><code>{issue.code}</code></td>
                  <td className="wrap"><code>{formatRaw(issue.raw_value)}</code></td>
                  <td className="wrap">{issue.message}</td>
                  <td>
                    {issue.meeting_id ? (
                      <button type="button" className="link-button" onClick={() => onOpenMeeting(issue.meeting_id as string)}>
                        Open meeting
                      </button>
                    ) : <Missing text="No meeting (unprocessable)" />}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <h3>Unprocessable source entries</h3>
      {unprocessable.length === 0 ? (
        <p>None: every entry in both files could be processed.</p>
      ) : (
        <ul className="unprocessable">
          {unprocessable.map((entry) => (
            <li key={entry.record_key}>
              <strong>{SOURCE_LABEL[entry.source]} file, entry #{entry.position + 1}</strong>
              <ul>{entry.issues.map((i) => <li key={i.code}><code>{i.code}</code>: {i.message}</li>)}</ul>
              <JsonBlock label="Original entry" value={entry.raw} />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
