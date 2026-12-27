import os
import unittest
import uuid
from contextlib import contextmanager

TEST_DATABASE_URL = os.getenv("MIND_OS_TEST_DATABASE_URL")
if TEST_DATABASE_URL:
    os.environ["DATABASE_URL"] = TEST_DATABASE_URL

from fastapi.testclient import TestClient
from psycopg.errors import ForeignKeyViolation

from backend.db import execute_script, initialize_database, run_seed_once
from backend.main import app


@contextmanager
def demo_connection():
    with app.state.pool.connection() as conn:
        with conn.transaction():
            conn.execute("SELECT set_config('app.tenant_id', 'demo', TRUE)")
            yield conn


@unittest.skipUnless(TEST_DATABASE_URL, "Set MIND_OS_TEST_DATABASE_URL to an isolated PostgreSQL test database.")
class TestBackendApi(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.client.__enter__()

    def tearDown(self):
        if self.client:
            self.client.__exit__(None, None, None)

    def test_static_contracts_and_demo_seed(self):
        health = self.client.get("/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json()["curriculum_concepts_count"], 19)
        self.assertEqual(health.json()["diagnostic_questions_count"], 8)

        self.assertEqual(self.client.get("/questions").json()["total"], 8)
        self.assertEqual(self.client.get("/api/taxonomy").json()["total_entries"], 50)
        checks = {
            item["id"]: item
            for item in self.client.get("/class-checks").json()["checks"]
        }
        self.assertEqual(checks["CHK-DEMO-01"]["submissions_count"], 6)
        self.assertEqual(checks["CHK-DEMO-01-RETEACH"]["submissions_count"], 4)

    def test_diagnostic_verification_persists_session(self):
        student_id = f"API-{uuid.uuid4().hex[:8]}"
        started = self.client.post(
            "/diagnostics/start",
            json={"student_id": student_id, "question_id": "Q-FRAC-01"},
        ).json()
        session_id = started["session_id"]
        answer = self.client.post(
            f"/diagnostics/{session_id}/answer",
            json={
                "student_answer": "2/5",
                "student_explanation": "I added the top and bottom numbers.",
            },
        ).json()
        self.assertTrue(answer["requires_targeted_verification"])
        self.assertEqual(answer["diagnosis"]["candidate_gap"], "C4")

        option_key = answer["targeted_followup"]["options"][0]["key"]
        verified = self.client.post(
            f"/diagnostics/{session_id}/verify",
            json={"option_key": option_key},
        )
        self.assertEqual(verified.status_code, 200)
        self.assertIn("bayesian_steps", verified.json()["bayesian_update"])
        progress = self.client.get(f"/students/{student_id}/progress").json()
        self.assertEqual(progress["recent_sessions"][0]["id"], session_id)
        self.assertGreaterEqual(
            self.client.get("/teacher/analytics").json()["total_diagnostics_run"], 1
        )

    def test_reassessment_intervention_and_teacher_review(self):
        started = self.client.post(
            "/diagnostics/start",
            json={"student_id": f"REASSESS-{uuid.uuid4().hex[:8]}", "question_id": "Q-FRAC-01"},
        ).json()
        session_id = started["session_id"]
        reassessment = self.client.post(
            "/reassessments/start", json={"session_id": session_id}
        ).json()["reassessment_question"]
        result = self.client.post(
            f"/reassessments/{session_id}/submit",
            json={"student_answer": reassessment["expected_answer"]},
        )
        self.assertTrue(result.json()["reassessment_result"]["is_correct"])
        intervention = self.client.post(
            "/interventions/recommend", json={"session_id": session_id}
        ).json()["intervention"]
        self.assertEqual(intervention["concept_id"], "MATH-FRAC-ADD-DIFF-DENOM")
        generic = self.client.post(
            "/interventions/recommend",
            json={"gap_type": "C2", "concept_id": "MATH-UNMAPPED"},
        ).json()["intervention"]
        self.assertEqual(generic["concept_id"], "MATH-UNMAPPED")

        review = self.client.post(
            "/teacher/review",
            json={"session_id": session_id, "teacher_notes": "Reviewed."},
        )
        self.assertTrue(review.json()["success"])

        student_id = f"TEACHER-{uuid.uuid4().hex[:8]}"
        evidence_review = self.client.post(
            "/api/evidence/teacher-review",
            json={
                "student_id": student_id,
                "concept_id": "MATH-FRAC-ADD-DIFF-DENOM",
                "decision": "confirmed",
                "confirmed_lg_id": "LG27",
            },
        )
        self.assertEqual(evidence_review.json()["evidence"]["evidence_status"], "strong_pattern_detected")

    def test_attempts_build_a_repeatable_evidence_pattern(self):
        student_id = f"EVID-{uuid.uuid4().hex[:8]}"
        payload = {
            "student_id": student_id,
            "student_name": "Test Student",
            "concept_id": "MATH-FRAC-ADD-DIFF-DENOM",
            "question_id": "Q-FRAC-01",
            "student_answer": "2/5",
            "selected_option": "B",
            "written_explanation": "I added 1+1 on top and 2+3 on the bottom.",
        }
        first = self.client.post("/api/evidence/attempt", json=payload).json()
        self.assertEqual(first["evidence"]["evidence_status"], "insufficient_evidence")
        second = self.client.post("/api/evidence/attempt", json=payload).json()
        self.assertEqual(second["evidence"]["evidence_status"], "strong_pattern_detected")
        self.assertEqual(second["evidence"]["supported_pattern"]["lg_id"], "LG27")

    def test_class_check_submission_replaces_student_previous_response(self):
        student_id = f"CLASS-{uuid.uuid4().hex[:8]}"
        check = self.client.post(
            "/class-checks",
            json={
                "title": f"Test check {student_id}",
                "class_level": "Class 7",
                "subject": "Mathematics",
                "chapter": "Fractions and Decimals",
                "concept_id": "MATH-FRAC-ADD-DIFF-DENOM",
                "question_id": "Q-FRAC-01",
            },
        ).json()["check"]
        url = f"/class-checks/{check['id']}/submit"
        common = {"student_id": student_id, "student_name": "Test Student"}
        invalid = self.client.post(
            url,
            json={**common, "student_answer": "2/5", "student_explanation": []},
        )
        self.assertEqual(invalid.status_code, 422)
        first = self.client.post(url, json={**common, "student_answer": "2/5"})
        self.assertEqual(first.status_code, 200)
        second = self.client.post(url, json={**common, "student_answer": "5/6"})
        self.assertEqual(second.status_code, 200)
        results = self.client.get(f"/class-checks/{check['id']}/results").json()["results"]
        self.assertEqual(results["total_submissions"], 1)
        saved = next(item for item in results["student_submissions"] if item["student_id"] == student_id)
        self.assertTrue(saved["is_understood"])

    def test_class_check_review_reteach_and_comparison(self):
        check = self.client.get("/class-checks/CHK-DEMO-01").json()["check"]
        self.assertNotIn("parent_check_id", check)
        roster = self.client.get("/class-checks/CHK-DEMO-01/roster").json()["roster"]
        self.assertTrue(next(student for student in roster if student["id"] == "STD-101")["has_submitted"])
        submissions = self.client.get("/class-checks/CHK-DEMO-01/results").json()["results"]["student_submissions"]
        unreviewed = next(item for item in submissions if item["id"] == "SUB-02")
        self.assertNotIn("teacher_reviewed", unreviewed)
        reviewed = self.client.post(
            "/class-checks/CHK-DEMO-01/review",
            json={"submission_id": "SUB-01", "teacher_note": "Reviewed."},
        )
        self.assertTrue(reviewed.json()["submission"]["teacher_reviewed"])
        self.assertEqual(check["question"]["id"], "Q-FRAC-01")
        reteach = self.client.post("/class-checks/CHK-DEMO-01/reteach-check").json()["reteach_check"]
        self.assertTrue(reteach["is_reteach"])
        comparison = self.client.get("/class-checks/CHK-DEMO-01/comparison").json()["comparison"]
        self.assertEqual(comparison["matched_students_count"], 4)

    def test_static_reports_taxonomy_and_curriculum(self):
        self.assertEqual(self.client.get("/model/metrics").status_code, 200)
        self.assertEqual(self.client.get("/data/quality-report").status_code, 200)
        self.assertEqual(self.client.get("/api/taxonomy/LG27").status_code, 200)
        self.assertEqual(self.client.get("/api/taxonomy/not-an-entry").status_code, 404)
        catalog = self.client.get("/api/curriculum/cbse10").json()
        self.assertEqual(catalog["total_concepts"], 19)
        self.assertEqual(
            self.client.get("/api/evidence/student/STD-103/concept/MATH-FRAC-ADD-DIFF-DENOM").status_code,
            200,
        )
        self.assertEqual(
            self.client.get("/api/evidence/concept/MATH-FRAC-ADD-DIFF-DENOM/class").status_code,
            200,
        )
        self.assertNotEqual(self.client.get("/%2e%2e/.env.example").status_code, 200)

    def test_database_state_survives_backend_restart(self):
        student_id = f"PERSIST-{uuid.uuid4().hex[:8]}"
        started = self.client.post("/diagnostics/start", json={"student_id": student_id}).json()
        session_id = started["session_id"]
        self.client.__exit__(None, None, None)
        self.client = None

        with TestClient(app) as restarted:
            progress = restarted.get(f"/students/{student_id}/progress").json()
        self.assertEqual(progress["recent_sessions"][0]["id"], session_id)

    def test_sql_scripts_handle_semicolons_in_literals_and_comments(self):
        with demo_connection() as conn:
            with conn.transaction():
                execute_script(
                    conn,
                    """
                    CREATE TEMP TABLE script_probe (value TEXT) ON COMMIT DROP;
                    INSERT INTO script_probe VALUES ('left;right');
                    -- This semicolon is part of a comment; it is not a statement boundary.
                    """,
                )
                self.assertEqual(
                    conn.execute("SELECT value FROM script_probe").fetchone()[0],
                    "left;right",
                )

    def test_migrations_and_demo_seeds_are_applied_once(self):
        initialize_database(app.state.pool)
        with demo_connection() as conn:
            migration_files = {
                row[0]
                for row in conn.execute(
                    "SELECT filename FROM schema_migrations"
                ).fetchall()
            }
            self.assertTrue(
                {
                    "001_initial.sql",
                    "002_normalize_core_entities.sql",
                    "004_tenant_security.sql",
                }.issubset(migration_files)
            )
            seed_files = {
                row[0]
                for row in conn.execute(
                    "SELECT filename FROM schema_seeds"
                ).fetchall()
            }
            self.assertTrue({"demo_sql_v1", "python_demo_evidence_v1"}.issubset(seed_files))
            seed_count = conn.execute(
                "SELECT COUNT(*) FROM student_attempts WHERE id LIKE 'DEMO-ATT-%'"
            ).fetchone()[0]
            self.assertEqual(seed_count, 7)

            calls = []
            seed_name = f"test_seed_{uuid.uuid4().hex}"
            run_seed_once(conn, seed_name, lambda _connection: calls.append("applied"))
            run_seed_once(conn, seed_name, lambda _connection: calls.append("applied"))
            self.assertEqual(calls, ["applied"])
            conn.execute("DELETE FROM schema_seeds WHERE filename = %s", (seed_name,))

        with TestClient(app):
            with demo_connection() as conn:
                seed_count = conn.execute(
                    "SELECT COUNT(*) FROM student_attempts WHERE id LIKE 'DEMO-ATT-%'"
                ).fetchone()[0]
                self.assertEqual(seed_count, 7)

    def test_relational_columns_and_constraints_are_active(self):
        with demo_connection() as conn:
            columns = {
                row[0]
                for row in conn.execute(
                    """
                    SELECT column_name
                    FROM information_schema.columns
                    WHERE table_schema = current_schema()
                      AND table_name = 'class_checks'
                      AND is_nullable = 'NO'
                    """
                ).fetchall()
            }
            self.assertTrue({"title", "concept_id", "class_level", "status"}.issubset(columns))
            demo_check = conn.execute(
                """
                SELECT title, concept_id, class_level
                FROM class_checks WHERE id = 'CHK-DEMO-01'
                """
            ).fetchone()
            self.assertEqual(demo_check[0], "Exit Ticket: Adding Unlike Fractions (1/2 + 1/3)")
            self.assertEqual(demo_check[1], "MATH-FRAC-ADD-DIFF-DENOM")
            self.assertEqual(demo_check[2], "Class 7")
            with self.assertRaises(ForeignKeyViolation):
                with conn.transaction():
                    conn.execute(
                        """
                        INSERT INTO class_submissions (
                            id, tenant_id, check_id, student_id, submitted_at, payload,
                            student_name, student_answer, student_explanation,
                            confidence, is_understood
                        )
                        VALUES (
                            'FK-TEST', 'demo', 'MISSING-CHECK', 'MISSING-STUDENT', NOW(),
                            '{}'::jsonb, 'Student', 'answer', '', 3, FALSE
                        )
                        """
                    )

if __name__ == "__main__":
    unittest.main()
