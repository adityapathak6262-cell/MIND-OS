CREATE TABLE IF NOT EXISTS diagnostic_sessions (
    id TEXT PRIMARY KEY,
    student_id TEXT NOT NULL,
    payload JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS diagnostic_sessions_student_created_idx
    ON diagnostic_sessions (student_id, created_at DESC);

CREATE TABLE IF NOT EXISTS student_profiles (
    student_id TEXT PRIMARY KEY,
    payload JSONB NOT NULL
);

CREATE TABLE IF NOT EXISTS class_checks (
    id TEXT PRIMARY KEY,
    parent_check_id TEXT REFERENCES class_checks(id),
    question_id TEXT NOT NULL,
    is_reteach BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL,
    payload JSONB NOT NULL
);

CREATE INDEX IF NOT EXISTS class_checks_parent_idx ON class_checks (parent_check_id);

CREATE TABLE IF NOT EXISTS class_submissions (
    id TEXT PRIMARY KEY,
    check_id TEXT NOT NULL REFERENCES class_checks(id) ON DELETE CASCADE,
    student_id TEXT NOT NULL,
    submitted_at TIMESTAMPTZ NOT NULL,
    payload JSONB NOT NULL,
    UNIQUE (check_id, student_id)
);

CREATE INDEX IF NOT EXISTS class_submissions_check_idx ON class_submissions (check_id, submitted_at);

CREATE TABLE IF NOT EXISTS student_attempts (
    id TEXT PRIMARY KEY,
    student_id TEXT NOT NULL,
    concept_id TEXT NOT NULL,
    attempt_timestamp TIMESTAMPTZ NOT NULL,
    payload JSONB NOT NULL
);

CREATE INDEX IF NOT EXISTS student_attempts_topic_idx
    ON student_attempts (student_id, concept_id, attempt_timestamp, id);
