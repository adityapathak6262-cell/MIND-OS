import json
import os
import unittest
import uuid
from unittest.mock import patch

import psycopg
from fastapi.testclient import TestClient

from backend.main import app
from backend.security import load_settings

TEST_DATABASE_URL = os.getenv("MIND_OS_TEST_DATABASE_URL")


@unittest.skipUnless(TEST_DATABASE_URL, "Set MIND_OS_TEST_DATABASE_URL to an isolated PostgreSQL test database.")
class TestProductionSecurity(unittest.TestCase):
    def setUp(self):
        self.tenant_a = f"school-a-{uuid.uuid4().hex[:8]}"
        self.tenant_b = f"school-b-{uuid.uuid4().hex[:8]}"
        self.keys = {
            "teacher_a": "teacher-school-a-key-012345678901234567890",
            "teacher_b": "teacher-school-b-key-012345678901234567890",
            "student_a": "student-school-a-key-012345678901234567890",
            "student_b": "student-school-a-second-key-012345345678901",
            "admin_a": "admin-school-a-key-012345678901234567890",
        }
        definitions = [
            ("teacher_a", "teacher", self.tenant_a, None),
            ("teacher_b", "teacher", self.tenant_b, None),
            ("student_a", "student", self.tenant_a, "student-a"),
            ("student_b", "student", self.tenant_a, "student-b"),
            ("admin_a", "admin", self.tenant_a, None),
        ]
        self.api_keys = [
            {
                "name": name,
                "key": self.keys[name],
                "role": role,
                "tenant_id": tenant,
                **({"student_id": student} if student else {}),
            }
            for name, role, tenant, student in definitions
        ]
        self.environment = patch.dict(
            os.environ,
            {
                "APP_MODE": "production",
                "API_KEYS_JSON": json.dumps(self.api_keys),
                "CORS_ORIGINS": "https://skill.example",
                "MAX_REQUEST_BYTES": "32768",
                "RATE_LIMIT_PER_MINUTE": "120",
                "DATABASE_URL": TEST_DATABASE_URL,
            },
        )
        self.environment.start()
        self.client = TestClient(app)
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.environment.stop()

    def headers(self, identity: str):
        return {"X-API-Key": self.keys[identity]}

    def test_duplicate_api_keys_are_rejected(self):
        duplicate_keys = [
            dict(self.api_keys[0]),
            {**self.api_keys[1], "key": self.api_keys[0]["key"]},
        ]
        with patch.dict(
            os.environ,
            {
                "APP_MODE": "production",
                "API_KEYS_JSON": json.dumps(duplicate_keys),
                "CORS_ORIGINS": "https://skill.example",
            },
        ):
            with self.assertRaisesRegex(RuntimeError, "Each API key must be unique"):
                load_settings()

    def test_authentication_roles_and_student_ownership(self):
        self.assertEqual(self.client.get("/auth/me").status_code, 401)
        student = self.client.get("/auth/me", headers=self.headers("student_a"))
        self.assertEqual(student.status_code, 200)
        self.assertEqual(student.json()["tenant_id"], self.tenant_a)
        self.assertEqual(student.json()["role"], "student")
        self.assertEqual(self.client.get("/class-checks", headers=self.headers("student_a")).status_code, 403)
        self.assertEqual(
            self.client.get("/students/student-b/progress", headers=self.headers("student_a")).status_code,
            403,
        )

        started = self.client.post(
            "/diagnostics/start",
            headers=self.headers("student_a"),
            json={"student_id": "student-b", "question_id": "Q-FRAC-01"},
        )
        self.assertEqual(started.status_code, 200)
        self.assertEqual(started.json()["student_id"], "student-a")
        with psycopg.connect(TEST_DATABASE_URL) as conn:
            with conn.transaction():
                conn.execute(
                    "SELECT set_config('app.tenant_id', %s, TRUE)",
                    (self.tenant_a,),
                )
                self.assertGreater(
                    conn.execute(
                        """
                        SELECT COUNT(*) FROM audit_events
                        WHERE actor = 'student_a'
                          AND action = 'POST'
                          AND resource = '/diagnostics/start'
                        """
                    ).fetchone()[0],
                    0,
                )
        session_id = started.json()["session_id"]
        self.assertEqual(
            self.client.post(
                f"/diagnostics/{session_id}/answer",
                headers=self.headers("student_b"),
                json={"student_answer": "2/5"},
            ).status_code,
            403,
        )

    def test_rls_isolates_tenants_and_scopes_composite_ids(self):
        check_id = f"CHK-{uuid.uuid4().hex}"
        created = self.client.post(
            "/class-checks",
            headers=self.headers("teacher_a"),
            json={
                "title": "Tenant isolation test",
                "class_level": "Class 7",
                "subject": "Mathematics",
                "chapter": "Fractions",
                "concept_id": "MATH-FRAC-ADD-DIFF-DENOM",
                "question_id": "Q-FRAC-01",
            },
        )
        self.assertEqual(created.status_code, 200)
        check_id = created.json()["check"]["id"]
        self.assertEqual(
            self.client.get(f"/class-checks/{check_id}", headers=self.headers("teacher_b")).status_code,
            404,
        )
        self.assertEqual(
            self.client.get("/teacher/analytics", headers=self.headers("student_a")).status_code,
            403,
        )

        with psycopg.connect(TEST_DATABASE_URL) as conn:
            with conn.transaction():
                conn.execute(
                    "SELECT set_config('app.tenant_id', %s, TRUE)",
                    (self.tenant_b,),
                )
                self.assertEqual(
                    conn.execute(
                        "SELECT COUNT(*) FROM class_checks WHERE id = %s", (check_id,)
                    ).fetchone()[0],
                    0,
                )

    def test_export_and_delete_are_tenant_and_student_scoped(self):
        student_id = f"privacy-{uuid.uuid4().hex[:8]}"
        started = self.client.post(
            "/diagnostics/start",
            headers=self.headers("teacher_a"),
            json={"student_id": student_id, "question_id": "Q-FRAC-01"},
        )
        self.assertEqual(started.status_code, 200)
        export = self.client.get(
            f"/api/privacy/student/{student_id}/export",
            headers=self.headers("teacher_a"),
        )
        self.assertEqual(export.status_code, 200)
        self.assertEqual(export.json()["diagnostic_sessions"][0]["id"], started.json()["session_id"])
        self.assertEqual(
            self.client.get(
                f"/api/privacy/student/{student_id}/export",
                headers=self.headers("teacher_b"),
            ).json()["diagnostic_sessions"],
            [],
        )
        deleted = self.client.delete(
            f"/api/privacy/student/{student_id}",
            headers=self.headers("teacher_a"),
        )
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(
            self.client.get(
                f"/api/privacy/student/{student_id}/export",
                headers=self.headers("teacher_a"),
            ).json()["diagnostic_sessions"],
            [],
        )

    def test_production_has_no_demo_seed_or_reset(self):
        self.assertEqual(
            self.client.get("/class-checks", headers=self.headers("admin_a")).json()["checks"],
            [],
        )
        self.assertEqual(
            self.client.post(
                "/api/evidence/reset-demo", headers=self.headers("admin_a")
            ).status_code,
            403,
        )

    def test_rate_limit_body_limit_and_cors_preflight(self):
        self.environment.stop()
        self.environment = patch.dict(
            os.environ,
            {
                "APP_MODE": "production",
                "API_KEYS_JSON": json.dumps(self.api_keys),
                "CORS_ORIGINS": "https://skill.example",
                "MAX_REQUEST_BYTES": "1024",
                "RATE_LIMIT_PER_MINUTE": "2",
                "DATABASE_URL": TEST_DATABASE_URL,
            },
        )
        self.environment.start()
        self.client.__exit__(None, None, None)
        self.client = TestClient(app)
        self.client.__enter__()

        preflight = self.client.options(
            "/diagnostics/start",
            headers={
                "Origin": "https://skill.example",
                "Access-Control-Request-Method": "POST",
            },
        )
        self.assertEqual(preflight.status_code, 204)
        self.assertEqual(preflight.headers["access-control-allow-origin"], "https://skill.example")
        large = self.client.post(
            "/diagnostics/start",
            headers=self.headers("student_a"),
            content=b'{"x":"' + b"a" * 1500 + b'"}',
        )
        self.assertEqual(large.status_code, 413)

        responses = [
            self.client.get("/curriculum/classes"),
            self.client.get("/curriculum/classes"),
            self.client.get("/curriculum/classes"),
        ]
        self.assertEqual([response.status_code for response in responses], [200, 200, 429])
        self.assertEqual(responses[-1].headers["retry-after"], "60")
        self.assertEqual(responses[0].headers["x-content-type-options"], "nosniff")
        self.assertEqual(responses[0].headers["cache-control"], "no-store")
        self.assertIn(
            "https://fonts.googleapis.com",
            responses[0].headers["content-security-policy"],
        )


if __name__ == "__main__":
    unittest.main()
