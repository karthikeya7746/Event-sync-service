# Event Sync Service

A Capco take-home assessment that combines client meetings from CRM and Calendar into a single read-only list, showing where the information comes from and highlighting any differences between the two sources.

Sales teams often record the same meeting in two systems. The CRM holds client context and status. The calendar holds times, attendees and logistics. Those records do not share an ID, and titles, times or locations can disagree. This service ingests both JSON files, matches likely pairs, builds unified meetings, and serves them through a REST API and a simple React UI.

Currently, the application reads data from the two provided JSON files, which represent the CRM and Calendar systems.

---

## How to run

**Prerequisite:** Docker with Compose v2.

From the extracted project folder:

```bash
docker compose up --build
```

- Application: http://localhost:8000
- API docs: http://localhost:8000/docs
- Health: http://localhost:8000/api/health

The Meetings screen supports **Calendar** and **Grid** views. Calendar has Month and Week periods and shows every meeting that matches the active filters (not only the current Grid page). Meetings without a usable date remain available in Grid view. Selecting a meeting opens the full detail page with provenance, conflicts and match evidence.

Stop with `Ctrl+C`, then `docker compose down`.

`data/` is mounted read-only. The original JSON files and `problem_statement.md` are not modified.

### Local development (optional)

Python 3.12 and Node.js 20.19+ or 22.12+.

```bash
# terminal 1 — from the project folder
cd backend
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 8000

# terminal 2 — from the project folder
cd frontend
npm ci
npm run dev   # http://localhost:5173
```

Useful environment variables: `DATA_DIR`, `STATIC_DIR`, `DEFAULT_TIMEZONE` (default `America/New_York`), `INTERNAL_DOMAINS` (default `firma.com`).

---

## Architecture

```
CRM JSON + Calendar JSON
  → ingest → normalize → match → detect duplicates → reconcile
  → in-memory index → FastAPI (/api + static UI)
```

Processing runs once at startup. The API is read-only.

## Tech Stack and Why I Chose It

- **FastAPI:** I used FastAPI to build the REST APIs. It also provides interactive API documentation at `/docs`, making it easy to test the endpoints.

- **React + TypeScript:** I chose React to build the frontend with search, filters, pagination, and meeting details. TypeScript helps catch type-related errors during development.

- **In-memory storage:** Since the data currently comes from two JSON files and the application is read-only, I didn't see a need for a database. The data is processed and stored in memory whenever the application starts, without modifying the original JSON files.

- **Docker Compose:** I wanted to keep the setup simple so that anyone reviewing the assessment could build and run the entire application with a single command.

Detailed alternatives are in [docs/design-decisions.md](docs/design-decisions.md).

---

## Matching and reconciliation

There is no shared meeting ID, and titles alone are unreliable. The matcher scores CRM↔Calendar pairs with weighted evidence:

| Signal | Weight |
|---|---|
| Participant identity | 35 |
| Meeting time | 30 |
| Title similarity | 15 |
| Relationship owner | 10 |
| Location | 10 |

Missing evidence is omitted from the average; pairs still need enough coverage and eligibility rules to auto-match. Competing candidates must be mutual best choices with a score margin; otherwise they stay possible matches. Scores are heuristic ranks, not probabilities. Score bands (high / medium / possible) categorize how strong the evidence looks; separate thresholds decide whether a pair may merge automatically.

After a match, preferred display values are chosen per field (CRM for client/owner/status/notes; Calendar for title/time/location/attendees). Both originals remain visible. Conflicts and disputed cancellations are not hidden. Within-source possible duplicates are flagged, never deleted.

CRM-classified internal meetings also need title similarity ≥ 0.50 before automatic matching, so unrelated meetings that share a room and owner are not merged. A detailed explanation of the matching logic, alternative
approaches and a worked Crestview example can be found in
[Design Decisions](docs/design-decisions.md).

---

## Important edge cases

These are observed outcomes under the chosen heuristics. The assessment does not provide an answer key of which CRM and Calendar rows are the same meeting, so these counts are not verified accuracy.

| Case | Handling |
|---|---|
| Summit Advisors: Zoom vs in-person | Match kept; location conflict shown as unverified |
| Crestview: naive 14:00 vs `19:00Z` | Match kept; one-hour start conflict visible |
| Pinnacle Group: two Calendar candidates | Stronger pair accepted; rival possible match + possible duplicate |
| Meridian: missing CRM time | Match on remaining evidence; time treated as unavailable |
| Atlas CRM-1008: `03-15/2025` | Normalized to 2025-03-15 with a warning; matched to CAL-A9 |
| Atlas CAL-A16: `[at]` email | Repaired for matching with a warning |
| Board Prep: cancelled vs confirmed | Match kept; status disputed |
| QBR / LPAC: weak internal titles | Possible matches, not automatic merges |
| Weekly Team Sync | Separate dated occurrences |

---

## Observed results on the supplied data

| Metric | Value |
|---|---|
| Source records | 42 |
| Unified meetings | 27 |
| Accepted matches | 15 (11 high, 4 medium) |
| CRM-only / Calendar-only | 5 / 7 |
| Possible matches / duplicates | 3 / 1 |
| Meetings with conflicts | 4 |
| Disputed cancellations | 1 |
| Warnings / processing errors | 8 / 0 |

Accepted-match count is not an accuracy metric.

---

## REST API

Read-only JSON under `/api`:

- `GET /api/health` — liveness and settings
- `GET /api/summary` — counts
- `GET /api/meetings` — filtered, sorted, paginated list
- `GET /api/meetings/{id}` — provenance, evidence, relationships
- `GET /api/issues` — data-quality diagnostics

Example: `curl -s 'http://localhost:8000/api/meetings?has_conflicts=true'`

---

## Testing

Run backend and frontend checks separately. Each block starts from the project folder.

```bash
# Backend
cd backend
source .venv/bin/activate
pytest

# Frontend (new shell, from the project folder)
cd frontend
npm test
npm run typecheck
npm run build
```
The application was verified using:

- Backend: 390 automated tests passed (Pytest).
- Frontend: 57 automated tests passed (Vitest).
- Browser verification: 28 checks passed (Playwright).
- TypeScript type checking and production build passed.
- Docker Compose startup verified from a fresh GitHub clone.
Optional browser checks against Docker: see [verification/README.md](verification/README.md).

Tests check policy behaviour and regressions. They cannot prove every real-world match is correct, because there is no labelled answer key for this dataset.

---

## Known Limitations

- The matching weights and thresholds are based on design
  decisions rather than a labelled training dataset.
- Since no answer key is provided, the accuracy of every
  individual match cannot be guaranteed.
- Timestamps without timezone information are assumed to
  be in America/New_York, which is configurable.
- Abbreviations are not automatically expanded, and similar
  meeting titles may occasionally lead to incorrect matches.
- The application does not currently support authentication,
  persistent storage, editing meetings or continuous syncing
  with external systems.

---

## AI-assisted development

I used Claude Code and Cursor as my primary development tools, with ChatGPT supporting brainstorming, design discussions and technical reviews. Approaches and edge cases were explored before implementation, then reviewed incrementally against code and tests. Supporting notes: [docs/ai-collaboration.md](docs/ai-collaboration.md).

---

## Time spent

Approximately 6 hours of active work, including problem analysis, implementation, testing, documentation and review.

---

## Supporting docs

- [problem_statement.md](problem_statement.md) — original brief
- [docs/design-decisions.md](docs/design-decisions.md) — alternatives, trade-offs, worked example
- [docs/ai-collaboration.md](docs/ai-collaboration.md) — AI-assisted planning summary
- [verification/README.md](verification/README.md) — optional browser verification
