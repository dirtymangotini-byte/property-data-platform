import type { ReactNode } from "react";

export function LoadingPage({ label = "Loading the demo data" }: { label?: string }) {
  return (
    <div className="page shell">
      <div className="loading-page" aria-busy="true" aria-label={label}>
        <div className="skeleton skeleton-line" style={{ width: "18%" }} />
        <div className="skeleton skeleton-line" style={{ width: "54%", height: 48 }} />
        <div className="skeleton skeleton-line" style={{ width: "36%" }} />
        <div className="skeleton skeleton-block" style={{ marginTop: 30 }} />
      </div>
    </div>
  );
}

export function ErrorState({
  title = "The data did not load",
  message,
  onRetry,
}: {
  title?: string;
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div className="error-state" role="alert">
      <h2>{title}</h2>
      <p>{message}</p>
      {onRetry ? (
        <button className="button button-secondary" type="button" onClick={onRetry}>
          Try again
        </button>
      ) : null}
    </div>
  );
}

export function EmptyState({
  title,
  message,
  action,
}: {
  title: string;
  message: string;
  action?: ReactNode;
}) {
  return (
    <div className="empty-state">
      <h2>{title}</h2>
      <p>{message}</p>
      {action}
    </div>
  );
}
