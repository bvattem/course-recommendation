import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";

import App from "../App.jsx";

function makeRecommendation({
  rank,
  code,
  title,
  explanations = ["Matches your interests and learning goal."],
  rerankDelta = 0,
  difficulty = "intermediate",
}) {
  return {
    rank,
    base_rank: rank,
    rerank_delta: rerankDelta,
    course: {
      code,
      title,
      description: `${title} description`,
      units: 3,
      level: 2,
      difficulty,
      department: code.split(" ")[0],
      popularity_score: 0.55,
      recency_score: 0.61,
    },
    reasons: [
      "Semantic similarity 0.701",
      "Prerequisites fully matched",
      "Difficulty alignment 1.000",
      "Popularity rerank +0.055",
    ],
    explanations,
    missing_prerequisites: [],
    score_breakdown: {
      similarity: 0.701,
      prerequisite_score: 1.0,
      difficulty_score: 1.0,
      base_score: 0.96,
      popularity_boost: 0.055,
      recency_boost: 0.049,
      history_boost: 0.0,
      final_score: 1.064,
    },
  };
}

function makeRecommendationResponse(items) {
  return {
    user_id: "student_demo",
    total_candidates: 6,
    returned_count: items.length,
    cache_hit: false,
    recommendations: items,
  };
}

function makeHistoryResponse(overrides = {}) {
  return {
    user_id: "student_demo",
    total_events: 0,
    liked_courses: [],
    dismissed_courses: [],
    events: [],
    ...overrides,
  };
}

function jsonResponse(payload, status = 200) {
  return Promise.resolve({
    ok: status >= 200 && status < 300,
    status,
    json: async () => payload,
    text: async () => JSON.stringify(payload),
  });
}

function textResponse(message, status = 500) {
  return Promise.resolve({
    ok: false,
    status,
    json: async () => ({ detail: message }),
    text: async () => message,
  });
}

function requestMeta(input, init) {
  const rawUrl = typeof input === "string" ? input : input.url;
  const url = new URL(rawUrl);
  const method = (init?.method || "GET").toUpperCase();
  const body = init?.body ? JSON.parse(init.body) : null;
  return { url, method, body };
}

test("shows loading state while recommendations are pending and renders fallback explanation", async () => {
  const user = userEvent.setup();
  let resolveRecommend;

  global.fetch = vi.fn((input, init) => {
    const { url, method } = requestMeta(input, init);
    if (url.pathname === "/preferences/history" && method === "GET") {
      return jsonResponse(makeHistoryResponse());
    }
    if (url.pathname === "/recommend" && method === "POST") {
      return new Promise((resolve) => {
        resolveRecommend = resolve;
      });
    }
    throw new Error(`Unexpected request: ${method} ${url.pathname}`);
  });

  render(<App />);

  await user.click(screen.getByRole("button", { name: "Recommend Courses" }));
  expect(screen.getByText("Scoring courses based on your profile and interaction history.")).toBeInTheDocument();

  const response = makeRecommendationResponse([
    makeRecommendation({
      rank: 1,
      code: "COMPSCI 2ML3",
      title: "Machine Learning Foundations",
      explanations: [],
    }),
  ]);
  resolveRecommend({
    ok: true,
    status: 200,
    json: async () => response,
    text: async () => JSON.stringify(response),
  });

  await screen.findByRole("heading", { name: /#1 COMPSCI 2ML3/i });
  expect(
    screen.getByText("Recommended based on your profile and ranking signals.")
  ).toBeInTheDocument();
});

test("renders recommendation error state with friendly message", async () => {
  const user = userEvent.setup();

  global.fetch = vi.fn((input, init) => {
    const { url, method } = requestMeta(input, init);
    if (url.pathname === "/preferences/history" && method === "GET") {
      return jsonResponse(makeHistoryResponse());
    }
    if (url.pathname === "/recommend" && method === "POST") {
      return textResponse("500", 500);
    }
    throw new Error(`Unexpected request: ${method} ${url.pathname}`);
  });

  render(<App />);

  await user.click(screen.getByRole("button", { name: "Recommend Courses" }));

  await screen.findByText("Unable to load recommendations");
  expect(
    screen.getByText("The server hit an issue while processing your request. Please try again.")
  ).toBeInTheDocument();
});

test("shows a visible warning when history sync fails and local history fallback is used", async () => {
  global.fetch = vi.fn((input, init) => {
    const { url, method } = requestMeta(input, init);
    if (url.pathname === "/preferences/history" && method === "GET") {
      return textResponse("history unavailable", 500);
    }
    throw new Error(`Unexpected request: ${method} ${url.pathname}`);
  });

  render(<App />);

  await screen.findByText("Could not sync history from server. Using local history.");
  expect(screen.getByText("Liked: 0")).toBeInTheDocument();
  expect(screen.getByText("Dismissed: 0")).toBeInTheDocument();
});

test("shows empty state when recommendation API returns no items", async () => {
  const user = userEvent.setup();

  global.fetch = vi.fn((input, init) => {
    const { url, method } = requestMeta(input, init);
    if (url.pathname === "/preferences/history" && method === "GET") {
      return jsonResponse(makeHistoryResponse());
    }
    if (url.pathname === "/recommend" && method === "POST") {
      return jsonResponse(makeRecommendationResponse([]));
    }
    throw new Error(`Unexpected request: ${method} ${url.pathname}`);
  });

  render(<App />);

  await user.click(screen.getByRole("button", { name: "Recommend Courses" }));

  await screen.findByText("No recommendations available");
  expect(
    screen.getByText("Try broadening your interests, lowering constraints, or increasing Top N.")
  ).toBeInTheDocument();
});

test("search trims query, enforces top_n cap, and clears results on empty query", async () => {
  const user = userEvent.setup();
  const searchBodies = [];

  global.fetch = vi.fn((input, init) => {
    const { url, method, body } = requestMeta(input, init);
    if (url.pathname === "/preferences/history" && method === "GET") {
      return jsonResponse(makeHistoryResponse());
    }
    if (url.pathname === "/search" && method === "POST") {
      searchBodies.push(body);
      return jsonResponse({
        query: body.query,
        total_candidates: 6,
        returned_count: 1,
        results: [
          {
            course_id: "COMPSCI 2ML3",
            title: "Machine Learning Foundations",
            description: "Machine learning fundamentals.",
            similarity: 0.912345,
          },
        ],
      });
    }
    if (url.pathname === "/recommend-similar" && method === "POST") {
      return jsonResponse({
        course_id: "COMPSCI 2ML3",
        total_candidates: 6,
        returned_count: 0,
        results: [],
      });
    }
    throw new Error(`Unexpected request: ${method} ${url.pathname}`);
  });

  render(<App />);

  const topNInput = screen.getByLabelText("Top N");
  await user.clear(topNInput);
  await user.type(topNInput, "99");

  const searchInput = screen.getByPlaceholderText("Search courses (for example: machine learning)");
  await user.type(searchInput, "   machine learning   ");
  await user.click(screen.getByRole("button", { name: "Search" }));

  await screen.findByRole("heading", { name: "COMPSCI 2ML3" });
  expect(searchBodies).toHaveLength(1);
  expect(searchBodies[0]).toMatchObject({ query: "machine learning", top_n: 50 });

  await user.clear(searchInput);
  await user.type(searchInput, "   ");
  await user.click(screen.getByRole("button", { name: "Search" }));

  await waitFor(() => {
    expect(screen.queryByRole("heading", { name: "COMPSCI 2ML3" })).not.toBeInTheDocument();
  });
  expect(searchBodies).toHaveLength(1);
});

test("like and dismiss interactions rerank/remove cards and prevent repeated actions", async () => {
  const user = userEvent.setup();
  let recommendCallCount = 0;
  let likeCallCount = 0;
  let dismissCallCount = 0;

  const initialResponse = makeRecommendationResponse([
    makeRecommendation({ rank: 1, code: "COMPSCI 2DB3", title: "Database Systems" }),
    makeRecommendation({ rank: 2, code: "COMPSCI 2ML3", title: "Machine Learning Foundations" }),
  ]);
  const afterLikeResponse = makeRecommendationResponse([
    makeRecommendation({ rank: 1, code: "COMPSCI 2ML3", title: "Machine Learning Foundations", rerankDelta: 1 }),
    makeRecommendation({ rank: 2, code: "COMPSCI 2DB3", title: "Database Systems", rerankDelta: -1 }),
  ]);
  const afterDismissResponse = makeRecommendationResponse([
    makeRecommendation({ rank: 1, code: "COMPSCI 2DB3", title: "Database Systems" }),
  ]);

  global.fetch = vi.fn((input, init) => {
    const { url, method } = requestMeta(input, init);

    if (url.pathname === "/preferences/history" && method === "GET") {
      return jsonResponse(makeHistoryResponse());
    }

    if (url.pathname === "/recommend" && method === "POST") {
      recommendCallCount += 1;
      if (recommendCallCount === 1) {
        return jsonResponse(initialResponse);
      }
      if (recommendCallCount === 2) {
        return jsonResponse(afterLikeResponse);
      }
      return jsonResponse(afterDismissResponse);
    }

    if (url.pathname === "/preferences/like" && method === "POST") {
      likeCallCount += 1;
      return jsonResponse(
        makeHistoryResponse({
          total_events: 1,
          liked_courses: ["COMPSCI 2ML3"],
          events: [
            {
              course_code: "COMPSCI 2ML3",
              event_type: "like",
              timestamp: "2026-01-01T00:00:00+00:00",
            },
          ],
        })
      );
    }

    if (url.pathname === "/preferences/dismiss" && method === "POST") {
      dismissCallCount += 1;
      return jsonResponse(
        makeHistoryResponse({
          total_events: 2,
          dismissed_courses: ["COMPSCI 2ML3"],
          events: [
            {
              course_code: "COMPSCI 2ML3",
              event_type: "like",
              timestamp: "2026-01-01T00:00:00+00:00",
            },
            {
              course_code: "COMPSCI 2ML3",
              event_type: "dismiss",
              timestamp: "2026-01-01T00:01:00+00:00",
            },
          ],
        })
      );
    }

    throw new Error(`Unexpected request: ${method} ${url.pathname}`);
  });

  render(<App />);

  await user.click(screen.getByRole("button", { name: "Recommend Courses" }));
  await screen.findByRole("heading", { name: /#1 COMPSCI 2DB3/i });

  const mlCardBefore = screen.getByRole("heading", { name: /#2 COMPSCI 2ML3/i }).closest("article");
  await user.click(within(mlCardBefore).getByRole("button", { name: "Like" }));

  await screen.findByRole("heading", { name: /#1 COMPSCI 2ML3/i });
  const mlCardAfterLike = screen.getByRole("heading", { name: /#1 COMPSCI 2ML3/i }).closest("article");
  const likedButton = within(mlCardAfterLike).getByRole("button", { name: "Liked" });
  expect(likedButton).toBeDisabled();

  await user.click(likedButton);
  expect(likeCallCount).toBe(1);

  await user.click(within(mlCardAfterLike).getByRole("button", { name: "Dismiss" }));

  await waitFor(() => {
    expect(screen.queryByRole("heading", { name: /COMPSCI 2ML3/i })).not.toBeInTheDocument();
  });
  expect(dismissCallCount).toBe(1);
});
