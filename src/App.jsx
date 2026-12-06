import { useEffect, useMemo, useRef, useState } from "react";
import EmptyState from "./components/EmptyState.jsx";
import ErrorState from "./components/ErrorState.jsx";
import LoadingState from "./components/LoadingState.jsx";
import PrerequisiteGraph from "./components/PrerequisiteGraph.jsx";
import { CinematicFooter } from "@/components/ui/motion-footer";
import ThemeSwitch from "@/components/ui/theme-switch";
import { API_BASE } from "./lib/api.js";

const LOCAL_HISTORY_KEY_PREFIX = "course-rec-preferences";
const DEFAULT_USER_ID = "default_user";

const DEFAULT_FORM = {
  userId: "student_demo",
  degree: "Computer Science",
  goal: "I want practical ML and data systems skills for backend engineering roles.",
  interests: "machine learning, backend, distributed systems, data engineering",
  completedCourses: "COMPSCI 1MD3, COMPSCI 1XC3, MATH 1ZA3",
  topN: 10,
  preferredDifficulty: "intermediate",
};

const DEMO_TOP_N = 6;

const DEMO_PROFILES = [
  {
    id: "ml_builder",
    name: "ML Builder",
    description: "Student aiming for machine learning + data systems roles.",
    payload: {
      degree: "Computer Science",
      goal: "Build practical machine learning and backend engineering skills.",
      interests: ["machine learning", "data engineering", "distributed systems"],
      completed_courses: ["COMPSCI 1MD3", "COMPSCI 1XC3", "MATH 1ZA3"],
      preferred_difficulty: "intermediate",
      top_n: DEMO_TOP_N,
    },
  },
  {
    id: "product_analyst",
    name: "Product Analyst",
    description: "Commerce-focused student with analytics and product interests.",
    payload: {
      degree: "Commerce",
      goal: "Learn analytics, product strategy, and experimentation.",
      interests: ["analytics", "product strategy", "economics", "statistics"],
      completed_courses: ["COMMERCE 1AA3", "ECON 1B03", "MATH 1LS3"],
      preferred_difficulty: "beginner",
      top_n: DEMO_TOP_N,
    },
  },
  {
    id: "advanced_systems",
    name: "Advanced Systems",
    description: "Upper-year student targeting systems, optimization, and AI.",
    payload: {
      degree: "Software Engineering",
      goal: "Prepare for advanced systems and applied AI work.",
      interests: ["operating systems", "optimization", "ai", "performance"],
      completed_courses: ["COMPSCI 2C03", "COMPSCI 2DB3", "SFWRENG 2AA4", "MATH 2Z03"],
      preferred_difficulty: "advanced",
      top_n: DEMO_TOP_N,
    },
  },
];

const EMPTY_INTERACTIONS = {
  likedCourses: [],
  dismissedCourses: [],
};

function parseDelimitedCodes(input) {
  return input
    .split(/[\n,;]+/)
    .map((value) => value.trim().toUpperCase())
    .filter(Boolean);
}

function parseInterests(input) {
  return input
    .split(/[\n,;]+/)
    .map((value) => value.trim())
    .filter(Boolean);
}

function normalizeCourseCode(code) {
  return (code || "").toString().toUpperCase().replace(/\s+/g, " ").trim();
}

function normalizeTopN(value) {
  const parsed = Number(value);
  if (!Number.isFinite(parsed)) {
    return 10;
  }

  return Math.max(1, Math.min(50, Math.round(parsed)));
}

function canonicalizeInteractions(interactions) {
  const likedSet = new Set((interactions?.likedCourses || []).map(normalizeCourseCode).filter(Boolean));
  const dismissedSet = new Set(
    (interactions?.dismissedCourses || []).map(normalizeCourseCode).filter(Boolean)
  );

  for (const code of likedSet) {
    dismissedSet.delete(code);
  }

  return {
    likedCourses: Array.from(likedSet).sort(),
    dismissedCourses: Array.from(dismissedSet).sort(),
  };
}

function difficultyTone(label) {
  if (label === "beginner") return "chip chip-beginner";
  if (label === "advanced") return "chip chip-advanced";
  return "chip chip-intermediate";
}

function rerankTone(delta) {
  if (delta > 0) return "rerank-badge rerank-up";
  if (delta < 0) return "rerank-badge rerank-down";
  return "rerank-badge rerank-stable";
}

function rerankLabel(delta) {
  if (delta > 0) return `Reranked up ${delta}`;
  if (delta < 0) return `Reranked down ${Math.abs(delta)}`;
  return "Rerank stable";
}

function buildHistoryEvents(interactions) {
  const canonical = canonicalizeInteractions(interactions);
  return [
    ...canonical.likedCourses.map((courseCode) => ({
      course_code: courseCode,
      event_type: "like",
    })),
    ...canonical.dismissedCourses.map((courseCode) => ({
      course_code: courseCode,
      event_type: "dismiss",
    })),
  ];
}

function buildRecommendationPayload(form, interactions) {
  return {
    user_id: form.userId.trim() || DEFAULT_USER_ID,
    degree: form.degree.trim(),
    goal: form.goal.trim(),
    interests: parseInterests(form.interests),
    completed_courses: parseDelimitedCodes(form.completedCourses),
    preferred_difficulty: form.preferredDifficulty,
    top_n: normalizeTopN(form.topN),
    user_history: buildHistoryEvents(interactions),
  };
}

function localHistoryKey(userId) {
  return `${LOCAL_HISTORY_KEY_PREFIX}:${userId || DEFAULT_USER_ID}`;
}

function loadLocalInteractions(userId) {
  if (typeof window === "undefined") {
    return EMPTY_INTERACTIONS;
  }

  try {
    const raw = window.localStorage.getItem(localHistoryKey(userId));
    if (!raw) {
      return EMPTY_INTERACTIONS;
    }

    const parsed = JSON.parse(raw);
    return canonicalizeInteractions(parsed);
  } catch {
    return EMPTY_INTERACTIONS;
  }
}

function saveLocalInteractions(userId, interactions) {
  if (typeof window === "undefined") {
    return;
  }

  try {
    window.localStorage.setItem(localHistoryKey(userId), JSON.stringify(canonicalizeInteractions(interactions)));
  } catch {
    // Ignore local storage failures.
  }
}

function applyPreferenceUpdate(previous, courseCode, action) {
  const liked = new Set(previous.likedCourses);
  const dismissed = new Set(previous.dismissedCourses);

  if (action === "like") {
    liked.add(courseCode);
    dismissed.delete(courseCode);
  } else {
    dismissed.add(courseCode);
    liked.delete(courseCode);
  }

  return canonicalizeInteractions({
    likedCourses: Array.from(liked),
    dismissedCourses: Array.from(dismissed),
  });
}

function getPreferenceState(courseCode, interactions) {
  const normalized = normalizeCourseCode(courseCode);
  if (interactions.likedCourses.includes(normalized)) {
    return "liked";
  }

  if (interactions.dismissedCourses.includes(normalized)) {
    return "dismissed";
  }

  return "neutral";
}

function applyInteractionToResponse(previousResponse, courseCode, action) {
  if (!previousResponse) {
    return previousResponse;
  }

  const normalizedCode = normalizeCourseCode(courseCode);
  let nextRecommendations = [...(previousResponse.recommendations || [])];

  if (action === "dismiss") {
    nextRecommendations = nextRecommendations.filter(
      (item) => normalizeCourseCode(item.course.code) !== normalizedCode
    );
  }

  if (action === "like") {
    const likedIndex = nextRecommendations.findIndex(
      (item) => normalizeCourseCode(item.course.code) === normalizedCode
    );
    if (likedIndex > 0) {
      const [likedItem] = nextRecommendations.splice(likedIndex, 1);
      nextRecommendations.unshift(likedItem);
    }
  }

  nextRecommendations = nextRecommendations.map((item, index) => ({
    ...item,
    rank: index + 1,
  }));

  return {
    ...previousResponse,
    returned_count: nextRecommendations.length,
    cache_hit: false,
    recommendations: nextRecommendations,
  };
}

function canonicalizeServerHistory(data) {
  return canonicalizeInteractions({
    likedCourses: data?.liked_courses || [],
    dismissedCourses: data?.dismissed_courses || [],
  });
}

function dedupeRecommendations(recommendations) {
  const byCode = new Map();

  for (const item of recommendations || []) {
    const normalizedCode = normalizeCourseCode(item?.course?.code);
    if (!normalizedCode || byCode.has(normalizedCode)) {
      continue;
    }
    byCode.set(normalizedCode, item);
  }

  return Array.from(byCode.values());
}

function toFriendlyErrorMessage(requestError, fallbackMessage) {
  const rawMessage = requestError?.message || "";
  const normalized = rawMessage.toLowerCase();

  if (!rawMessage) {
    return fallbackMessage;
  }

  if (normalized.includes("failed to fetch") || normalized.includes("networkerror")) {
    return "We could not reach the recommendation service. Check your connection and try again.";
  }

  if (normalized.includes("500")) {
    return "The server hit an issue while processing your request. Please try again.";
  }

  return rawMessage;
}

function getExplanations(item) {
  const explanations = Array.isArray(item?.explanations)
    ? item.explanations.filter((entry) => typeof entry === "string" && entry.trim())
    : [];

  if (explanations.length > 0) {
    return explanations.slice(0, 3);
  }

  return ["Recommended based on your profile and ranking signals."];
}

function formatSimilarityScore(value) {
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) {
    return "0.000";
  }
  return numeric.toFixed(3);
}

function buildRankMap(items) {
  const rankMap = new Map();
  for (const item of items || []) {
    const code = normalizeCourseCode(item?.course?.code);
    if (code && !rankMap.has(code)) {
      rankMap.set(code, Number(item.rank) || 0);
    }
  }
  return rankMap;
}

function rankDeltaLabel(rankMap, recommendation) {
  const code = normalizeCourseCode(recommendation?.course?.code);
  const beforeRank = rankMap.get(code);
  if (!beforeRank) {
    return "new to list";
  }
  const delta = beforeRank - recommendation.rank;
  if (delta > 0) {
    return `up ${delta} (was #${beforeRank})`;
  }
  if (delta < 0) {
    return `down ${Math.abs(delta)} (was #${beforeRank})`;
  }
  return `no change (#${beforeRank})`;
}

export default function App() {
  const [form, setForm] = useState(DEFAULT_FORM);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [response, setResponse] = useState(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchLoading, setSearchLoading] = useState(false);
  const [searchError, setSearchError] = useState("");
  const [searchResponse, setSearchResponse] = useState(null);
  const [similarLoading, setSimilarLoading] = useState(false);
  const [similarError, setSimilarError] = useState("");
  const [similarResponse, setSimilarResponse] = useState(null);
  const [activeSimilarCourseId, setActiveSimilarCourseId] = useState("");
  const [activeSimilarSource, setActiveSimilarSource] = useState("");
  const [selectedDemoProfileId, setSelectedDemoProfileId] = useState(DEMO_PROFILES[0].id);
  const [evaluationLoading, setEvaluationLoading] = useState(false);
  const [evaluationError, setEvaluationError] = useState("");
  const [evaluationResult, setEvaluationResult] = useState(null);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState("");
  const [interactions, setInteractions] = useState(() =>
    loadLocalInteractions(DEFAULT_FORM.userId || DEFAULT_USER_ID)
  );
  const [pendingActions, setPendingActions] = useState({});
  const [recentPreferenceFeedback, setRecentPreferenceFeedback] = useState({});
  const [statusMessage, setStatusMessage] = useState("");
  const [graphRequest, setGraphRequest] = useState({ code: "", id: 0 });

  const latestRequestIdRef = useRef(0);
  // Guard against out-of-order responses when users trigger repeated actions quickly.
  const latestSearchRequestIdRef = useRef(0);
  const latestSimilarRequestIdRef = useRef(0);
  const activeForegroundRequestsRef = useRef(0);
  const feedbackTimeoutsRef = useRef({});

  const effectiveUserId = form.userId.trim() || DEFAULT_USER_ID;

  const requestPayload = useMemo(
    () => buildRecommendationPayload(form, interactions),
    [form, interactions]
  );

  const visibleRecommendations = useMemo(() => {
    if (!response) {
      return [];
    }

    const dismissedSet = new Set(interactions.dismissedCourses);
    return dedupeRecommendations(response.recommendations).filter(
      (item) => !dismissedSet.has(normalizeCourseCode(item.course.code))
    );
  }, [response, interactions.dismissedCourses]);

  const filteredCount = response
    ? Math.max(0, (response.recommendations || []).length - visibleRecommendations.length)
    : 0;

  const evaluationBeforeRankMap = useMemo(
    () => buildRankMap(evaluationResult?.before || []),
    [evaluationResult]
  );

  useEffect(
    () => () => {
      Object.values(feedbackTimeoutsRef.current).forEach((timeoutId) => {
        clearTimeout(timeoutId);
      });
    },
    []
  );

  useEffect(() => {
    let cancelled = false;
    const fallbackInteractions = loadLocalInteractions(effectiveUserId);
    setHistoryError("");
    setInteractions(fallbackInteractions);

    async function fetchHistory() {
      setHistoryLoading(true);
      try {
        const result = await fetch(
          `${API_BASE}/preferences/history?user_id=${encodeURIComponent(effectiveUserId)}`
        );

        if (!result.ok) {
          throw new Error(`Unable to load interaction history (${result.status}).`);
        }

        const data = await result.json();
        if (cancelled) {
          return;
        }

        const canonical = canonicalizeServerHistory(data);
        setInteractions(canonical);
        saveLocalInteractions(effectiveUserId, canonical);
        setHistoryError("");
      } catch {
        if (!cancelled) {
          setInteractions(fallbackInteractions);
          setHistoryError("Could not sync history from server. Using local history.");
        }
      } finally {
        if (!cancelled) {
          setHistoryLoading(false);
        }
      }
    }

    fetchHistory();

    return () => {
      cancelled = true;
    };
  }, [effectiveUserId]);

  async function requestRecommendations(payload = requestPayload, options = {}) {
    const { silent = false, reportError = true } = options;
    const requestId = latestRequestIdRef.current + 1;
    latestRequestIdRef.current = requestId;

    if (!silent) {
      activeForegroundRequestsRef.current += 1;
      setLoading(true);
    }

    if (reportError) {
      setError("");
    }

    try {
      const result = await fetch(`${API_BASE}/recommend`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(payload),
      });

      if (!result.ok) {
        const body = await result.text();
        throw new Error(body || `Request failed with status ${result.status}`);
      }

      const data = await result.json();
      if (requestId !== latestRequestIdRef.current) {
        return null;
      }

      setResponse(data);
      return data;
    } catch (requestError) {
      if (requestId === latestRequestIdRef.current && reportError) {
        setError(toFriendlyErrorMessage(requestError, "We could not load recommendations right now."));
      }
      return null;
    } finally {
      if (!silent) {
        activeForegroundRequestsRef.current = Math.max(0, activeForegroundRequestsRef.current - 1);
        if (activeForegroundRequestsRef.current === 0) {
          setLoading(false);
        }
      }
    }
  }

  async function submitRecommendation(event) {
    event.preventDefault();
    setStatusMessage("Refreshing recommendations...");
    const data = await requestRecommendations();
    setStatusMessage(data ? "Recommendations updated." : "Could not refresh recommendations.");
  }

  async function retryRecommendations() {
    setStatusMessage("Retrying recommendations...");
    const data = await requestRecommendations();
    setStatusMessage(data ? "Recommendations updated." : "Retry failed. Please try again.");
  }

  async function fetchDemoRecommendations(payload) {
    const result = await fetch(`${API_BASE}/recommend`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
    });

    if (!result.ok) {
      const body = await result.text();
      throw new Error(body || `Request failed with status ${result.status}`);
    }

    return result.json();
  }

  async function runEvaluationDemo() {
    const demoProfile = DEMO_PROFILES.find((item) => item.id === selectedDemoProfileId) || DEMO_PROFILES[0];
    if (!demoProfile) {
      return;
    }

    setEvaluationLoading(true);
    setEvaluationError("");
    setEvaluationResult(null);

    const baseUserId = `eval_${demoProfile.id}_${Date.now()}`;
    const basePayload = {
      user_id: baseUserId,
      ...demoProfile.payload,
      user_history: [],
    };

    try {
      const before = await fetchDemoRecommendations(basePayload);
      const beforeResults = before?.recommendations || [];

      if (beforeResults.length === 0) {
        throw new Error("No recommendations returned for this profile.");
      }

      const likedCourseCode = normalizeCourseCode(beforeResults[0]?.course?.code);
      const dismissedCourseCode = normalizeCourseCode(
        beforeResults[1]?.course?.code || beforeResults[0]?.course?.code
      );

      const afterLike = await fetchDemoRecommendations({
        ...basePayload,
        user_history: likedCourseCode
          ? [{ course_code: likedCourseCode, event_type: "like" }]
          : [],
      });

      const afterDismiss = await fetchDemoRecommendations({
        ...basePayload,
        user_history: dismissedCourseCode
          ? [{ course_code: dismissedCourseCode, event_type: "dismiss" }]
          : [],
      });

      setEvaluationResult({
        profile: demoProfile,
        targets: {
          liked: likedCourseCode,
          dismissed: dismissedCourseCode,
        },
        before: beforeResults,
        afterLike: afterLike?.recommendations || [],
        afterDismiss: afterDismiss?.recommendations || [],
      });
      setStatusMessage(`Evaluation demo updated for ${demoProfile.name}.`);
    } catch (requestError) {
      setEvaluationError(
        toFriendlyErrorMessage(requestError, "Could not run evaluation demo right now.")
      );
    } finally {
      setEvaluationLoading(false);
    }
  }

  async function runSearch(rawQuery = searchQuery) {
    const requestId = latestSearchRequestIdRef.current + 1;
    latestSearchRequestIdRef.current = requestId;
    const normalizedQuery = rawQuery.trim();
    if (!normalizedQuery) {
      setSearchResponse(null);
      setSearchError("");
      setSearchLoading(false);
      return null;
    }

    setSearchLoading(true);
    setSearchError("");

    try {
      const result = await fetch(`${API_BASE}/search`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          query: normalizedQuery,
          top_n: normalizeTopN(form.topN),
        }),
      });

      if (!result.ok) {
        const body = await result.text();
        throw new Error(body || `Search failed with status ${result.status}`);
      }

      const data = await result.json();
      if (requestId !== latestSearchRequestIdRef.current) {
        return null;
      }

      setSearchResponse(data);
      setSimilarResponse(null);
      setSimilarError("");
      setActiveSimilarCourseId("");
      setActiveSimilarSource("");
      setStatusMessage(`Found ${data.returned_count} search matches.`);
      return data;
    } catch (requestError) {
      if (requestId === latestSearchRequestIdRef.current) {
        setSearchError(toFriendlyErrorMessage(requestError, "Could not run course search right now."));
      }
      return null;
    } finally {
      if (requestId === latestSearchRequestIdRef.current) {
        setSearchLoading(false);
      }
    }
  }

  function showPrerequisiteGraph(courseCode) {
    setGraphRequest((previous) => ({ code: courseCode, id: previous.id + 1 }));
    document.getElementById("prerequisite-graph")?.scrollIntoView?.({ behavior: "smooth", block: "start" });
  }

  async function submitSearch(event) {
    event.preventDefault();
    await runSearch(searchQuery);
  }

  async function retrySearch() {
    await runSearch(searchQuery);
  }

  async function requestSimilarCourses(courseId, courseTitle = "") {
    const requestId = latestSimilarRequestIdRef.current + 1;
    latestSimilarRequestIdRef.current = requestId;
    const normalizedCourseId = normalizeCourseCode(courseId);
    if (!normalizedCourseId) {
      return;
    }

    setSimilarLoading(true);
    setSimilarError("");
    setSimilarResponse(null);
    setActiveSimilarCourseId(normalizedCourseId);
    setActiveSimilarSource(courseTitle || normalizedCourseId);

    try {
      const result = await fetch(`${API_BASE}/recommend-similar`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          course_id: normalizedCourseId,
          top_n: normalizeTopN(form.topN),
        }),
      });

      if (!result.ok) {
        const body = await result.text();
        throw new Error(body || `Similar-course request failed with status ${result.status}`);
      }

      const data = await result.json();
      if (requestId !== latestSimilarRequestIdRef.current) {
        return;
      }

      setSimilarResponse(data);
      setStatusMessage(`Loaded ${data.returned_count} courses similar to ${normalizedCourseId}.`);
    } catch (requestError) {
      if (requestId === latestSimilarRequestIdRef.current) {
        setSimilarError(toFriendlyErrorMessage(requestError, "Could not load similar courses."));
      }
    } finally {
      if (requestId === latestSimilarRequestIdRef.current) {
        setSimilarLoading(false);
      }
    }
  }

  async function retrySimilarCourses() {
    if (!activeSimilarCourseId) {
      return;
    }
    await requestSimilarCourses(activeSimilarCourseId, activeSimilarSource);
  }

  function updateField(field, value) {
    setForm((previous) => ({
      ...previous,
      [field]: value,
    }));
  }

  function showPreferenceFeedback(courseCode, action) {
    const normalizedCode = normalizeCourseCode(courseCode);
    if (!normalizedCode) {
      return;
    }

    if (feedbackTimeoutsRef.current[normalizedCode]) {
      clearTimeout(feedbackTimeoutsRef.current[normalizedCode]);
    }

    setRecentPreferenceFeedback((previous) => ({
      ...previous,
      [normalizedCode]: action,
    }));

    feedbackTimeoutsRef.current[normalizedCode] = setTimeout(() => {
      setRecentPreferenceFeedback((previous) => {
        const next = { ...previous };
        delete next[normalizedCode];
        return next;
      });
      delete feedbackTimeoutsRef.current[normalizedCode];
    }, 1800);
  }

  async function handlePreferenceAction(courseCode, action) {
    const normalizedCode = normalizeCourseCode(courseCode);
    const currentState = getPreferenceState(normalizedCode, interactions);
    const targetState = action === "like" ? "liked" : "dismissed";
    if (currentState === targetState || pendingActions[normalizedCode]) {
      return;
    }

    setError("");
    const previousInteractions = interactions;
    const previousResponse = response;
    const optimisticNext = applyPreferenceUpdate(previousInteractions, normalizedCode, action);

    setInteractions(optimisticNext);
    saveLocalInteractions(effectiveUserId, optimisticNext);
    setResponse((previous) => applyInteractionToResponse(previous, normalizedCode, action));
    setStatusMessage(`Applying ${action} to ${normalizedCode}...`);

    setPendingActions((previous) => ({
      ...previous,
      [normalizedCode]: action,
    }));

    try {
      const result = await fetch(`${API_BASE}/preferences/${action}`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          user_id: effectiveUserId,
          course_code: normalizedCode,
        }),
      });

      if (!result.ok) {
        throw new Error(`Could not save ${action} action (${result.status}).`);
      }

      const data = await result.json();
      const canonical = canonicalizeServerHistory(data);

      setInteractions(canonical);
      saveLocalInteractions(effectiveUserId, canonical);

      await requestRecommendations(buildRecommendationPayload(form, canonical), {
        silent: true,
        reportError: false,
      });
      showPreferenceFeedback(normalizedCode, action);
      setStatusMessage(`Saved ${action} on ${normalizedCode}. Results reranked.`);
    } catch (requestError) {
      setError(toFriendlyErrorMessage(requestError, "Could not save course preference."));
      setInteractions(previousInteractions);
      saveLocalInteractions(effectiveUserId, previousInteractions);
      setResponse(previousResponse);
      await requestRecommendations(buildRecommendationPayload(form, previousInteractions), {
        silent: true,
        reportError: false,
      });
      setStatusMessage(`Could not save ${action}; reverted local changes.`);
    } finally {
      setPendingActions((previous) => {
        const next = { ...previous };
        delete next[normalizedCode];
        return next;
      });
    }
  }

  return (
    <div className="page-shell">
      <div className="page-bg-orb page-bg-orb-left" />
      <div className="page-bg-orb page-bg-orb-right" />
      <CinematicFooter />
      <header className="top-nav" aria-label="Primary">
        <a className="nav-brand" href="#recommendations">
          CourseRecommender
        </a>
        <nav className="nav-links" aria-label="Sections">
          <a href="#evaluation-demo">Evaluate</a>
          <a href="#course-search">Search</a>
          <a href="#prerequisite-graph">Prerequisites</a>
          <a href="#student-profile">Profile</a>
        </nav>
        <ThemeSwitch className="nav-theme-switch" />
      </header>
      <main className="layout">
        <section className="panel hero-panel">
          <p className="eyebrow">FastAPI + ML Recommender</p>
          <h1>Course Recommendation System</h1>
          <p>
            Semantic matching + prerequisite fit + difficulty alignment, then reranked using
            popularity, recency, and your personal history.
          </p>
        </section>

        <section className="panel evaluation-panel" id="evaluation-demo">
          <div className="result-header">
            <h2>Evaluation Demo</h2>
            <span className="meta-pill">Top {DEMO_TOP_N} comparisons</span>
          </div>
          <p className="muted">
            Run predefined student profiles to compare recommendations before and after a single like or
            dismiss interaction.
          </p>

          <div className="demo-profile-grid">
            {DEMO_PROFILES.map((profile) => {
              const isActive = profile.id === selectedDemoProfileId;
              return (
                <button
                  key={profile.id}
                  type="button"
                  className={`demo-profile-btn ${isActive ? "demo-profile-btn-active" : ""}`}
                  onClick={() => setSelectedDemoProfileId(profile.id)}
                  disabled={evaluationLoading}
                >
                  <strong>{profile.name}</strong>
                  <span>{profile.description}</span>
                  <span>
                    Difficulty: {profile.payload.preferred_difficulty} • Completed:{" "}
                    {profile.payload.completed_courses.length}
                  </span>
                </button>
              );
            })}
          </div>

          <div className="action-row">
            <button
              type="button"
              className="cta search-cta"
              onClick={runEvaluationDemo}
              disabled={evaluationLoading}
            >
              {evaluationLoading ? "Running demo..." : "Run Evaluation Demo"}
            </button>
            {evaluationResult?.targets?.liked ? (
              <span className="meta-pill">Liked target: {evaluationResult.targets.liked}</span>
            ) : null}
            {evaluationResult?.targets?.dismissed ? (
              <span className="meta-pill">Dismissed target: {evaluationResult.targets.dismissed}</span>
            ) : null}
          </div>

          {evaluationError ? (
            <ErrorState
              title="Evaluation request failed"
              message={evaluationError}
              retryLabel="Retry demo"
              onRetry={runEvaluationDemo}
              compact
            />
          ) : null}

          {evaluationLoading && !evaluationResult ? (
            <LoadingState
              label="Running evaluation demo..."
              helperText="Generating baseline and reranked outputs from the existing recommendation API."
              compact
            />
          ) : null}

          {evaluationResult ? (
            <div className="demo-columns">
              <article className="demo-column">
                <h3>Before</h3>
                <ul className="demo-list">
                  {evaluationResult.before.map((item) => (
                    <li key={`before-${item.course.code}`}>
                      <strong>
                        #{item.rank} {item.course.code}
                      </strong>
                      <span>{item.course.title}</span>
                    </li>
                  ))}
                </ul>
              </article>

              <article className="demo-column">
                <h3>After Like</h3>
                <ul className="demo-list">
                  {evaluationResult.afterLike.map((item) => (
                    <li key={`like-${item.course.code}`}>
                      <strong>
                        #{item.rank} {item.course.code}
                      </strong>
                      <span>{item.course.title}</span>
                      <span className="demo-delta">{rankDeltaLabel(evaluationBeforeRankMap, item)}</span>
                    </li>
                  ))}
                </ul>
              </article>

              <article className="demo-column">
                <h3>After Dismiss</h3>
                <ul className="demo-list">
                  {evaluationResult.afterDismiss.map((item) => (
                    <li key={`dismiss-${item.course.code}`}>
                      <strong>
                        #{item.rank} {item.course.code}
                      </strong>
                      <span>{item.course.title}</span>
                      <span className="demo-delta">{rankDeltaLabel(evaluationBeforeRankMap, item)}</span>
                    </li>
                  ))}
                </ul>
              </article>
            </div>
          ) : null}
        </section>

        <section className="panel search-panel" id="course-search">
          <div className="result-header">
            <h2>Quick Search</h2>
            {searchResponse ? (
              <span className="meta-pill">
                {searchResponse.returned_count} of {searchResponse.total_candidates} matches
              </span>
            ) : null}
          </div>

          <form className="search-row" onSubmit={submitSearch}>
            <input
              value={searchQuery}
              onChange={(event) => setSearchQuery(event.target.value)}
              placeholder="Search courses (for example: machine learning)"
              disabled={searchLoading}
            />
            <button className="cta search-cta" type="submit" disabled={searchLoading}>
              {searchLoading ? "Searching..." : "Search"}
            </button>
          </form>

          {searchError ? (
            <ErrorState
              title="Search request failed"
              message={searchError}
              retryLabel="Retry search"
              onRetry={retrySearch}
              compact
            />
          ) : null}
          <h3>Similar Courses</h3>

          {searchLoading && !searchResponse ? (
            <LoadingState
              label="Searching courses..."
              helperText="Using the same TF-IDF semantic pipeline as recommendations."
              compact
            />
          ) : null}

          {searchResponse && searchResponse.results.length > 0 ? (
            <div className="cards search-cards">
              {searchResponse.results.map((item) => (
                <article key={`search-${item.course_id}`} className="course-card">
                  <div className="card-top-row">
                    <h3>{item.course_id}</h3>
                    <span className="similarity-pill">Similarity {formatSimilarityScore(item.similarity)}</span>
                  </div>

                  <button
                    type="button"
                    className="course-link"
                    onClick={() => requestSimilarCourses(item.course_id, item.title)}
                    disabled={similarLoading}
                    title={item.title}
                  >
                    {item.title}
                  </button>
                  <p className="course-description">{item.description}</p>
                </article>
              ))}
            </div>
          ) : null}

          {searchResponse && searchResponse.results.length === 0 && !searchLoading ? (
            <EmptyState
              title="No search results"
              message="No courses matched this query."
              suggestion="Try a broader keyword, course code fragment, or fewer terms."
              compact
            />
          ) : null}

          {searchLoading && searchResponse ? (
            <div className="inline-loading" aria-live="polite">
              <span className="inline-loading-dot" />
              Updating search results...
            </div>
          ) : null}

          <div className="result-header similar-header">
            {similarResponse ? (
              <span className="meta-pill">
                source: {similarResponse.course_id}
                {activeSimilarSource ? ` • ${activeSimilarSource}` : ""}
              </span>
            ) : null}
          </div>

          {similarError ? (
            <ErrorState
              title="Similar-course request failed"
              message={similarError}
              retryLabel="Retry similar"
              onRetry={activeSimilarCourseId ? retrySimilarCourses : undefined}
              compact
            />
          ) : null}

          {similarLoading && !similarResponse ? (
            <LoadingState
              label="Finding similar courses..."
              helperText="Ranking by cosine similarity against course TF-IDF vectors."
              compact
            />
          ) : null}

          {similarResponse && similarResponse.results.length > 0 ? (
            <div className="cards search-cards">
              {similarResponse.results.map((item) => (
                <article key={`similar-${similarResponse.course_id}-${item.course_id}`} className="course-card">
                  <div className="card-top-row">
                    <h3>{item.course_id}</h3>
                    <span className="similarity-pill">Similarity {formatSimilarityScore(item.similarity)}</span>
                  </div>

                  <button
                    type="button"
                    className="course-link"
                    onClick={() => requestSimilarCourses(item.course_id, item.title)}
                    disabled={similarLoading}
                    title={item.title}
                  >
                    {item.title}
                  </button>
                  <p className="course-description">{item.description}</p>
                </article>
              ))}
            </div>
          ) : null}

          {similarResponse && similarResponse.results.length === 0 && !similarLoading ? (
            <EmptyState
              title="No similar courses found"
              message="We could not find close semantic matches for this source course."
              suggestion="Try a different source course or increase Top N."
              compact
            />
          ) : null}

          {similarLoading && similarResponse ? (
            <div className="inline-loading" aria-live="polite">
              <span className="inline-loading-dot" />
              Refreshing similar courses...
            </div>
          ) : null}
        </section>

        <PrerequisiteGraph requestedCode={graphRequest.code} requestId={graphRequest.id} />

        <section className="panel form-panel" id="student-profile">
          <form onSubmit={submitRecommendation}>
            <div className="form-grid">
              <label>
                Student ID
                <input
                  value={form.userId}
                  onChange={(event) => updateField("userId", event.target.value)}
                  placeholder="student_001"
                />
              </label>

              <label>
                Degree / Program
                <input
                  value={form.degree}
                  onChange={(event) => updateField("degree", event.target.value)}
                  placeholder="Computer Science"
                />
              </label>

              <label className="full-row">
                Learning Goal
                <textarea
                  rows={2}
                  value={form.goal}
                  onChange={(event) => updateField("goal", event.target.value)}
                  placeholder="What are you aiming to learn this term?"
                />
              </label>

              <label className="full-row">
                Interests (comma or newline separated)
                <textarea
                  rows={2}
                  value={form.interests}
                  onChange={(event) => updateField("interests", event.target.value)}
                />
              </label>

              <label className="full-row">
                Completed Courses
                <textarea
                  rows={2}
                  value={form.completedCourses}
                  onChange={(event) => updateField("completedCourses", event.target.value)}
                  placeholder="COMPSCI 1MD3, MATH 1ZA3"
                />
              </label>

              <label>
                Preferred Difficulty
                <select
                  value={form.preferredDifficulty}
                  onChange={(event) => updateField("preferredDifficulty", event.target.value)}
                >
                  <option value="beginner">Beginner</option>
                  <option value="intermediate">Intermediate</option>
                  <option value="advanced">Advanced</option>
                </select>
              </label>

              <label>
                Top N
                <input
                  type="number"
                  min={1}
                  max={50}
                  value={form.topN}
                  onChange={(event) => updateField("topN", event.target.value)}
                />
              </label>
            </div>

            <div className="history-summary">
              <span>Liked: {interactions.likedCourses.length}</span>
              <span>Dismissed: {interactions.dismissedCourses.length}</span>
              {historyLoading ? <span>Syncing history...</span> : null}
              {historyError ? <span className="error-text">{historyError}</span> : null}
              {statusMessage ? <span>{statusMessage}</span> : null}
            </div>

            <button className="cta" type="submit" disabled={loading}>
              {loading ? "Generating recommendations..." : "Recommend Courses"}
            </button>
          </form>
        </section>

        <section className="panel result-panel" id="recommendations">
          <div className="result-header">
            <h2>Ranked Results</h2>
            {response ? (
              <span className="meta-pill">
                showing {visibleRecommendations.length} of {response.returned_count}
                {filteredCount > 0 ? ` • hidden dismissed ${filteredCount}` : ""}
                {` • cache: ${response.cache_hit ? "hit" : "miss"}`}
              </span>
            ) : null}
          </div>

          {error && response ? (
            <ErrorState
              title="Some updates failed"
              message={error}
              retryLabel="Retry"
              onRetry={retryRecommendations}
              compact
            />
          ) : null}

          {loading && !response ? (
            <LoadingState
              label="Generating recommendations..."
              helperText="Scoring courses based on your profile and interaction history."
            />
          ) : error && !response ? (
            <ErrorState
              title="Unable to load recommendations"
              message={error}
              retryLabel="Retry"
              onRetry={retryRecommendations}
            />
          ) : !response ? (
            <p className="muted">Submit your profile to view recommendations.</p>
          ) : visibleRecommendations.length === 0 ? (
            <EmptyState
              title="No recommendations available"
              message="We could not find strong matches from the current inputs."
              suggestion="Try broadening your interests, lowering constraints, or increasing Top N."
            />
          ) : (
            <div className={`cards ${loading ? "cards-loading" : ""}`}>
              {visibleRecommendations.map((item) => {
                const preferenceState = getPreferenceState(item.course.code, interactions);
                const normalizedCode = normalizeCourseCode(item.course.code);
                const pendingAction = pendingActions[normalizedCode] || "";
                const actionPending = Boolean(pendingAction);
                const recentFeedback = recentPreferenceFeedback[normalizedCode] || "";
                const explanations = getExplanations(item);

                return (
                  <article
                    key={item.course.code}
                    className={`course-card ${preferenceState === "liked" ? "course-card-liked" : ""} ${
                      preferenceState === "dismissed" ? "course-card-dismissed" : ""
                    } ${actionPending ? "course-card-busy" : ""}`}
                  >
                    <div className="card-top-row">
                      <h3>
                        #{item.rank} {item.course.code}
                      </h3>
                      <span className={difficultyTone(item.course.difficulty)}>{item.course.difficulty}</span>
                    </div>

                    <button
                      type="button"
                      className="course-link"
                      onClick={() => requestSimilarCourses(item.course.code, item.course.title)}
                      disabled={similarLoading}
                      title={item.course.title}
                    >
                      {item.course.title}
                    </button>
                    <p className="course-description">{item.course.description}</p>

                    <div className="score-grid">
                      <span>Final: {item.score_breakdown.final_score.toFixed(3)}</span>
                      <span>Base: {item.score_breakdown.base_score.toFixed(3)}</span>
                      <span>Popularity: +{item.score_breakdown.popularity_boost.toFixed(3)}</span>
                      <span>Recency: +{item.score_breakdown.recency_boost.toFixed(3)}</span>
                      <span>History: {item.score_breakdown.history_boost.toFixed(3)}</span>
                    </div>

                    <div className="preference-state-row">
                      <span className={rerankTone(item.rerank_delta)}>{rerankLabel(item.rerank_delta)}</span>
                      {preferenceState === "liked" ? <span className="preference-pill liked-pill">Liked</span> : null}
                      {preferenceState === "dismissed" ? (
                        <span className="preference-pill dismissed-pill">Dismissed</span>
                      ) : null}
                    </div>

                    {item.missing_prerequisites.length > 0 ? (
                      <p className="warning-text">
                        Missing prerequisites: {item.missing_prerequisites.join(", ")}
                      </p>
                    ) : null}

                    <ul className="reason-list">
                      {item.reasons.slice(0, 4).map((reason) => (
                        <li key={`${item.course.code}-${reason}`}>{reason}</li>
                      ))}
                    </ul>

                    <section className="why-box">
                      <p className="why-title">Why this was recommended</p>
                      <ul className="why-list">
                        {explanations.map((explanation) => (
                          <li key={`${item.course.code}-${explanation}`}>{explanation}</li>
                        ))}
                      </ul>
                    </section>

                    <div className="action-row">
                      <button
                        type="button"
                        className="action-btn"
                        onClick={() => requestSimilarCourses(item.course.code, item.course.title)}
                        disabled={similarLoading || loading || actionPending}
                      >
                        {similarLoading ? "Loading..." : "Recommend Similar"}
                      </button>
                      <button
                        type="button"
                        className="action-btn"
                        onClick={() => showPrerequisiteGraph(item.course.code)}
                      >
                        Prerequisites
                      </button>
                      <button
                        type="button"
                        className={`action-btn action-btn-like ${
                          preferenceState === "liked" ? "action-btn-active-like" : ""
                        } ${pendingAction === "like" ? "action-btn-pending" : ""}`}
                        onClick={() => handlePreferenceAction(item.course.code, "like")}
                        disabled={actionPending || loading || preferenceState === "liked"}
                      >
                        {pendingAction === "like" ? "Saving..." : preferenceState === "liked" ? "Liked" : "Like"}
                      </button>
                      <button
                        type="button"
                        className={`action-btn action-btn-dismiss ${
                          preferenceState === "dismissed" ? "action-btn-active-dismiss" : ""
                        } ${pendingAction === "dismiss" ? "action-btn-pending" : ""}`}
                        onClick={() => handlePreferenceAction(item.course.code, "dismiss")}
                        disabled={actionPending || loading || preferenceState === "dismissed"}
                      >
                        {pendingAction === "dismiss"
                          ? "Saving..."
                          : preferenceState === "dismissed"
                            ? "Dismissed"
                            : "Dismiss"}
                      </button>
                    </div>

                    {actionPending ? <p className="action-feedback">Saving preference...</p> : null}
                    {!actionPending && recentFeedback === "like" ? (
                      <p className="action-feedback action-feedback-success">Like saved</p>
                    ) : null}
                    {!actionPending && recentFeedback === "dismiss" ? (
                      <p className="action-feedback action-feedback-success">Dismiss saved</p>
                    ) : null}
                  </article>
                );
              })}
            </div>
          )}

          {loading && response ? (
            <div className="inline-loading">
              <span className="inline-loading-dot" />
              Refreshing recommendations...
            </div>
          ) : null}
        </section>
      </main>
    </div>
  );
}
