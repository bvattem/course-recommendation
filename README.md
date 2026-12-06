# AI-Powered Course Recommendation System

Personalized course recommendations with explainable ranking, built with Python, FastAPI, and React.

Developed a personalized course recommendation engine using scikit-learn TF-IDF and cosine similarity, with two-stage ranking and reranking based on semantic fit, prerequisites, difficulty, popularity, and user feedback, exposing predictions through FastAPI REST APIs for a React frontend dashboard.

Built explainable recommendations with score breakdowns and reasons for each result, added like/dismiss personalization and TTL caching for repeat requests, and shipped the system with backend and frontend unit tests.

## How it works

```
Student profile (degree, goal, interests, completed courses, preferred difficulty)
  → [Candidate retrieval] TF-IDF vectors + cosine similarity; keep courses that match the
    profile (plus courses similar to ones the student liked)
  → [Primary rank] semantic similarity + prerequisite coverage + difficulty alignment
  → [Reranker] popularity boost + recency boost + history boost (like/dismiss)
  → Top results with score_breakdown, reasons, and explanations
```

Prerequisites are parsed from the catalog's free-text requirements into AND groups of OR
alternatives, so "COMPSCI 1XC3 or 1XD3; MATH 1ZA3" means *one of* the first two *and* the third.

## Tech Stack

Backend:
- Python, FastAPI, Pydantic + pydantic-settings
- scikit-learn (TF-IDF + cosine similarity)
- NumPy, Uvicorn
- Pytest + FastAPI TestClient

Frontend:
- React 19, Vite, Fetch API
- Vitest + Testing Library

Data:
- Course catalog JSON (`data/processed/courses.json`)
- User interaction log JSON (`data/processed/user_interactions.json`)

## Features

- Personalized recommendations from a student profile, not just keyword search
- Two-stage ranking + reranking, with `base_rank`, `rank`, and `rerank_delta` shown
- Like / dismiss personalization — liked courses boost similar ones, dismissed ones are filtered out
- Explainable results — each recommendation returns `reasons`, `explanations`, and `score_breakdown`
- Search + recommend similar — `POST /search` and `POST /recommend-similar` using the same TF-IDF index
- Prerequisite graph — see what a course requires and what it unlocks, and click through the graph to explore
- Caching — in-memory TTL cache, default 300s, 512 entries, with `cache_hit` in responses

## API Endpoints

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | /health | Service status + loaded course count |
| POST | /recommend | Ranked recommendations with explanations and score breakdown |
| POST | /search | Semantic course search |
| POST | /recommend-similar | Similar courses to a given course code |
| POST | /preferences/like | Record a like event |
| POST | /preferences/dismiss | Record a dismiss event |
| GET | /preferences/history?user_id=... | Fetch active and historical preference events |
| GET | /course-graph?course_code=... | Direct prerequisites and unlocked courses for one course |

Example `POST /recommend`:

```json
{
  "user_id": "student_001",
  "degree": "Computer Science",
  "goal": "Build practical ML and backend skills",
  "interests": ["machine learning", "data engineering"],
  "completed_courses": ["COMPSCI 1MD3", "MATH 1ZA3"],
  "preferred_difficulty": "intermediate",
  "top_n": 10
}
```

## Run Locally

**Prerequisites:** Python 3.11+, Node.js 20.19+, Git.

### 1. Clone

```bash
git clone https://github.com/bvattem/course-recommendation.git
cd course-recommendation
```

### 2. Start the backend

macOS / Linux:

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Windows (PowerShell):

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt -r requirements-dev.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### 3. Start the frontend (new terminal, from the repo root)

```bash
cp .env.example .env        # Windows: copy .env.example .env
npm install
npm run dev
```

### 4. Open the app

- Frontend: http://localhost:5173
- API docs: http://localhost:8000/docs

No database or API keys are needed: the course catalog ships in `data/processed/courses.json`.

### Configuration

All settings are optional. See `.env.example` (frontend) and `backend/.env.example` (backend, `COURSE_REC_` prefix) for cache size, CORS origins and abuse limits.

## Tests

From the repo root, with the backend virtual environment active:

```bash
pytest -q        # backend: 20 tests
npm test         # frontend: 13 tests
```

## Project Structure

```
backend/app/
  api/routes/          FastAPI endpoints (recommendations, preferences, course graph)
  services/            RecommendationEngine, CourseRepository, CourseGraph, TTLCache, UserInteractionStore
  models/schemas.py    Pydantic request/response models and input validation
backend/tests/         Pytest suite with a small fixture catalog
src/
  App.jsx              Main UI: profile form, recommendations, search, evaluation demo
  components/          Prerequisite graph, loading/empty/error states, theme switch
data/processed/        Course catalog (JSON + CSV) and demo interaction log
data/scripts/          Catalog scraper and JSON-to-CSV converter
```

## Data Pipeline

The catalog in `data/processed/courses.json` is already included, so you only need this to refresh it:

```bash
pip install -r data/scripts/requirements.txt
python data/scripts/Webscraper.py      # scrape the public academic calendar into courses.json
python data/scripts/CSV_Converter.py   # optional: export courses.csv
```

## Design Notes
Zero-setup demo: no login or database needed. Preferences are saved per user_id to a local JSON file, so anyone can clone and run it in minutes.
Hardened API: strict input validation, catalog-checked course codes, capped storage per user and locked-down CORS.
Built to extend: preference storage lives in one class (UserInteractionStore), so swapping in a database or adding authentication and rate limiting is a contained change.

## Next Step

Replace the TF-IDF candidate retrieval stage with embeddings (Hugging Face Transformers + Pinecone) and keep the current ranking and reranking stages for explainability. TF-IDF is fast and explainable, but weaker on deep semantic context than embeddings.
