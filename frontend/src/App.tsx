import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api/client";
import { fetchAllFilteredMeetings } from "./api/fetchAllMeetings";
import { EMPTY_FILTERS, buildMeetingQuery, dateRangeError } from "./api/query";
import type { MeetingFilters as Filters, SortOrder } from "./api/query";
import type { MeetingListItem } from "./api/types";
import { CalendarView } from "./components/CalendarView";
import { ErrorMessage, LoadingMessage } from "./components/common";
import { IssuesView } from "./components/IssuesView";
import { MeetingDetailView } from "./components/MeetingDetailView";
import { MeetingFilters } from "./components/MeetingFilters";
import { MeetingTable, Pagination } from "./components/MeetingTable";
import { SummaryCards } from "./components/SummaryCards";
import { useApiResource } from "./hooks/useApiResource";
import { useDebouncedValue } from "./hooks/useDebouncedValue";
import { formatGeneratedAtUtc } from "./format";
import { meetingHash, useHashRoute } from "./hooks/useHashRoute";

export const SEARCH_DEBOUNCE_MS = 300;

type MeetingsViewMode = "grid" | "calendar";

function Icon({ name }: { name: "brand" | "meetings" | "issues" | "filter" | "calendar" | "grid" }) {
  const paths = {
    brand: (
      <>
        <rect x="3" y="5" width="18" height="16" rx="2" />
        <path d="M16 3v4M8 3v4M3 10h18" />
      </>
    ),
    meetings: (
      <>
        <circle cx="9" cy="8" r="3" />
        <path d="M3.5 19v-1.2A4.8 4.8 0 0 1 8.3 13h1.4a4.8 4.8 0 0 1 4.8 4.8V19z" />
        <path d="M15 5.3a3 3 0 0 1 0 5.8M16 13.2a4.8 4.8 0 0 1 4.5 4.8V19h-3.2" />
      </>
    ),
    issues: (
      <>
        <path d="M12 3 2.8 20h18.4L12 3Z" />
        <path d="M12 9v4m0 3h.01" />
      </>
    ),
    filter: (
      <>
        <path d="M4 6h16M7 12h10m-7 6h4" />
        <circle cx="8" cy="6" r="1.5" fill="currentColor" />
        <circle cx="15" cy="12" r="1.5" fill="currentColor" />
      </>
    ),
    calendar: (
      <>
        <rect x="3" y="5" width="18" height="16" rx="2" />
        <path d="M16 3v4M8 3v4M3 10h18M8 14h.01M12 14h.01M16 14h.01" />
      </>
    ),
    grid: (
      <>
        <rect x="3" y="3" width="8" height="8" rx="1" />
        <rect x="13" y="3" width="8" height="8" rx="1" />
        <rect x="3" y="13" width="8" height="8" rx="1" />
        <rect x="13" y="13" width="8" height="8" rx="1" />
      </>
    ),
  };
  return (
    <svg className="ui-icon" viewBox="0 0 24 24" aria-hidden="true" fill="none"
      stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
      {paths[name]}
    </svg>
  );
}

export default function App() {
  const [route, navigate] = useHashRoute();

  // ---- global data: health and summary are loaded once and never filtered ----
  const [health, retryHealth] = useApiResource("health", (signal) => api.health(signal));
  const [summary, retrySummary] = useApiResource("summary", (signal) => api.summary(signal));
  const [issuesOpened, setIssuesOpened] = useState(route.view === "issues");
  useEffect(() => {
    if (route.view === "issues") setIssuesOpened(true);
  }, [route.view]);
  const [issues, retryIssues] = useApiResource(issuesOpened ? "issues" : null, (signal) => api.issues(signal));

  // ---- meeting list: one filter state; any change returns to page 1 ----
  const [filters, setFilters] = useState<Filters>(EMPTY_FILTERS);
  const [searchText, setSearchText] = useState("");
  const [sort, setSort] = useState<SortOrder>("start");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [viewMode, setViewMode] = useState<MeetingsViewMode>("grid");
  const debouncedSearch = useDebouncedValue(searchText, SEARCH_DEBOUNCE_MS);

  const updateFilters = useCallback((changes: Partial<Filters>) => {
    setFilters((current) => ({ ...current, ...changes }));
    setPage(1);
  }, []);

  // The search box updates the filters only after typing pauses (fewer requests).
  const searchApplied = useRef(debouncedSearch);
  useEffect(() => {
    if (searchApplied.current === debouncedSearch) return;
    searchApplied.current = debouncedSearch;
    updateFilters({ q: debouncedSearch });
  }, [debouncedSearch, updateFilters]);

  const replaceFilters = useCallback((next: Partial<Filters>) => {
    setFilters({ ...EMPTY_FILTERS, ...next });
    setSearchText("");
    setPage(1);
  }, []);

  const dateError = dateRangeError(filters);
  const query = buildMeetingQuery(filters, sort, page, pageSize);
  // An invalid date range is never sent: the API would reject it anyway.
  const [meetings, retryMeetings] = useApiResource(dateError ? null : query, (signal) => api.meetings(query, signal));

  // Calendar needs every filtered meeting, not just the current Grid page.
  const calendarQueryKey = dateError || viewMode !== "calendar"
    ? null
    : `calendar:${buildMeetingQuery(filters, sort, 1, 100)}`;
  const [calendarItems, setCalendarItems] = useState<MeetingListItem[]>([]);
  const [calendarStatus, setCalendarStatus] = useState<"idle" | "loading" | "success" | "error">("idle");
  const [calendarError, setCalendarError] = useState<string | undefined>();
  const [calendarReload, setCalendarReload] = useState(0);

  useEffect(() => {
    if (!calendarQueryKey) return;
    const controller = new AbortController();
    setCalendarStatus("loading");
    setCalendarError(undefined);
    fetchAllFilteredMeetings(filters, sort, controller.signal)
      .then((items) => {
        if (controller.signal.aborted) return;
        setCalendarItems(items);
        setCalendarStatus("success");
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        const message = error instanceof Error ? error.message : "Could not load calendar meetings.";
        setCalendarError(message);
        setCalendarStatus("error");
      });
    return () => controller.abort();
  }, [calendarQueryKey, calendarReload, filters, sort]);

  // ---- navigation; focus returns to the meeting that was opened ----
  const lastOpened = useRef<string | null>(null);
  const listHeading = useRef<HTMLHeadingElement>(null);
  const openMeeting = useCallback((id: string) => {
    lastOpened.current = id;
    navigate(meetingHash(id));
  }, [navigate]);
  const closeMeeting = useCallback(() => navigate("#/meetings"), [navigate]);

  useEffect(() => {
    if (route.view !== "meetings" || route.meetingId !== null || lastOpened.current === null) return;
    const id = lastOpened.current;
    lastOpened.current = null;
    const button = document.querySelector<HTMLButtonElement>(`[data-meeting-id="${CSS.escape(id)}"]`);
    (button ?? listHeading.current)?.focus();
  }, [route]);

  const applySummaryFilter = useCallback((next: Partial<Filters>) => {
    replaceFilters(next);
    navigate("#/meetings");
    listHeading.current?.focus();
  }, [replaceFilters, navigate]);

  const timezone = health.status === "success" ? health.data.settings.default_timezone : null;
  const detailOpen = route.view === "meetings" && route.meetingId !== null;
  const earliestHint = summary.status === "success" ? summary.data.filter_options.earliest_date : null;

  return (
    <>
      <a href="#main" className="skip-link">Skip to content</a>
      <header className="app-header">
        <div className="brand-block">
          <div className="brand-mark"><Icon name="brand" /></div>
          <div className="brand-copy">
            <p className="brand-eyebrow">Sales workspace</p>
            <h1>Event Sync Service</h1>
            <p className="tagline">
              One clear view of client meetings across CRM and Calendar, with source provenance and visible conflicts.
            </p>
          </div>
        </div>
        <div className="connection" aria-live="polite">
          {health.status === "success" ? (
            <>
              <span className="ok">● Connected</span>
              <span>Times shown in <strong>{health.data.settings.default_timezone}</strong></span>
              <span className="muted">Data loaded {formatGeneratedAtUtc(health.data.generated_at)}</span>
            </>
          ) : health.status === "error" ? (
            <span className="error-text">✗ Backend unavailable</span>
          ) : (
            <span>Connecting…</span>
          )}
        </div>
      </header>

      <nav className="tabs" aria-label="Views">
        <a href="#/meetings" aria-current={route.view === "meetings" ? "page" : undefined}>
          <Icon name="meetings" /> Meetings
        </a>
        <a href="#/issues" aria-current={route.view === "issues" ? "page" : undefined}>
          <Icon name="issues" /> Data quality
        </a>
      </nav>

      <main id="main">
        {health.status === "error" && (
          <ErrorMessage title="Cannot reach the backend" message={health.message} onRetry={() => {
            retryHealth();
            retrySummary();
            retryMeetings();
            setCalendarReload((n) => n + 1);
          }} />
        )}

        {route.view === "issues" && (
          <IssuesView state={issues} onRetry={retryIssues} onOpenMeeting={openMeeting} />
        )}

        {detailOpen && (
          <MeetingDetailView meetingId={route.meetingId as string} timezone={timezone}
            onClose={closeMeeting} onOpenMeeting={openMeeting} />
        )}

        {/* The list stays mounted (hidden) while a meeting is open, so filters and page survive. */}
        <div hidden={route.view !== "meetings" || detailOpen}>
          <div className="meetings-layout">
            <aside className="summary-sidebar" aria-label="Meeting overview">
              <SummaryCards state={summary} onRetry={retrySummary} onFilter={applySummaryFilter}
                onShowIssues={() => navigate("#/issues")} />
            </aside>

            <section aria-labelledby="list-heading" className="workspace">
              <div className="workspace-heading">
                <div className="workspace-title">
                  <Icon name="meetings" />
                  <div>
                    <h2 id="list-heading" tabIndex={-1} ref={listHeading}>Meetings</h2>
                    <p className="workspace-subtitle">Unified client meetings with provenance and review flags</p>
                  </div>
                </div>
                <div className="view-switch" role="group" aria-label="Meetings view">
                  <button type="button" aria-pressed={viewMode === "calendar"} onClick={() => setViewMode("calendar")}>
                    <Icon name="calendar" /> Calendar
                  </button>
                  <button type="button" aria-pressed={viewMode === "grid"} onClick={() => setViewMode("grid")}>
                    <Icon name="grid" /> Grid
                  </button>
                </div>
              </div>

              {dateError ? null : viewMode === "calendar" ? (
                <>
                  {calendarStatus === "success" && (
                    <p className="result-count" aria-live="polite">
                      {calendarItems.length} meeting{calendarItems.length === 1 ? "" : "s"} match the current filters
                      (all pages). Open a meeting for match evidence, provenance and conflicts.
                    </p>
                  )}
                  <CalendarView
                    key={calendarQueryKey ?? "calendar"}
                    items={calendarItems}
                    status={calendarStatus}
                    errorMessage={calendarError}
                    onRetry={() => setCalendarReload((n) => n + 1)}
                    onOpen={openMeeting}
                    initialDateHint={earliestHint}
                  />
                </>
              ) : meetings.status === "loading" || meetings.status === "idle" ? (
                <LoadingMessage>Loading meetings…</LoadingMessage>
              ) : meetings.status === "error" ? (
                <ErrorMessage title="Meetings could not be loaded" message={meetings.message} onRetry={retryMeetings} />
              ) : meetings.data.pagination.total_items === 0 ? (
                <div className="empty">
                  <p>No meetings match the current search and filters.</p>
                  <button type="button" onClick={() => replaceFilters({})}>Reset filters</button>
                </div>
              ) : (
                <>
                  <p className="result-count" aria-live="polite">
                    {meetings.data.pagination.total_items} of {meetings.data.total_meetings} meetings
                    {meetings.data.pagination.total_items === meetings.data.total_meetings ? "" : " match the filters"}.
                    {" "}Open a meeting for match evidence, provenance and conflicts.
                  </p>
                  {meetings.data.items.length === 0 ? (
                    <div className="empty">
                      <p>This page is past the last page.</p>
                      <button type="button" onClick={() => setPage(1)}>Go to the first page</button>
                    </div>
                  ) : (
                    <MeetingTable items={meetings.data.items} onOpen={openMeeting} />
                  )}
                  <Pagination info={meetings.data.pagination} onPage={setPage} />
                </>
              )}
            </section>

            <aside className="filter-sidebar" aria-label="Meeting filters">
              <div className="filter-sidebar-heading">
                <Icon name="filter" />
                <div>
                  <h2>Find meetings</h2>
                  <p>Search and refine results</p>
                </div>
              </div>
              <MeetingFilters
                searchText={searchText} onSearchChange={setSearchText}
                filters={filters} onChange={updateFilters} onReset={() => replaceFilters({})}
                sort={sort} onSortChange={(s) => { setSort(s); setPage(1); }}
                pageSize={pageSize} onPageSizeChange={(n) => { setPageSize(n); setPage(1); }}
                options={summary.status === "success" ? summary.data.filter_options : null}
                dateError={dateError} />
            </aside>
          </div>
        </div>
      </main>

      <footer className="app-footer">
        <p>
          Read-only view of a CRM export and a Calendar export. Preferred sources decide which value is shown;
          they do not prove which source is correct. <a href="/docs">API documentation</a>
        </p>
      </footer>
    </>
  );
}
