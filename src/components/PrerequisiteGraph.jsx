import { useEffect, useRef, useState } from "react";
import { API_BASE } from "../lib/api.js";
import EmptyState from "./EmptyState.jsx";
import ErrorState from "./ErrorState.jsx";
import LoadingState from "./LoadingState.jsx";

const UNLOCK_LIMIT = 12;
const GRAPH_WIDTH = 920;
const NODE_WIDTH = 200;
const NODE_HEIGHT = 56;
const ROW_SPACING = 72;
const COLUMN_X = { left: 40, center: 360, right: 680 };

function normalizeCode(value) {
  return (value || "").toString().toUpperCase().replace(/\s+/g, " ").trim();
}

function plural(count, word) {
  return `${count} ${word}${count === 1 ? "" : "s"}`;
}

function shortenTitle(title, maxLength = 27) {
  const text = (title || "").trim();
  return text.length <= maxLength ? text : `${text.slice(0, maxLength - 1)}…`;
}

function columnY(index, count, height) {
  if (count <= 1) {
    return height / 2 + 16;
  }
  const totalHeight = ROW_SPACING * (count - 1);
  return (height - totalHeight) / 2 + index * ROW_SPACING + 16;
}

function GraphNode({ node, x, y, tone, onSelect }) {
  const interactive = Boolean(onSelect) && !node.placeholder;
  const handleKeyDown = (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      onSelect(node.code);
    }
  };

  return (
    <g
      className={`graph-node graph-node-${tone} ${node.placeholder ? "graph-node-placeholder" : ""} ${
        interactive ? "graph-node-interactive" : ""
      }`}
      transform={`translate(${x}, ${y - NODE_HEIGHT / 2})`}
      {...(interactive
        ? {
            role: "button",
            tabIndex: 0,
            "aria-label": `Show prerequisite graph for ${node.code}`,
            onClick: () => onSelect(node.code),
            onKeyDown: handleKeyDown,
          }
        : {})}
    >
      <title>{node.placeholder ? node.title : `${node.code}: ${node.title}`}</title>
      <rect width={NODE_WIDTH} height={NODE_HEIGHT} rx="12" ry="12" />
      <text className="graph-node-code" x="12" y="23">
        {node.code}
      </text>
      <text className="graph-node-title" x="12" y="42">
        {shortenTitle(node.title)}
      </text>
    </g>
  );
}

function withPlaceholder(items, label) {
  return items.length > 0 ? items : [{ code: "—", title: label, placeholder: true }];
}

function GraphSvg({ graph, onSelect }) {
  const prerequisites = withPlaceholder(graph.prerequisites, "No listed prerequisites");
  const unlocks = withPlaceholder(graph.unlocks, "Not a prerequisite for others");
  const rows = Math.max(prerequisites.length, unlocks.length, 1);
  const height = Math.max(260, 110 + rows * ROW_SPACING);
  const centerY = height / 2 + 16;

  return (
    <svg
      className="prereq-graph-svg"
      role="img"
      aria-label={`Prerequisite graph for ${graph.course.code}: ${graph.prerequisites.length} prerequisites, ${graph.total_unlocks} unlocked courses`}
      viewBox={`0 0 ${GRAPH_WIDTH} ${height}`}
    >
      <defs>
        <marker id="prereq-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">
          <path d="M 0 0 L 10 5 L 0 10 z" className="graph-arrow-head" />
        </marker>
      </defs>

      <text className="graph-column-label" x={COLUMN_X.left} y="30">
        Prerequisites
      </text>
      <text className="graph-column-label" x={COLUMN_X.center} y="30">
        Selected course
      </text>
      <text className="graph-column-label" x={COLUMN_X.right} y="30">
        Unlocks
      </text>

      {prerequisites.map((node, index) => {
        const y = columnY(index, prerequisites.length, height);
        return (
          <path
            key={`edge-left-${node.code}-${index}`}
            className={`graph-edge ${node.placeholder ? "graph-edge-muted" : ""}`}
            d={`M ${COLUMN_X.left + NODE_WIDTH} ${y} C ${COLUMN_X.left + NODE_WIDTH + 60} ${y}, ${
              COLUMN_X.center - 60
            } ${centerY}, ${COLUMN_X.center - 4} ${centerY}`}
            markerEnd="url(#prereq-arrow)"
          />
        );
      })}
      {unlocks.map((node, index) => {
        const y = columnY(index, unlocks.length, height);
        return (
          <path
            key={`edge-right-${node.code}-${index}`}
            className={`graph-edge ${node.placeholder ? "graph-edge-muted" : ""}`}
            d={`M ${COLUMN_X.center + NODE_WIDTH} ${centerY} C ${COLUMN_X.center + NODE_WIDTH + 60} ${centerY}, ${
              COLUMN_X.right - 60
            } ${y}, ${COLUMN_X.right - 4} ${y}`}
            markerEnd="url(#prereq-arrow)"
          />
        );
      })}

      {prerequisites.map((node, index) => (
        <GraphNode
          key={`left-${node.code}-${index}`}
          node={node}
          x={COLUMN_X.left}
          y={columnY(index, prerequisites.length, height)}
          tone="prereq"
          onSelect={onSelect}
        />
      ))}
      <GraphNode node={graph.course} x={COLUMN_X.center} y={centerY} tone="center" />
      {unlocks.map((node, index) => (
        <GraphNode
          key={`right-${node.code}-${index}`}
          node={node}
          x={COLUMN_X.right}
          y={columnY(index, unlocks.length, height)}
          tone="unlock"
          onSelect={onSelect}
        />
      ))}
    </svg>
  );
}

async function readErrorDetail(response) {
  try {
    const body = await response.json();
    return typeof body?.detail === "string" ? body.detail : "";
  } catch {
    return "";
  }
}

export default function PrerequisiteGraph({ requestedCode = "", requestId = 0 }) {
  const [query, setQuery] = useState("");
  const [graph, setGraph] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [notFoundCode, setNotFoundCode] = useState("");
  const [suggestions, setSuggestions] = useState([]);
  const latestRequestRef = useRef(0);

  async function loadGraph(rawCode) {
    const code = normalizeCode(rawCode);
    if (!code) {
      setError("Enter a course code, for example COMPSCI 2C03.");
      return;
    }

    const requestNumber = latestRequestRef.current + 1;
    latestRequestRef.current = requestNumber;
    setQuery(code);
    setLoading(true);
    setError("");
    setNotFoundCode("");
    setSuggestions([]);

    try {
      const params = new URLSearchParams({ course_code: code, unlock_limit: String(UNLOCK_LIMIT) });
      const response = await fetch(`${API_BASE}/course-graph?${params.toString()}`);

      if (response.status === 404 || response.status === 422) {
        const matches = await findSuggestions(code);
        if (requestNumber !== latestRequestRef.current) {
          return;
        }
        setGraph(null);
        setNotFoundCode(code);
        setSuggestions(matches);
        return;
      }
      if (!response.ok) {
        const detail = await readErrorDetail(response);
        throw new Error(detail || `Request failed with status ${response.status}`);
      }

      const data = await response.json();
      if (requestNumber !== latestRequestRef.current) {
        return;
      }
      setGraph(data);
      setQuery(data.course.code);
    } catch (requestError) {
      if (requestNumber === latestRequestRef.current) {
        const offline = requestError instanceof TypeError;
        setError(
          offline
            ? "Could not reach the API. Make sure the backend is running on port 8000."
            : "Could not load the prerequisite graph right now."
        );
      }
    } finally {
      if (requestNumber === latestRequestRef.current) {
        setLoading(false);
      }
    }
  }

  async function findSuggestions(text) {
    try {
      const response = await fetch(`${API_BASE}/search`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query: text, top_n: 5 }),
      });
      if (!response.ok) {
        return [];
      }
      const data = await response.json();
      return (data.results || []).map((item) => ({ code: item.course_id, title: item.title }));
    } catch {
      return [];
    }
  }

  useEffect(() => {
    if (requestId > 0 && requestedCode) {
      loadGraph(requestedCode);
    }
    // Only re-run when the parent asks for a new course (requestId changes).
  }, [requestId]);

  function handleSubmit(event) {
    event.preventDefault();
    loadGraph(query);
  }

  const hiddenUnlocks = graph ? graph.total_unlocks - graph.unlocks.length : 0;

  return (
    <section className="panel graph-panel" id="prerequisite-graph">
      <div className="result-header">
        <h2>Prerequisite Graph</h2>
        {graph ? (
          <span className="meta-pill">
            {plural(graph.prerequisites.length, "prerequisite")} • {plural(graph.total_unlocks, "unlock")}
          </span>
        ) : null}
      </div>
      <p className="muted">
        See what a course requires and what it leads to. Click any course in the graph to explore from there.
      </p>

      <form className="search-row" onSubmit={handleSubmit}>
        <input
          aria-label="Course code"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Course code (for example: COMPSCI 2C03)"
          disabled={loading}
        />
        <button className="cta search-cta" type="submit" disabled={loading}>
          {loading ? "Loading..." : "Show graph"}
        </button>
      </form>

      {error ? (
        <ErrorState
          title="Prerequisite graph failed"
          message={error}
          retryLabel="Retry"
          onRetry={query ? () => loadGraph(query) : undefined}
          compact
        />
      ) : null}

      {loading && !graph ? <LoadingState label="Building prerequisite graph..." compact /> : null}

      {notFoundCode ? (
        <div className="graph-suggestions">
          <EmptyState
            title={`No course found for "${notFoundCode}"`}
            message={suggestions.length > 0 ? "Did you mean one of these?" : "Check the code and try again."}
            suggestion="Codes look like DEPARTMENT + number, for example MATH 1ZA3."
            compact
          />
          {suggestions.length > 0 ? (
            <div className="graph-suggestion-row">
              {suggestions.map((item) => (
                <button
                  key={item.code}
                  type="button"
                  className="action-btn"
                  onClick={() => loadGraph(item.code)}
                  title={item.title}
                >
                  {item.code}
                </button>
              ))}
            </div>
          ) : null}
        </div>
      ) : null}

      {graph ? (
        <div className={`graph-body ${loading ? "graph-body-busy" : ""}`}>
          <div className="graph-scroll">
            <GraphSvg graph={graph} onSelect={loadGraph} />
          </div>
          <p className="graph-caption">
            <strong>{graph.course.code}</strong> — {graph.course.title}
          </p>
          {graph.course.prerequisite_text ? (
            <p className="muted graph-requirement">Official requirement: {graph.course.prerequisite_text}</p>
          ) : null}
          {hiddenUnlocks > 0 ? (
            <p className="muted graph-requirement">
              Showing {graph.unlocks.length} of {graph.total_unlocks} unlocked courses.
            </p>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
