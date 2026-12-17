# Design decisions

This document explains the main engineering choices behind the Event Sync Service: what problem each decision solves, which alternatives I considered, why I selected the approach that shipped, and when I would choose differently.

Matching scores and thresholds are engineering heuristics. The assessment does not provide an answer key of which CRM and Calendar rows are the same meeting, so observed results on the supplied files are **not** verified accuracy.

For setup and a shorter overview, see the [README](../README.md). AI-assisted planning notes are in [ai-collaboration.md](ai-collaboration.md).

---

## 1. What problem this service solves

Sales teams often record the same client meeting in two systems. The CRM holds client context, ownership and status. The calendar holds times, attendees and logistics. Those records do not share an ID, and titles, times or locations can disagree. Some meetings exist in only one source.

The assessment asks for a service that ingests both JSON exports, reconciles likely pairs, and serves a unified read-only view with provenance and visible conflicts. How to match, store and present the data is left to the candidate.

---

## 2. Application architecture and technology

**Problem:** Deliver a REST API and a UI that can filter, paginate and show field-level provenance—with a single reproducible start command for reviewers.

**Alternatives I considered:**

| Approach | Advantages | Disadvantages |
|---|---|---|
| One server-rendered HTML page from Python | Fast to ship for a static dump | Filtering, pagination and detail views get awkward once a JSON API already exists |
| FastAPI + React/TypeScript | Typed JSON API, OpenAPI at `/docs`, flexible UI | More moving parts than a single template |
| Separate frontend and backend containers | Closer to many production layouts | Extra Compose wiring without changing the product for this brief |

**Decision:** I chose **Python with FastAPI** for the API and **React with TypeScript** for the UI. Processing runs in a modular pipeline (`ingest → normalize → match → detect duplicates → reconcile`) so each stage can be tested on its own. The frontend is presentation only: it consumes the REST API and does not re-implement matching.

A **single multi-stage Docker image** builds the React app and serves it from FastAPI on one port. That matches the “one command” expectation better than split services for an assessment of this size.

```text
CRM JSON + Calendar JSON  (data/ mounted read-only)
        │
        ▼
  Startup pipeline (once)
  ingest → normalize → match → duplicates → reconcile
        │
        ▼
  In-memory index
        │
        ├── GET /api/*  (FastAPI)
        └── Static React UI  (:8000)
```

**Trade-offs:** Two runtimes (Python + Node for the build) add complexity versus one HTML page. The gain is a clear API contract, interactive docs, and a UI that can support Grid, Calendar and detail without backend templates.

**When I would reconsider:** A tiny dump with no filtering could stay server-rendered. A multi-team production deploy with independent FE/BE release cycles would justify separate containers and a dedicated API gateway.

---

## 3. Data storage and processing model

**Problem:** The inputs are two static files. The UI is read-only. Reviewers need reproducible results from the original JSON.

**Alternatives:** SQLite or PostgreSQL for persistence; reconcile on every request for hot-reload; mutate source files in place.

**Decision:** I process the files **once at startup** and keep reconciled meetings **in memory**. Original records are always preserved in the payload; the files under `data/` are mounted read-only and never modified. Missing or unreadable source files fail startup. Malformed individual rows continue with warnings or errors so one bad row does not stop the whole dataset.

**Why not a database here?** A database is justified by durable edits, historical versions, saved review decisions or continuous sync—not by a few dozen static rows. In-memory results keep setup light and make every Docker run deterministic from the same inputs.

**Trade-offs:** Changing the JSON requires a restart. Stopping the process discards in-memory results (the original files remain). Reconciling on every request would help local hot-reload, but evaluators run fixed files through Compose.

**When I would reconsider:** Ongoing synchronization, multi-user review decisions, or audit history would push me toward a database and a clearer system-of-record story.

---

## 4. Meeting matching strategy

### Why simple matching fails

Exact ID matching is impossible: CRM uses `crm_id`, Calendar uses `event_id`. Exact title matching fails when one side says “Due Diligence Review” and the other “Crestview Holdings - DD Meeting.” Fuzzy title matching alone is dangerous—generic subjects and company-prefixed titles create false merges (Summit Advisors is a real location conflict, not a title problem).

### Alternatives

| Approach | Advantages | Disadvantages |
|---|---|---|
| Title-only fuzzy match | Easy | High false-merge risk |
| LLM / embeddings | Can bridge “QBR” vs “Quarterly Business Review” | Cost, weaker local reproducibility, harder to explain in structured UI |
| Deterministic weighted multi-signal match | Explainable signals, stable re-runs | Heuristic thresholds; no labelled calibration set |

**Decision:** Deterministic **weighted multi-signal** scoring with eligibility rules. Each signal returns a similarity in `[0, 1]` or `None` when evidence is unavailable.

| Signal | Weight | Why that weight |
|---|---|---|
| Participant identity | 35 | Shared people are strong evidence of the same meeting |
| Meeting time | 30 | A shared slot supports sameness |
| Title similarity | 15 | Helpful but wording is unreliable alone |
| Relationship owner | 10 | Supporting context |
| Location / modality | 10 | Can disagree even for a true meeting (e.g. Summit Advisors) |

### Scoring formula

Unavailable evidence is omitted—not treated as agreement or as zero. Let \(W_a\) be the sum of weights for available signals and \(S\) the sum of \(\text{weight} \times \text{similarity}\) over those signals:

\[
\text{score} = 100 \times \frac{S}{W_a}, \qquad
\text{coverage} = 100 \times \frac{W_a}{100}
\]

Leaving a signal out is **not** neutral: dropping a conflicting signal raises the average; dropping a supporting one lowers it. That is why **coverage** and other **eligibility gates** sit beside the score. Automatic matching also requires coverage ≥ **60%**, score ≥ **70**, same calendar date, time-gap limits, identity checks, and—for CRM-classified **internal** meetings—title similarity ≥ **0.50**.

Display bands (high ≥ 85, medium ≥ 70, possible ≥ 45) categorize evidence strength. The medium band threshold is also the auto-match floor. **These numbers are not probabilities** and are not statistically calibrated—there was no labelled matching dataset.

### Worked example: Crestview (CRM-1004 / CAL-A4)

CRM: “Due Diligence Review”, client Patricia Langley, owner Sarah Chen, naive `2025-03-13 14:00`, DC conference room.  
Calendar: “Crestview Holdings - DD Meeting”, attendee `patricia.langley@crestviewhold.com`, start `2025-03-13T19:00:00Z`, same room.

Normalized under configurable `America/New_York`: CRM 14:00 → 18:00 UTC; Calendar 19:00Z → 15:00 Eastern. Gap: **60 minutes**.

| Signal | Weight | Similarity | Contribution |
|---|---|---|---|
| Participant | 35 | 1.00 | 35.00 |
| Time | 30 | 0.50 | 15.00 |
| Title | 15 | 0.3265 | 4.90 |
| Owner | 10 | 1.00 | 10.00 |
| Location | 10 | 1.00 | 10.00 |
| **Total** | **100** | — | **74.90** |

Score **74.9**, coverage **100%** → medium-confidence accept. The one-hour start discrepancy remains a visible conflict. **74.9 is not a 74.9% probability.**

### Worked example: Meridian missing CRM time (CRM-1007 / CAL-A8)

“Follow-up Discussion” has no CRM `meeting_time`. The time signal is unavailable and drops from both numerator and denominator. Available weight = 70 (35+15+10+10).

| Signal | Weight | Similarity | Contribution |
|---|---|---|---|
| Participant | 35 | 1.00 | 35.00 |
| Time | 30 | unavailable | omitted |
| Title | 15 | 0.6207 | 9.31 |
| Owner | 10 | 1.00 | 10.00 |
| Location | 10 | 0.50 | 5.00 |
| **Available** | **70** | — | **59.31** |

\(\text{score} = 100 \times 59.31 / 70 \approx 84.73\), coverage **70%** ≥ 60% → accepted. Omitting time does not invent agreement; coverage falls so a high average cannot hide a missing critical signal.

**When I would reconsider:** With labelled historical pairs, I would evaluate learning-based or globally optimized matching properly. An LLM might then help ambiguous titles—behind a reproducible offline baseline, not as the only matcher.

---

## 5. Competing candidates and ambiguous matches

**Problem:** One CRM row can look plausible against two Calendar events (Pinnacle). Weak internal titles can look like the same meeting when they only share owner, time and room (QBR / LPAC).

**Alternatives:**

| Approach | Advantages | Disadvantages |
|---|---|---|
| Greedy by score | Simple | Order-sensitive; can lock a locally strong pair and miss a better overall set |
| Mutual-best + margin | Explainable; rivals stay visible | An eligible pair can lose to a stronger but ineligible rival |
| Global bipartite assignment | Optimizes total score | Harder to explain in the UI; still not ground truth |

**Decision:** **One-to-one mutual-best** assignment with a **10-point margin**. A pair is accepted only if it is each side’s best meaningful candidate and beats the runner-up by at least that margin. Otherwise it stays a **possible match**. Candidates are not promoted after a rival matches elsewhere—that would hide ambiguity.

**Precision over recall:** Incorrect automatic merges are harder to unwind than leaving two linked records for review. I preferred fewer confident accepts over maximizing match count.

**Internal title gate:** Owner + time + room alone could merge “Budget Review” with “Hiring Sync.” Requiring title ≥ 0.50 for CRM-classified internals blocks that case. On the supplied data, **QBR** and **LPAC** remain possible matches. The gate is uncalibrated; identical generic titles (e.g. both “Meeting”) can still auto-match—that limitation is intentional and documented.

**Pinnacle:** The stronger Calendar candidate is accepted; the rival stays a possible match and a within-source possible duplicate is flagged, not deleted.

---

## 6. Normalization and data quality

**Problem:** Naive timestamps, mixed timezone styles, odd date formats and repaired emails appear in the files. Matching needs comparable fields without inventing facts.

**Decision:** Normalize before matching. Naive timestamps use configurable **`America/New_York`** (dataset suggests Eastern US offices; that does not prove every naive stamp was recorded there). Values with an explicit offset convert through UTC. DST-ambiguous or nonexistent local times keep wall-clock text but get **no UTC instant**, so they cannot act as precise time evidence.

Repairs are conservative: `03-15/2025` → `2025-03-15` with a warning; `[at]` → `@` when the result validates. Ambiguous dates such as `03/04/2025` are not guessed. Missing values stay missing.

Raw source values and data-quality warnings remain visible in the UI. Individual bad rows should not crash the whole pipeline; unreadable source **files** still fail startup.

---

## 7. Duplicates and field reconciliation

**Problem:** After matching, the UI must show one meeting without pretending disagreement does not exist.

**Duplicates:** Within-source possibles (e.g. Pinnacle’s CAL-A5 / CAL-A6) are **flagged, never deleted**. Creation timestamps do not prove which row is correct. Recurring meetings on different dates (Weekly Team Sync) stay separate. Unmatched CRM-only and Calendar-only rows are retained as first-class meetings.

**Field preferences:** I considered always-CRM, always-Calendar, or newest `created_at`. **Field-level preferences** fit the split strengths of each source better:

- **CRM:** client, company, relationship owner, status, notes  
- **Calendar:** title, times, location, organizer, attendees, recurrence  

Preference is a **display policy**, not proof of truth. Both originals stay in provenance. Relationship owner (CRM) and organizer (Calendar) remain separate concepts.

**Conflicts:** Summit Advisors keeps the match and shows location (in-person vs Zoom) as unverified. Board Prep (cancelled vs confirmed) becomes a **disputed** status with no preferred value. Provenance exists so a reviewer can trust—or challenge—what is shown.

---

## 8. REST API and frontend

**Problem:** Reviewers need to filter, search and inspect evidence without a second matching implementation in the browser.

**Decision:** All list filtering, sorting and pagination live on the **REST API**. The UI consumes that contract. OpenAPI docs ship at `/docs`.

**Grid (default):** Compact paginated list—best for undated rows and large filtered sets.  
**Calendar (Month / Week):** Better for scanning a month. It walks the existing paginated `/api/meetings` API (page size 100) so it is **not** limited to the current Grid page. That avoids a second calendar endpoint; the cost is extra client requests when many meetings match the filters.

A **dedicated detail page** holds overview, provenance, matching evidence, relationships and raw JSON. Back navigation keeps view mode and filters in React state. Showing evidence and conflicts is deliberate: a silent merge would be easier to ship and harder to trust.

---

## 9. Testing and reliability

Normalization, matching and reconciliation are tested separately so a scoring change does not hide a provenance bug. Dataset-level regression tests pin **observed** counts and hard cases under the current policy. API tests check filters and contracts. An optional Playwright suite exercises the Docker-served UI against the real datasets.

Passing tests and stable reconciliation counts mean the **implemented policy is stable**. They do **not** prove every real-world pair would be classified correctly—there is no labelled answer key.

---

## 10. Limitations and when I would evolve this

Current limits that matter for honesty:

- Heuristic matching without labelled ground truth  
- Configurable default timezone assumption for naive stamps  
- No persistent storage, auth, continuous sync or source write-back  
- Ambiguity with similar internal meetings; identical generic titles can still merge  
- No calibrated probabilities  

If this became a production sync product, I would add durable storage, review workflows, stronger timezone handling, and—if labelled history existed—proper matcher evaluation. An LLM could then assist ambiguous titles behind offline baselines. A declared system of record could invert display preferences. None of that was required for this assessment.
