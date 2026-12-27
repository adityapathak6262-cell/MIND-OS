CREATE TABLE IF NOT EXISTS audit_events (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    actor TEXT NOT NULL,
    role TEXT NOT NULL,
    action TEXT NOT NULL,
    resource TEXT NOT NULL,
    status_code INTEGER NOT NULL,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE diagnostic_sessions ADD COLUMN IF NOT EXISTS tenant_id TEXT;
ALTER TABLE student_profiles ADD COLUMN IF NOT EXISTS tenant_id TEXT;
ALTER TABLE class_checks ADD COLUMN IF NOT EXISTS tenant_id TEXT;
ALTER TABLE class_submissions ADD COLUMN IF NOT EXISTS tenant_id TEXT;
ALTER TABLE student_attempts ADD COLUMN IF NOT EXISTS tenant_id TEXT;

UPDATE diagnostic_sessions SET tenant_id = 'demo' WHERE tenant_id IS NULL;
UPDATE student_profiles SET tenant_id = 'demo' WHERE tenant_id IS NULL;
UPDATE class_checks SET tenant_id = 'demo' WHERE tenant_id IS NULL;
UPDATE class_submissions SET tenant_id = 'demo' WHERE tenant_id IS NULL;
UPDATE student_attempts SET tenant_id = 'demo' WHERE tenant_id IS NULL;

ALTER TABLE diagnostic_sessions ALTER COLUMN tenant_id SET NOT NULL;
ALTER TABLE student_profiles ALTER COLUMN tenant_id SET NOT NULL;
ALTER TABLE class_checks ALTER COLUMN tenant_id SET NOT NULL;
ALTER TABLE class_submissions ALTER COLUMN tenant_id SET NOT NULL;
ALTER TABLE student_attempts ALTER COLUMN tenant_id SET NOT NULL;

ALTER TABLE class_checks
    DROP CONSTRAINT class_checks_parent_check_id_fkey;
ALTER TABLE class_submissions
    DROP CONSTRAINT class_submissions_check_id_fkey;
ALTER TABLE class_checks
    DROP CONSTRAINT class_checks_pkey,
    ADD CONSTRAINT class_checks_pkey PRIMARY KEY (tenant_id, id),
    ADD CONSTRAINT class_checks_tenant_parent_fk
        FOREIGN KEY (tenant_id, parent_check_id)
        REFERENCES class_checks (tenant_id, id);
ALTER TABLE diagnostic_sessions
    DROP CONSTRAINT diagnostic_sessions_pkey,
    ADD CONSTRAINT diagnostic_sessions_pkey PRIMARY KEY (tenant_id, id);
ALTER TABLE student_profiles
    DROP CONSTRAINT student_profiles_pkey,
    ADD CONSTRAINT student_profiles_pkey PRIMARY KEY (tenant_id, student_id);
ALTER TABLE class_submissions
    DROP CONSTRAINT class_submissions_pkey,
    ADD CONSTRAINT class_submissions_pkey PRIMARY KEY (tenant_id, id),
    DROP CONSTRAINT IF EXISTS class_submissions_check_id_student_id_key,
    ADD CONSTRAINT class_submissions_tenant_check_student_key
        UNIQUE (tenant_id, check_id, student_id),
    ADD CONSTRAINT class_submissions_tenant_check_fk
        FOREIGN KEY (tenant_id, check_id)
        REFERENCES class_checks (tenant_id, id) ON DELETE CASCADE;
ALTER TABLE student_attempts
    DROP CONSTRAINT student_attempts_pkey,
    ADD CONSTRAINT student_attempts_pkey PRIMARY KEY (tenant_id, id);

CREATE INDEX IF NOT EXISTS diagnostic_sessions_tenant_student_created_idx
    ON diagnostic_sessions (tenant_id, student_id, created_at DESC);
CREATE INDEX IF NOT EXISTS student_profiles_tenant_idx
    ON student_profiles (tenant_id, student_id);
CREATE INDEX IF NOT EXISTS class_checks_tenant_parent_created_idx
    ON class_checks (tenant_id, parent_check_id, created_at DESC);
CREATE INDEX IF NOT EXISTS class_submissions_tenant_check_idx
    ON class_submissions (tenant_id, check_id, submitted_at);
CREATE INDEX IF NOT EXISTS student_attempts_tenant_topic_idx
    ON student_attempts (tenant_id, student_id, concept_id, attempt_timestamp, id);
CREATE INDEX IF NOT EXISTS audit_events_tenant_time_idx
    ON audit_events (tenant_id, occurred_at DESC);

ALTER TABLE diagnostic_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE diagnostic_sessions FORCE ROW LEVEL SECURITY;
ALTER TABLE student_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE student_profiles FORCE ROW LEVEL SECURITY;
ALTER TABLE class_checks ENABLE ROW LEVEL SECURITY;
ALTER TABLE class_checks FORCE ROW LEVEL SECURITY;
ALTER TABLE class_submissions ENABLE ROW LEVEL SECURITY;
ALTER TABLE class_submissions FORCE ROW LEVEL SECURITY;
ALTER TABLE student_attempts ENABLE ROW LEVEL SECURITY;
ALTER TABLE student_attempts FORCE ROW LEVEL SECURITY;
ALTER TABLE audit_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_events FORCE ROW LEVEL SECURITY;

CREATE POLICY diagnostic_sessions_tenant_policy ON diagnostic_sessions
    USING (tenant_id = current_setting('app.tenant_id', TRUE))
    WITH CHECK (tenant_id = current_setting('app.tenant_id', TRUE));
CREATE POLICY student_profiles_tenant_policy ON student_profiles
    USING (tenant_id = current_setting('app.tenant_id', TRUE))
    WITH CHECK (tenant_id = current_setting('app.tenant_id', TRUE));
CREATE POLICY class_checks_tenant_policy ON class_checks
    USING (tenant_id = current_setting('app.tenant_id', TRUE))
    WITH CHECK (tenant_id = current_setting('app.tenant_id', TRUE));
CREATE POLICY class_submissions_tenant_policy ON class_submissions
    USING (tenant_id = current_setting('app.tenant_id', TRUE))
    WITH CHECK (tenant_id = current_setting('app.tenant_id', TRUE));
CREATE POLICY student_attempts_tenant_policy ON student_attempts
    USING (tenant_id = current_setting('app.tenant_id', TRUE))
    WITH CHECK (tenant_id = current_setting('app.tenant_id', TRUE));
CREATE POLICY audit_events_tenant_policy ON audit_events
    USING (tenant_id = current_setting('app.tenant_id', TRUE))
    WITH CHECK (tenant_id = current_setting('app.tenant_id', TRUE));
