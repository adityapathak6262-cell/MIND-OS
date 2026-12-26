# MIND-OS System Architecture

## Application layout

```text
React + Vite frontend
        | same-origin API requests
        v
FastAPI backend (Python)
        | SQL / JSONB
        v
PostgreSQL database
```

React UI files stay unchanged in `frontend/src/`. Python API code is in `backend/`, curriculum and taxonomy content are JSON files in `backend/data/`, and PostgreSQL migrations/seeds are in `database/`.

PostgreSQL stores queryable identity, workflow, and status fields in relational columns with foreign keys and indexes. JSONB is retained for flexible diagnostic/evidence details and API payloads. Versioned migrations and SQL seed data run once in transactions; startup acquires a PostgreSQL advisory lock so concurrent app instances do not race migration application.

## Request flow

1. The question bank provides curriculum-linked items, answer keys, distractors, and follow-up probes.
2. The Python API evaluates answers against the active question and stores sessions and reviews in PostgreSQL.
3. A follow-up response updates the candidate distribution using the question's configured likelihood ratio. These ratios are authored inputs and still need empirical validation.
4. Class checks, student attempts, and teacher decisions persist in PostgreSQL; the longitudinal policy evaluates stored attempts.
5. Intervention content remains a static JSON catalog served by the backend.

## Experimental models and current limits

TF-IDF Logistic Regression and Linear SVM code remain under `ml/` for offline experiments only; they are not called by the live answer route. Their checked-in scores are low, and reported sample counts conflict with the data-quality report. The live pattern rules cover only a small set of question concepts. Unsupported questions should remain unresolved rather than inherit a guess from a different topic.

## Local development

Run `npm --prefix frontend run dev:backend` and `npm --prefix frontend run dev` in separate terminals. Vite proxies API paths to the Python service. Configure PostgreSQL through `DATABASE_URL`; the backend applies pending versioned SQL migrations and one-time seed data on startup.
