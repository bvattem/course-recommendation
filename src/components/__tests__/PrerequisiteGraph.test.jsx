import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";

import PrerequisiteGraph from "../PrerequisiteGraph.jsx";

function graphResponse(code, title, prerequisites, unlocks, totalUnlocks = unlocks.length) {
  return {
    course: { code, title, prerequisite_text: prerequisites.map((item) => item.code).join(" or ") },
    prerequisites,
    unlocks,
    total_unlocks: totalUnlocks,
  };
}

function jsonResponse(body, status = 200) {
  return Promise.resolve({
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  });
}

const GRAPHS = {
  "COMPSCI 2C03": graphResponse(
    "COMPSCI 2C03",
    "Data Structures and Algorithms",
    [{ code: "COMPSCI 1MD3", title: "Introduction to Programming" }],
    [{ code: "COMPSCI 3AC3", title: "Algorithms and Complexity" }],
    25
  ),
  "COMPSCI 1MD3": graphResponse(
    "COMPSCI 1MD3",
    "Introduction to Programming",
    [],
    [{ code: "COMPSCI 2C03", title: "Data Structures and Algorithms" }]
  ),
};

afterEach(() => {
  vi.restoreAllMocks();
});

test("loads a graph and navigates by clicking a prerequisite node", async () => {
  const user = userEvent.setup();
  global.fetch = vi.fn((input) => {
    const url = new URL(String(input));
    return jsonResponse(GRAPHS[url.searchParams.get("course_code")]);
  });

  render(<PrerequisiteGraph />);
  await user.type(screen.getByLabelText("Course code"), "compsci   2c03");
  await user.click(screen.getByRole("button", { name: "Show graph" }));

  await screen.findByText("1 prerequisite • 25 unlocks");
  expect(screen.getByText("Showing 1 of 25 unlocked courses.")).toBeInTheDocument();
  expect(String(global.fetch.mock.calls[0][0])).toContain("course_code=COMPSCI+2C03");

  await user.click(screen.getByRole("button", { name: "Show prerequisite graph for COMPSCI 1MD3" }));
  await screen.findByText("0 prerequisites • 1 unlock");
  expect(screen.getAllByText("No listed prerequisites").length).toBeGreaterThan(0);
  expect(screen.getByLabelText("Course code")).toHaveValue("COMPSCI 1MD3");
});

test("suggests matching courses when the code is unknown", async () => {
  const user = userEvent.setup();
  global.fetch = vi.fn((input, init) => {
    if (init?.method === "POST") {
      return jsonResponse({
        results: [{ course_id: "COMPSCI 2C03", title: "Data Structures and Algorithms" }],
      });
    }
    const code = new URL(String(input)).searchParams.get("course_code");
    if (code === "DATA STRUCTURES") {
      return jsonResponse({ detail: "Unknown course_code: DATA STRUCTURES" }, 404);
    }
    return jsonResponse(GRAPHS[code]);
  });

  render(<PrerequisiteGraph />);
  await user.type(screen.getByLabelText("Course code"), "data structures");
  await user.click(screen.getByRole("button", { name: "Show graph" }));

  await screen.findByText('No course found for "DATA STRUCTURES"');
  await user.click(screen.getByRole("button", { name: "COMPSCI 2C03" }));
  await screen.findByText("1 prerequisite • 25 unlocks");
});

test("shows a clear message when the API is unreachable", async () => {
  const user = userEvent.setup();
  global.fetch = vi.fn(() => Promise.reject(new TypeError("Failed to fetch")));

  render(<PrerequisiteGraph />);
  await user.type(screen.getByLabelText("Course code"), "MATH 1ZA3");
  await user.click(screen.getByRole("button", { name: "Show graph" }));

  await screen.findByText("Could not reach the API. Make sure the backend is running on port 8000.");
});

test("loads the course requested by the parent", async () => {
  global.fetch = vi.fn((input) => {
    const url = new URL(String(input));
    return jsonResponse(GRAPHS[url.searchParams.get("course_code")]);
  });

  render(<PrerequisiteGraph requestedCode="COMPSCI 2C03" requestId={1} />);
  await screen.findByText("1 prerequisite • 25 unlocks");
});
