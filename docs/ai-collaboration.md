# AI-assisted development

The assessment encourages AI assistance and asks for documentation of brainstorming and planning. This note summarizes how that support was used.

Claude Code and Cursor were the primary implementation tools. ChatGPT supported brainstorming, design discussion and technical review. I reviewed AI-generated proposals and implementation decisions before accepting them into the project.

---

## Understanding the Problem

Before starting the implementation, I used AI assistance to
understand the requirements and analyze the two JSON files.
I identified several challenges in the data:

- The CRM and Calendar records do not share a common meeting ID.
- Meeting titles, times and locations can differ between the
  two sources.
- Some meetings exist in only one source.
- Summit Advisors has different meeting locations in both sources.
- Crestview has timestamps in different timezone formats.
- Pinnacle Group has two potential Calendar matches for the
  same CRM meeting.
- Atlas contains an incorrectly formatted date and an email
  address with `[at]` instead of `@`.

I also separated the actual assessment requirements from
the decisions I needed to make during implementation.

The main requirements were to read both JSON files, match
and combine meetings, build a REST API and a frontend, show
where the information comes from, highlight conflicts,
provide a single-command setup, and document the approach,
AI usage and time spent.

Since some details were not specified, I decided to use
static JSON files, keep the application read-only, assume
`America/New_York` for timestamps without timezone information,
and treat `firma.com` as the internal company email domain.

---

## Brainstorming and evaluating alternatives

Design discussions compared several directions before implementation:

- Application architecture: server-rendered HTML versus FastAPI plus React
- Technology selection: Python/FastAPI for the API and React/TypeScript for the UI
- Data storage: SQLite or PostgreSQL versus in-memory results after startup
- Meeting matching: exact IDs, title-only fuzzy matching, weighted multi-signal scoring, and LLM-assisted resolution
- Competing candidates: greedy assignment versus mutual-best with a margin versus global bipartite matching
- Conflict resolution: always trust CRM or Calendar versus field-level display preferences
- Deployment: separate frontend and backend services versus a single Docker image

I selected deterministic weighted matching, mutual-best assignment, field-level reconciliation, in-memory startup processing and a single Docker image. Those choices fit a static, read-only assessment with reproducible local runs. Detailed reasoning and trade-offs are in [design-decisions.md](design-decisions.md).

---

## Architecture and implementation planning

AI assistance helped plan a modular processing pipeline:

Ingestion → Normalization → Matching → Duplicate detection → Reconciliation → REST API → Frontend

Implementation was divided into manageable components and validated incrementally: project skeleton and Docker first, then normalization, matching, reconciliation, API and UI. Each stage was checked against tests and the supplied datasets before moving on. AI assistance was particularly useful for listing edge cases, drafting eligibility rules and expanding tests around malformed values, competing candidates and disputed status.

---

## Engineering review and refinements

Later reviews tightened behaviour without changing the core matching weights:

- Conservative handling of ambiguous internal meetings, including a title-similarity gate (≥ 0.50) so unrelated internals that share owner, time and room are not merged automatically
- Preserving conflicting values and unknown classifications rather than treating disagreement as agreement
- Safer handling of malformed input so invalid location URL syntax does not crash normalization, and individual bad rows do not stop the pipeline
- A frontend request-key reset so navigating between meeting details does not briefly show the previous payload
- Preventing incorrect merges and loss of source records by flagging possible duplicates instead of deleting them, and retaining unmatched CRM-only and Calendar-only meetings

On the supplied data, QBR and LPAC remain possible matches after the internal title gate. Observed reconciliation counts are outcomes under the chosen policy, not independently verified accuracy.

---

## Frontend design and implementation

The frontend was implemented using React and TypeScript, with AI assistance during development and review.

I chose to provide both Grid and Calendar views to support different ways of exploring meetings. Grid provides a structured overview with search and filtering, while Calendar helps users understand meeting schedules chronologically.

Both views use the existing REST API, keeping filtering and reconciliation behaviour consistent. A dedicated meeting detail page presents field-level provenance, matching evidence, conflicts and original source records.

The frontend was refined to improve usability and readability without changing the underlying matching algorithm, API contracts or source datasets.

---

## Testing and validation

AI assistance supported test planning, edge-case identification and implementation review. Verification included:

- Backend unit and dataset regression tests (`pytest`)
- Frontend unit tests (`Vitest`)
- TypeScript validation and a production frontend build
- REST API checks against the running service
- Docker Compose startup
- Optional browser verification with Playwright

Dataset regression tests pin observed counts under the current policy and are labelled as non-ground-truth. Passing tests and stable reconciliation counts demonstrate consistency with the implemented policy. They do not establish independently verified real-world matching accuracy, because the assessment does not provide a labelled answer key.
