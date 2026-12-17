import type { Check, Competitor, MeetingDetail, Signal } from "../api/types";
import { formatScore } from "../format";

const SIGNAL_LABEL: Record<Signal["name"], string> = {
  participant: "Client identity (name ↔ attendee email)",
  time: "Start-time proximity",
  title: "Title similarity",
  owner: "Relationship owner present",
  location: "Location / modality",
};

const EVIDENCE_LABEL: Record<Signal["evidence"], string> = {
  supporting: "Supporting",
  partial: "Partial",
  negative: "Against (sources disagree)",
  unavailable: "Unavailable — not enough evidence",
};

export function SignalTable({ signals }: { signals: Signal[] }) {
  return (
    <div className="table-scroll" tabIndex={0} aria-label="Matching signals">
      <table className="signals">
        <thead>
          <tr>
            <th scope="col">Signal</th>
            <th scope="col">Weight</th>
            <th scope="col">Value</th>
            <th scope="col">Evidence</th>
            <th scope="col">Explanation</th>
          </tr>
        </thead>
        <tbody>
          {signals.map((s) => (
            <tr key={s.name}>
              <th scope="row">{SIGNAL_LABEL[s.name]}</th>
              <td>{s.weight}%</td>
              {/* Unavailable evidence is never shown as 0. */}
              <td>{s.value === null ? <span className="missing">—</span> : s.value.toFixed(2)}</td>
              <td className={`evidence evidence-${s.evidence}`}>{EVIDENCE_LABEL[s.evidence]}</td>
              <td className="wrap">{s.explanation}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Checks({ checks }: { checks: Check[] }) {
  return (
    <ul className="checks">
      {checks.map((c) => (
        <li key={c.name}>
          <span className={c.passed ? "check-pass" : "check-fail"}>{c.passed ? "✓ Passed" : "✗ Failed"}</span>{" "}
          <code>{c.name}</code> — {c.detail}
        </li>
      ))}
    </ul>
  );
}

function Competitors({ title, competitors }: { title: string; competitors: Competitor[] }) {
  return (
    <p>
      <strong>{title}:</strong>{" "}
      {competitors.length === 0 ? "none" : competitors.map((c) =>
        `${c.source_id ?? c.record_key} scored ${formatScore(c.score)} (margin ${formatScore(c.margin)})`).join("; ")}
    </p>
  );
}

export function MatchEvidence({ detail }: { detail: MeetingDetail }) {
  const match = detail.match;
  return (
    <section aria-labelledby="evidence-heading">
      <h3 id="evidence-heading">Why these records were matched</h3>
      {!match ? (
        <p>
          This is a single-source meeting, so there is no match score.
          {detail.matching_note ? ` ${detail.matching_note}` : ""}
        </p>
      ) : (
        <>
          <p>
            <strong>Score {formatScore(match.pair.score)} / 100</strong> · confidence{" "}
            <strong>{match.confidence}</strong> · evidence coverage {formatScore(match.pair.coverage)}%
          </p>
          <p className="hint">
            The score is a heuristic: a weighted average of the signals that had evidence. It ranks how strongly
            the records agree and is <strong>not</strong> a probability. Coverage is the share of the total
            signal weight for which evidence was available.
          </p>
          <SignalTable signals={match.pair.signals} />
          <details>
            <summary>Rules checked before matching automatically</summary>
            <Checks checks={[...match.pair.link_checks, ...match.pair.eligibility_checks]} />
          </details>
          <Competitors title="Other candidates for the CRM record" competitors={match.crm_competitors} />
          <Competitors title="Other candidates for the Calendar record" competitors={match.calendar_competitors} />
          <details>
            <summary>Full decision explanation</summary>
            <ul>{match.explanation.map((line, i) => <li key={i} className="wrap">{line}</li>)}</ul>
          </details>
        </>
      )}
    </section>
  );
}
