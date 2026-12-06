import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";

import EmptyState from "../EmptyState.jsx";
import ErrorState from "../ErrorState.jsx";
import LoadingState from "../LoadingState.jsx";

test("LoadingState renders message and requested skeleton count", () => {
  const { container } = render(
    <LoadingState label="Loading profile..." helperText="Please wait." skeletonCount={4} />
  );

  expect(screen.getByText("Loading profile...")).toBeInTheDocument();
  expect(screen.getByText("Please wait.")).toBeInTheDocument();
  expect(container.querySelectorAll(".loading-skeleton-card")).toHaveLength(4);
});

test("ErrorState triggers retry callback when provided", async () => {
  const user = userEvent.setup();
  const onRetry = vi.fn();

  render(<ErrorState title="Request failed" message="Try again soon." onRetry={onRetry} retryLabel="Try now" />);

  await user.click(screen.getByRole("button", { name: "Try now" }));
  expect(onRetry).toHaveBeenCalledTimes(1);
});

test("EmptyState shows supplied title and suggestion text", () => {
  render(
    <EmptyState
      title="Nothing to show"
      message="No courses matched yet."
      suggestion="Add interests or increase Top N."
    />
  );

  expect(screen.getByText("Nothing to show")).toBeInTheDocument();
  expect(screen.getByText("No courses matched yet.")).toBeInTheDocument();
  expect(screen.getByText("Add interests or increase Top N.")).toBeInTheDocument();
});
