export default function LoadingState({
  label = "Loading recommendations...",
  helperText = "This should only take a moment.",
  skeletonCount = 3,
  compact = false,
}) {
  return (
    <section
      className={`ui-state ui-state-loading ${compact ? "ui-state-compact" : ""}`}
      aria-live="polite"
      aria-busy="true"
    >
      <div className="spinner" aria-hidden="true" />
      <p className="ui-state-title">{label}</p>
      {helperText ? <p className="ui-state-message">{helperText}</p> : null}

      {skeletonCount > 0 ? (
        <div className="loading-skeleton-grid" aria-hidden="true">
          {Array.from({ length: skeletonCount }).map((_, index) => (
            <div key={`skeleton-${index}`} className="loading-skeleton-card">
              <span className="loading-skeleton-line loading-skeleton-line-short" />
              <span className="loading-skeleton-line" />
              <span className="loading-skeleton-line" />
              <span className="loading-skeleton-line loading-skeleton-line-long" />
            </div>
          ))}
        </div>
      ) : null}
    </section>
  );
}
