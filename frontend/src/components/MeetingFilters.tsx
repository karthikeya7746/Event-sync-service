import type { MeetingFilters as Filters, SortOrder, TriState } from "../api/query";
import { activeFilterCount } from "../api/query";
import type { SummaryResponse } from "../api/types";
import { Field } from "./common";

interface Props {
  searchText: string;
  onSearchChange: (text: string) => void;
  filters: Filters;
  onChange: (changes: Partial<Filters>) => void;
  onReset: () => void;
  sort: SortOrder;
  onSortChange: (sort: SortOrder) => void;
  pageSize: number;
  onPageSizeChange: (size: number) => void;
  options: SummaryResponse["filter_options"] | null;
  dateError: string | null;
}

function TriStateSelect({ id, label, value, onChange }: {
  id: string; label: string; value: TriState; onChange: (value: TriState) => void;
}) {
  return (
    <Field id={id} label={label}>
      <select id={id} value={value} onChange={(e) => onChange(e.target.value as TriState)}>
        <option value="">Any</option>
        <option value="true">Yes</option>
        <option value="false">No</option>
      </select>
    </Field>
  );
}

export function MeetingFilters(props: Props) {
  const { filters, onChange, options } = props;
  const advancedCount = activeFilterCount({ ...filters, q: "", composition: "", status: "", has_conflicts: "" });
  const anyActive = activeFilterCount(filters) > 0 || props.searchText.trim() !== "";

  return (
    <form className="filters" role="search" aria-label="Filter meetings" onSubmit={(e) => e.preventDefault()}>
      <div className="filter-row">
        <Field id="filter-q" label="Search" className="field-search">
          <input id="filter-q" type="search" value={props.searchText} maxLength={200}
            placeholder="Title, client, company, owner, attendee, location or record ID"
            onChange={(e) => props.onSearchChange(e.target.value)} />
        </Field>
        <Field id="filter-composition" label="Sources">
          <select id="filter-composition" value={filters.composition}
            onChange={(e) => onChange({ composition: e.target.value as Filters["composition"] })}>
            <option value="">All</option>
            <option value="matched">CRM + Calendar</option>
            <option value="crm_only">CRM only</option>
            <option value="calendar_only">Calendar only</option>
          </select>
        </Field>
        <Field id="filter-status" label="Status">
          <select id="filter-status" value={filters.status}
            onChange={(e) => onChange({ status: e.target.value as Filters["status"] })}>
            <option value="">Any</option>
            <option value="disputed">Disputed — review required</option>
            <option value="scheduled">Scheduled</option>
            <option value="confirmed">Confirmed</option>
            <option value="tentative">Tentative</option>
            <option value="completed">Completed</option>
            <option value="cancelled">Cancelled</option>
            <option value="unknown">Unknown (no status)</option>
          </select>
        </Field>
        <TriStateSelect id="filter-conflicts" label="Has conflicts" value={filters.has_conflicts}
          onChange={(v) => onChange({ has_conflicts: v })} />
      </div>

      <details className="advanced">
        <summary>More filters{advancedCount > 0 ? ` (${advancedCount} active)` : ""}</summary>
        <div className="filter-row">
          <Field id="filter-classification" label="Classification">
            <select id="filter-classification" value={filters.classification}
              onChange={(e) => onChange({ classification: e.target.value as Filters["classification"] })}>
              <option value="">Any</option>
              <option value="client">Client</option>
              <option value="multi_client">Multi-client</option>
              <option value="internal">Internal</option>
              <option value="unknown">Unknown</option>
            </select>
          </Field>
          <Field id="filter-owner" label="Relationship owner">
            <select id="filter-owner" value={filters.owner} onChange={(e) => onChange({ owner: e.target.value })}>
              <option value="">Any</option>
              {(options?.owners ?? []).map((owner) => <option key={owner} value={owner}>{owner}</option>)}
            </select>
          </Field>
          <Field id="filter-from" label="From date">
            <input id="filter-from" type="date" value={filters.date_from}
              min={options?.earliest_date ?? undefined} max={filters.date_to || options?.latest_date || undefined}
              aria-invalid={props.dateError ? true : undefined} aria-describedby={props.dateError ? "date-error" : undefined}
              onChange={(e) => onChange({ date_from: e.target.value })} />
          </Field>
          <Field id="filter-to" label="To date">
            <input id="filter-to" type="date" value={filters.date_to}
              min={filters.date_from || options?.earliest_date || undefined} max={options?.latest_date ?? undefined}
              aria-invalid={props.dateError ? true : undefined} aria-describedby={props.dateError ? "date-error" : undefined}
              onChange={(e) => onChange({ date_to: e.target.value })} />
          </Field>
          <Field id="filter-confidence" label="Match confidence">
            <select id="filter-confidence" value={filters.confidence}
              onChange={(e) => onChange({ confidence: e.target.value as Filters["confidence"] })}>
              <option value="">Any</option>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="none">Not matched (single source)</option>
            </select>
          </Field>
          <TriStateSelect id="filter-possible" label="Has possible match" value={filters.has_possible_match}
            onChange={(v) => onChange({ has_possible_match: v })} />
          <TriStateSelect id="filter-duplicate" label="Has possible duplicate" value={filters.has_duplicate}
            onChange={(v) => onChange({ has_duplicate: v })} />
          <TriStateSelect id="filter-issues" label="Has data-quality issues" value={filters.has_issues}
            onChange={(v) => onChange({ has_issues: v })} />
        </div>
        {options?.earliest_date && options.latest_date && (
          <p className="hint">Meetings in the data range from {options.earliest_date} to {options.latest_date}.</p>
        )}
      </details>

      {props.dateError && <p id="date-error" className="field-error" role="alert">{props.dateError}</p>}

      <div className="filter-row filter-actions">
        <Field id="sort" label="Sort by">
          <select id="sort" value={props.sort} onChange={(e) => props.onSortChange(e.target.value as SortOrder)}>
            <option value="start">Date (oldest first)</option>
            <option value="-start">Date (newest first)</option>
            <option value="title">Title (A–Z)</option>
          </select>
        </Field>
        <Field id="page-size" label="Per page">
          <select id="page-size" value={props.pageSize}
            onChange={(e) => props.onPageSizeChange(Number(e.target.value))}>
            {[10, 25, 50].map((size) => <option key={size} value={size}>{size}</option>)}
          </select>
        </Field>
        <button type="button" className="btn-primary" onClick={props.onReset} disabled={!anyActive}>
          Reset filters
        </button>
      </div>
    </form>
  );
}
