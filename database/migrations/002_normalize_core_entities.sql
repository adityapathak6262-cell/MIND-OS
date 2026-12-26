CREATE TABLE IF NOT EXISTS schema_seeds (
    filename TEXT PRIMARY KEY,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE diagnostic_sessions
    ADD COLUMN IF NOT EXISTS student_name TEXT,
    ADD COLUMN IF NOT EXISTS question_id TEXT,
    ADD COLUMN IF NOT EXISTS concept_id TEXT;

UPDATE diagnostic_sessions
SET student_name = COALESCE(NULLIF(payload->>'student_name', ''), 'Student'),
    question_id = COALESCE(NULLIF(payload->>'question_id', ''), ''),
    concept_id = COALESCE(NULLIF(payload->>'concept_id', ''), '');

ALTER TABLE diagnostic_sessions
    ALTER COLUMN student_name SET NOT NULL,
    ALTER COLUMN question_id SET NOT NULL,
    ALTER COLUMN concept_id SET NOT NULL;

CREATE INDEX IF NOT EXISTS diagnostic_sessions_concept_created_idx
    ON diagnostic_sessions (concept_id, created_at DESC);

ALTER TABLE student_profiles
    ADD COLUMN IF NOT EXISTS name TEXT,
    ADD COLUMN IF NOT EXISTS class_level TEXT,
    ADD COLUMN IF NOT EXISTS target_subject TEXT,
    ADD COLUMN IF NOT EXISTS completed_sessions INTEGER;

UPDATE student_profiles
SET name = COALESCE(NULLIF(payload->>'name', ''), 'Student'),
    class_level = COALESCE(NULLIF(payload->>'class_level', ''), 'Class 7'),
    target_subject = COALESCE(NULLIF(payload->>'target_subject', ''), 'Mathematics'),
    completed_sessions = COALESCE((payload->>'completed_sessions')::INTEGER, 0);

ALTER TABLE student_profiles
    ALTER COLUMN name SET NOT NULL,
    ALTER COLUMN class_level SET NOT NULL,
    ALTER COLUMN target_subject SET NOT NULL,
    ALTER COLUMN completed_sessions SET DEFAULT 0,
    ALTER COLUMN completed_sessions SET NOT NULL;

ALTER TABLE class_checks
    ADD COLUMN IF NOT EXISTS code TEXT,
    ADD COLUMN IF NOT EXISTS title TEXT,
    ADD COLUMN IF NOT EXISTS class_level TEXT,
    ADD COLUMN IF NOT EXISTS subject TEXT,
    ADD COLUMN IF NOT EXISTS chapter TEXT,
    ADD COLUMN IF NOT EXISTS concept_id TEXT,
    ADD COLUMN IF NOT EXISTS status TEXT;

UPDATE class_checks
SET code = COALESCE(NULLIF(payload->>'code', ''), id),
    title = COALESCE(NULLIF(payload->>'title', ''), id),
    class_level = COALESCE(NULLIF(payload->>'class_level', ''), 'Class 7'),
    subject = COALESCE(NULLIF(payload->>'subject', ''), 'Mathematics'),
    chapter = COALESCE(NULLIF(payload->>'chapter', ''), 'General'),
    concept_id = COALESCE(NULLIF(payload->>'concept_id', ''), ''),
    status = COALESCE(NULLIF(payload->>'status', ''), 'active');

ALTER TABLE class_checks
    ALTER COLUMN code SET NOT NULL,
    ALTER COLUMN title SET NOT NULL,
    ALTER COLUMN class_level SET NOT NULL,
    ALTER COLUMN subject SET NOT NULL,
    ALTER COLUMN chapter SET NOT NULL,
    ALTER COLUMN concept_id SET NOT NULL,
    ALTER COLUMN status SET DEFAULT 'active',
    ALTER COLUMN status SET NOT NULL;

CREATE INDEX IF NOT EXISTS class_checks_concept_created_idx
    ON class_checks (concept_id, created_at DESC);

ALTER TABLE class_submissions
    ADD COLUMN IF NOT EXISTS student_name TEXT,
    ADD COLUMN IF NOT EXISTS student_answer TEXT,
    ADD COLUMN IF NOT EXISTS student_explanation TEXT,
    ADD COLUMN IF NOT EXISTS confidence NUMERIC,
    ADD COLUMN IF NOT EXISTS is_understood BOOLEAN,
    ADD COLUMN IF NOT EXISTS teacher_reviewed BOOLEAN,
    ADD COLUMN IF NOT EXISTS teacher_note TEXT;

UPDATE class_submissions
SET student_name = COALESCE(NULLIF(payload->>'student_name', ''), 'Student'),
    student_answer = COALESCE(payload->>'student_answer', ''),
    student_explanation = COALESCE(payload->>'student_explanation', ''),
    confidence = COALESCE((payload->>'confidence')::NUMERIC, 3),
    is_understood = COALESCE((payload->>'is_understood')::BOOLEAN, FALSE),
    teacher_reviewed = COALESCE((payload->>'teacher_reviewed')::BOOLEAN, FALSE),
    teacher_note = payload->>'teacher_note';

ALTER TABLE class_submissions
    ALTER COLUMN student_name SET NOT NULL,
    ALTER COLUMN student_answer SET NOT NULL,
    ALTER COLUMN student_explanation SET DEFAULT '',
    ALTER COLUMN student_explanation SET NOT NULL,
    ALTER COLUMN confidence SET DEFAULT 3,
    ALTER COLUMN confidence SET NOT NULL,
    ALTER COLUMN is_understood SET NOT NULL,
    ALTER COLUMN teacher_reviewed SET DEFAULT FALSE,
    ALTER COLUMN teacher_reviewed SET NOT NULL;

CREATE INDEX IF NOT EXISTS class_submissions_student_idx
    ON class_submissions (student_id, submitted_at DESC);

ALTER TABLE student_attempts
    ADD COLUMN IF NOT EXISTS student_name TEXT,
    ADD COLUMN IF NOT EXISTS check_id TEXT,
    ADD COLUMN IF NOT EXISTS question_id TEXT,
    ADD COLUMN IF NOT EXISTS attempt_type TEXT,
    ADD COLUMN IF NOT EXISTS question_type TEXT,
    ADD COLUMN IF NOT EXISTS is_understood BOOLEAN;

UPDATE student_attempts
SET student_name = COALESCE(NULLIF(payload->>'student_name', ''), 'Student'),
    check_id = COALESCE(NULLIF(payload->>'check_id', ''), ''),
    question_id = COALESCE(NULLIF(payload->>'question_id', ''), ''),
    attempt_type = COALESCE(NULLIF(payload->>'attempt_type', ''), 'first_attempt'),
    question_type = COALESCE(NULLIF(payload->>'question_type', ''), 'diagnostic_initial'),
    is_understood = COALESCE((payload->>'is_understood')::BOOLEAN, FALSE);

ALTER TABLE student_attempts
    ALTER COLUMN student_name SET NOT NULL,
    ALTER COLUMN check_id SET NOT NULL,
    ALTER COLUMN question_id SET NOT NULL,
    ALTER COLUMN attempt_type SET NOT NULL,
    ALTER COLUMN question_type SET NOT NULL,
    ALTER COLUMN is_understood SET NOT NULL;

CREATE INDEX IF NOT EXISTS student_attempts_check_idx
    ON student_attempts (check_id, attempt_timestamp DESC);
