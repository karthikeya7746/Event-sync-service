import type { MeetingDetail, MeetingListItem } from "../api/types";
import { formatDateTime, formatScore } from "../format";
import { CompositionBadge } from "./common";
import { SignalTable } from "./MatchEvidence";

interface Props {
  detail: MeetingDetail;
  onOpenMeeting: (id: string) => void;
}

function RelatedMeeting({ item, onOpen }: { item: MeetingListItem | undefined; onOpen: (id: string) => void }) {
  if (!item) return <p className="muted">The related meeting could not be found.</p>;
  return (
    <p>
      Related meeting:{" "}
      <button type="button" className="link-button" onClick={() => onOpen(item.id)}>
        {item.title ?? "Untitled meeting"}
      </button>{" "}
      <CompositionBadge composition={item.composition} />{" "}
      <span className="muted">{formatDateTime(item.date, item.start_time)}</span>
    </p>
  );
}

/** Possible matches and duplicate candidates: kept separate, never merged, never confirmed here. */
export function Relationships({ detail, onOpenMeeting }: Props) {
  const related = new Map(detail.related_meetings.map((m) => [m.id, m]));
  const otherMeeting = new Map(detail.links.map((link) => [link.relationship_id, link.other_meeting_id]));
  const none = detail.possible_match_relationships.length === 0 && detail.duplicate_relationships.length === 0;

  return (
    <section aria-labelledby="relationships-heading">
      <h3 id="relationships-heading">Related meetings</h3>
      {none && <p>No possible matches or possible duplicates.</p>}

      {detail.possible_match_relationships.map((rel) => (
        <div key={rel.relationship_id} className="relationship">
          <h4>Possible match — not merged</h4>
          <p>
            CRM <strong>{rel.source_ids[0]}</strong> and Calendar <strong>{rel.source_ids[1]}</strong> may describe
            the same meeting (heuristic score {formatScore(rel.pair.score)}/100, not a probability).
          </p>
          <RelatedMeeting item={related.get(otherMeeting.get(rel.relationship_id) ?? "")} onOpen={onOpenMeeting} />
          <p><strong>Why they remain separate:</strong></p>
          <ul>{rel.reasons.map((reason) => <li key={reason} className="wrap">{reason}</li>)}</ul>
          <details>
            <summary>Signals for this pair</summary>
            <SignalTable signals={rel.pair.signals} />
          </details>
        </div>
      ))}

      {detail.duplicate_relationships.map((dup) => (
        <div key={dup.relationship_id} className="relationship">
          <h4>
            {dup.certainty === "identical_content"
              ? "Identical copies in one source — kept separate"
              : "Possible duplicate (candidate, not confirmed) — not merged"}
          </h4>
          <p>
            Both records come from the {dup.source === "crm" ? "CRM" : "Calendar"}:{" "}
            <strong>{dup.source_ids[0]}</strong> and <strong>{dup.source_ids[1]}</strong>.
          </p>
          <RelatedMeeting item={related.get(otherMeeting.get(dup.relationship_id) ?? "")} onOpen={onOpenMeeting} />
          <p><strong>Evidence:</strong></p>
          <ul>{dup.evidence.map((e) => <li key={e} className="wrap">{e}</li>)}</ul>
          {dup.differences.length > 0 && (
            <>
              <p><strong>Differences:</strong></p>
              <ul>{dup.differences.map((d) => <li key={d} className="wrap">{d}</li>)}</ul>
            </>
          )}
        </div>
      ))}
    </section>
  );
}
