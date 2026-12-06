export default function EmptyState({
  title = "No recommendations available",
  message = "We could not find matches for the current profile.",
  suggestion = "Try adjusting your interests or completed courses and run again.",
  compact = false,
}) {
  return (
    <section className={`ui-state ui-state-empty ${compact ? "ui-state-compact" : ""}`} aria-live="polite">
      <p className="ui-state-title">{title}</p>
      <p className="ui-state-message">{message}</p>
      <p className="ui-state-hint">{suggestion}</p>
    </section>
  );
}
