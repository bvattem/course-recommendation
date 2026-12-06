export default function ErrorState({
  title = "Something went wrong",
  message = "Please try again.",
  retryLabel = "Retry",
  onRetry,
  compact = false,
}) {
  return (
    <section className={`ui-state ui-state-error ${compact ? "ui-state-compact" : ""}`} role="alert">
      <p className="ui-state-title">{title}</p>
      <p className="ui-state-message">{message}</p>
      {onRetry ? (
        <button type="button" className="ui-state-retry" onClick={onRetry}>
          {retryLabel}
        </button>
      ) : null}
    </section>
  );
}
