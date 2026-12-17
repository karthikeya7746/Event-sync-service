import type { ReactNode } from "react";
import type { Agreement, Composition, JsonValue } from "../api/types";
import { AGREEMENT_LABEL, COMPOSITION_LABEL, DISPUTED_LABEL, statusLabel } from "../format";

/** An explicitly missing value, always rendered the same way. */
export function Missing({ text = "Not available" }: { text?: string }) {
  return <span className="missing">{text}</span>;
}

export function ValueOrMissing({ value, missingText }: { value: string | null | undefined; missingText?: string }) {
  return value ? <>{value}</> : <Missing text={missingText} />;
}

export function CompositionBadge({ composition }: { composition: Composition }) {
  return <span className={`badge composition composition-${composition}`}>{COMPOSITION_LABEL[composition]}</span>;
}

export function StatusText({ status, disputed }: { status: string | null; disputed: boolean }) {
  if (disputed) return <span className="badge disputed">⚠ {DISPUTED_LABEL}</span>;
  if (!status) return <Missing text="Unknown" />;
  return <span className="badge status-badge">{statusLabel(status, false)}</span>;
}

export function AgreementBadge({ agreement }: { agreement: Agreement }) {
  const label = AGREEMENT_LABEL[agreement];
  return (
    <span className={`badge agreement agreement-${agreement}`} title={label.help}>
      <span aria-hidden="true">{label.symbol} </span>
      {label.text}
    </span>
  );
}

/** Raw JSON, scrollable so long values never break the layout. */
export function JsonBlock({ value, label }: { value: JsonValue | undefined; label: string }) {
  return (
    <pre className="json" aria-label={label} tabIndex={0}>
      {value === undefined ? "(not present)" : JSON.stringify(value, null, 2)}
    </pre>
  );
}

export function LoadingMessage({ children }: { children: ReactNode }) {
  return (
    <p className="loading" role="status">
      {children}
    </p>
  );
}

export function ErrorMessage({ message, onRetry, title }: { message: string; onRetry?: () => void; title: string }) {
  return (
    <div className="error-box" role="alert">
      <strong>{title}</strong>
      <p>{message}</p>
      {onRetry && (
        <button type="button" onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  );
}

/** A labelled form control. The label is a sibling (not a wrapper) of the control,
 * so the control's accessible name is just the label text. */
export function Field({ id, label, className, children }: {
  id: string; label: string; className?: string; children: ReactNode;
}) {
  return (
    <div className={className ? `field ${className}` : "field"}>
      <label htmlFor={id}>{label}</label>
      {children}
    </div>
  );
}
