import json
import random
import time
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import Body, Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from psycopg import Connection
from psycopg.types.json import Jsonb

from backend.db import ROOT, create_pool, get_connection, initialize_database, run_seed_once
from backend.engines import (
    ACADEMIC_YEAR,
    CATEGORIES,
    COGNIVAULT_TAXONOMY,
    CONCEPT_GRAPH,
    DIAGNOSTIC_QUESTIONS,
    PRIMARY_CATEGORIES,
    evaluate_student_evidence,
    execute_diagnosis,
    intervention_for,
    iso_now,
    question_by_id,
    public_question,
    record_student_attempt,
    record_teacher_review,
    seed_demo_evidence,
    update_belief,
)

DEMO_ROSTER = [
    {"id": "STD-101", "name": "Aarav Sharma"},
    {"id": "STD-102", "name": "Diya Patel"},
    {"id": "STD-103", "name": "Rohan Gupta"},
    {"id": "STD-104", "name": "Priya Patel"},
    {"id": "STD-105", "name": "Ananya Singh"},
    {"id": "STD-106", "name": "Kabir Verma"},
    {"id": "STD-107", "name": "Meera Nair"},
    {"id": "STD-108", "name": "Vihaan Joshi"},
]


def _iso_db(value: datetime) -> str:
    return value.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _get_session(conn: Connection, session_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT payload, student_id, student_name, question_id, concept_id, created_at
        FROM diagnostic_sessions WHERE id = %s
        """,
        (session_id,),
    ).fetchone()
    if not row:
        return None
    session = dict(row[0])
    session.update(
        student_id=row[1],
        student_name=row[2],
        question_id=row[3],
        concept_id=row[4],
        started_at=_iso_db(row[5]),
    )
    return session


def _save_session(conn: Connection, session: dict[str, Any]) -> None:
    conn.execute(
        """
        INSERT INTO diagnostic_sessions (
            id, student_id, student_name, question_id, concept_id, payload, created_at
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (id) DO UPDATE SET
            student_id = EXCLUDED.student_id,
            student_name = EXCLUDED.student_name,
            question_id = EXCLUDED.question_id,
            concept_id = EXCLUDED.concept_id,
            payload = EXCLUDED.payload
        """,
        (
            session["id"],
            session["student_id"],
            session["student_name"],
            session["question_id"],
            session["concept_id"],
            Jsonb(session),
            session["started_at"],
        ),
    )


def _get_profile(conn: Connection, student_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT payload, name, class_level, target_subject, completed_sessions
        FROM student_profiles WHERE student_id = %s
        """,
        (student_id,),
    ).fetchone()
    if not row:
        return None
    profile = dict(row[0])
    profile.update(
        name=row[1],
        class_level=row[2],
        target_subject=row[3],
        completed_sessions=row[4],
    )
    return profile


def _save_profile(conn: Connection, student_id: str, profile: dict[str, Any]) -> None:
    conn.execute(
        """
        INSERT INTO student_profiles (
            student_id, name, class_level, target_subject, completed_sessions, payload
        )
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (student_id) DO UPDATE SET
            name = EXCLUDED.name,
            class_level = EXCLUDED.class_level,
            target_subject = EXCLUDED.target_subject,
            completed_sessions = EXCLUDED.completed_sessions,
            payload = EXCLUDED.payload
        """,
        (
            student_id,
            profile.get("name", "Student"),
            profile.get("class_level", "Class 7"),
            profile.get("target_subject", "Mathematics"),
            profile.get("completed_sessions", 0),
            Jsonb(profile),
        ),
    )


def _class_row(conn: Connection, check_id: str):
    return conn.execute(
        """
        SELECT id, parent_check_id, question_id, is_reteach, created_at, payload,
               code, title, class_level, subject, chapter, concept_id, status
        FROM class_checks WHERE id = %s
        """,
        (check_id,),
    ).fetchone()


def _check_data(row) -> dict[str, Any]:
    check = dict(row[5])
    check.update(
        id=row[0],
        question_id=row[2],
        is_reteach=row[3],
        code=row[6],
        title=row[7],
        class_level=row[8],
        subject=row[9],
        chapter=row[10],
        concept_id=row[11],
        status=row[12],
    )
    check["created_at"] = _iso_db(row[4])
    if row[1]:
        check["parent_check_id"] = row[1]
    else:
        check.pop("parent_check_id", None)
    return check


def _submissions(conn: Connection, check_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT payload, submitted_at, student_id, student_name, student_answer,
               student_explanation, confidence, is_understood, teacher_reviewed, teacher_note
        FROM class_submissions
        WHERE check_id = %s ORDER BY submitted_at, id
        """,
        (check_id,),
    ).fetchall()
    result = []
    for (
        payload,
        submitted_at,
        student_id,
        student_name,
        student_answer,
        student_explanation,
        confidence,
        is_understood,
        teacher_reviewed,
        teacher_note,
    ) in rows:
        submission = dict(payload)
        submission.update(
            student_id=student_id,
            student_name=student_name,
            student_answer=student_answer,
            student_explanation=student_explanation,
            confidence=float(confidence),
            is_understood=is_understood,
            submitted_at=_iso_db(submitted_at),
        )
        if teacher_reviewed or "teacher_reviewed" in submission:
            submission["teacher_reviewed"] = teacher_reviewed
        if teacher_note is not None or "teacher_note" in submission:
            submission["teacher_note"] = teacher_note
        result.append(submission)
    return result


def _check_response(conn: Connection, row) -> dict[str, Any]:
    check = _check_data(row)
    submissions = _submissions(conn, check["id"])
    return {
        **check,
        "question": question_by_id(row[2]),
        "submissions_count": len(submissions),
        "total_roster_count": len(DEMO_ROSTER),
    }


def _topic_metadata(concept_id: str) -> dict[str, Any]:
    concept = next((item for item in CONCEPT_GRAPH if item["id"] == concept_id), None)
    return {
        "concept_name": concept.get("name", "Topic Concept") if concept else "Topic Concept",
        "subject": concept.get("subject", "Mathematics") if concept else "Mathematics",
        "chapter": concept.get("chapter", "General") if concept else "General",
        "learning_outcome": concept.get("learning_outcome", "Apply topic principles") if concept else "Apply topic principles",
    }


def _student_name(student_id: str) -> str:
    student = next((entry for entry in DEMO_ROSTER if entry["id"] == student_id), None)
    return student["name"] if student else f"Student {student_id}"


def _seed_initial_session(conn: Connection) -> None:
    session_id = "SES-DEMO-AMBIGUOUS"
    if _get_session(conn, session_id):
        return
    question = DIAGNOSTIC_QUESTIONS[0]
    session = {
        "id": session_id,
        "student_id": "STD-104",
        "student_name": "Priya Patel",
        "question_id": question["id"],
        "concept_id": question["concept_id"],
        "started_at": iso_now(),
        "question": question,
        "student_answer": "2/5",
        "student_explanation": "I think it equals 2/5 but I am not certain if 6 should be the base.",
        "reported_confidence": 2,
        "initial_diagnosis": {
            "primary_gap": "C4",
            "candidate_gap": "C4",
            "secondary_gaps": [],
            "probabilities": {category: 0.2 for category in CATEGORIES},
            "verification_status": "UNVERIFIED",
            "evidence_for": [
                "The answer 2/5 matches the add-across distractor. This is a candidate signal pending follow-up."
            ],
            "evidence_against": ["One response cannot establish a persistent learning pattern."],
            "is_ambiguous": True,
            "entropy": 2.32,
        },
    }
    _save_session(conn, session)


def _seed_python_demo_data(conn: Connection) -> None:
    seed_demo_evidence(conn)
    _seed_initial_session(conn)


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool = create_pool()
    try:
        pool.wait(timeout=10)
        initialize_database(pool)
        app.state.pool = pool
        with pool.connection() as conn:
            run_seed_once(conn, "python_demo_evidence_v1", _seed_python_demo_data)
        yield
    finally:
        pool.close()


app = FastAPI(title="MIND-OS API", version="1.2.0", lifespan=lifespan)


@app.exception_handler(HTTPException)
async def http_error_handler(_request: Request, error: HTTPException):
    return JSONResponse(status_code=error.status_code, content={"error": error.detail})


@app.get("/health")
def health(conn: Connection = Depends(get_connection)):
    return {
        "status": "healthy",
        "product": "MIND-OS",
        "version": "1.2.0",
        "curriculum_concepts_count": len(CONCEPT_GRAPH),
        "diagnostic_questions_count": len(DIAGNOSTIC_QUESTIONS),
        "timestamp": iso_now(),
    }


@app.get("/curriculum/classes")
def get_classes():
    return {
        "classes": [
            {"id": "Class 6", "label": "CBSE Class 6 (Middle School Foundation)"},
            {"id": "Class 7", "label": "CBSE Class 7 (Intermediate Rational Operations)"},
            {"id": "Class 8", "label": "CBSE Class 8 (Pre-Algebra & Exponents)"},
            {"id": "Class 9", "label": "CBSE Class 9 (Deductive Geometry & Polynomials)"},
            {"id": "Class 10", "label": "CBSE Class 10 (Secondary Physics & Real Numbers)"},
        ]
    }


@app.get("/curriculum/subjects")
def get_subjects():
    return {
        "subjects": [
            {
                "id": "Mathematics",
                "name": "Mathematics",
                "chapters": [
                    "Fractions and Decimals",
                    "Linear Equations in One Variable",
                    "Playing with Numbers",
                    "Rational Numbers",
                ],
                "concept_count": 6,
            },
            {
                "id": "Science",
                "name": "Science (Physics Focus)",
                "chapters": ["Electricity", "Light - Reflection and Refraction"],
                "concept_count": 3,
            },
        ]
    }


@app.get("/curriculum/concept-graph")
def get_concept_graph():
    edges = [
        {"source": prereq, "target": node["id"], "relationship": "prerequisite_of"}
        for node in CONCEPT_GRAPH
        for prereq in node.get("prerequisites", [])
    ]
    return {"nodes": CONCEPT_GRAPH, "edges": edges}


@app.get("/questions")
def get_questions(concept_id: str | None = None, class_level: str | None = None, subject: str | None = None):
    questions = [
        question
        for question in DIAGNOSTIC_QUESTIONS
        if (not concept_id or question["concept_id"] == concept_id)
        and (not class_level or question["class_level"] == class_level)
        and (not subject or question["subject"] == subject)
    ]
    fields = ("id", "concept_id", "class_level", "subject", "chapter", "title", "prompt", "math_expression", "options")
    return {
        "total": len(questions),
        "questions": [{key: question[key] for key in fields if key in question} for question in questions],
    }


@app.post("/diagnostics/start")
def start_diagnostic(body: dict[str, Any] = Body(...), conn: Connection = Depends(get_connection)):
    student_id = body.get("student_id", "STD-101")
    student_name = body.get("student_name", "Aarav Sharma")
    question = next(
        (item for item in DIAGNOSTIC_QUESTIONS if item["id"] == body.get("question_id")),
        DIAGNOSTIC_QUESTIONS[0],
    )
    session_id = f"SES-{int(time.time() * 1000)}-{random.randrange(1000)}"
    session = {
        "id": session_id,
        "student_id": student_id,
        "student_name": student_name,
        "question_id": question["id"],
        "concept_id": question["concept_id"],
        "started_at": iso_now(),
        "question": question,
    }
    _save_session(conn, session)
    return {
        "session_id": session_id,
        "student_id": student_id,
        "question": public_question(question),
    }


@app.post("/diagnostics/{session_id}/answer")
def submit_answer(session_id: str, body: dict[str, Any] = Body(...), conn: Connection = Depends(get_connection)):
    session = _get_session(conn, session_id)
    if not session:
        raise HTTPException(404, "Session not found")
    answer = body.get("student_answer")
    explanation = body.get("student_explanation", "")
    steps = body.get("student_steps", [])
    result = execute_diagnosis(session["question"], answer, explanation, steps)
    session.update(
        student_answer=answer,
        student_explanation=explanation,
        student_steps=steps,
        reported_confidence=body.get("confidence", 3),
        initial_diagnosis={
            "primary_gap": result["primary_gap"],
            "candidate_gap": result["candidate_gap"],
            "secondary_gaps": result["secondary_gaps"],
            "probabilities": result["probabilities"],
            "verification_status": result["verification_status"],
            "evidence_for": result["evidence_for"],
            "evidence_against": result["evidence_against"],
            "is_ambiguous": result["is_ambiguous"],
            "entropy": result["entropy"],
            "is_correct": result["is_correct"],
            "concept_id": session["concept_id"],
        },
    )
    _save_session(conn, session)
    response = {
        "session_id": session_id,
        "diagnosis": session["initial_diagnosis"],
        "requires_targeted_verification": not result["is_correct"],
    }
    if not result["is_correct"] and session["question"].get("targeted_followup"):
        response["targeted_followup"] = session["question"]["targeted_followup"]
    return response


@app.post("/diagnostics/{session_id}/verify")
def submit_verification(session_id: str, body: dict[str, Any] = Body(...), conn: Connection = Depends(get_connection)):
    session = _get_session(conn, session_id)
    if not session or not session.get("initial_diagnosis"):
        raise HTTPException(404, "Session or initial diagnosis not found")
    option = next(
        (
            item
            for item in session["question"]["targeted_followup"]["options"]
            if item["key"] == body.get("option_key")
        ),
        None,
    )
    if not option:
        raise HTTPException(400, "Invalid follow-up option selected")
    session["followup_evidence"] = {
        "option_key": option["key"],
        "option_text": option["text"],
        "favors_gap": option["favors_gap"],
        "likelihood_ratio": option["likelihood_ratio"],
        "submitted_at": iso_now(),
    }
    update = update_belief(
        session["initial_diagnosis"]["probabilities"],
        option["favors_gap"],
        option["likelihood_ratio"],
    )
    verified = {
        "primary_gap": update["primary_gap"],
        "candidate_gap": update["primary_gap"],
        "secondary_gaps": update["secondary_gaps"],
        "probabilities": update["updated_probabilities"],
        "verification_status": update["verification_status"],
        "evidence_for": session["initial_diagnosis"].get("evidence_for", [])
        + [f'The selected follow-up response favors candidate {update["primary_gap"]} (configured likelihood ratio: {option["likelihood_ratio"]}x).'],
        "evidence_against": session["initial_diagnosis"].get("evidence_against", [])
        + ["Other explanations may still be possible; teacher review remains available."],
        "is_ambiguous": False,
        "entropy": update["entropy"],
        "explanation": update["explanation"],
        "bayesian_steps": update["bayesian_steps"],
        "concept_id": session["concept_id"],
    }
    session["verified_diagnosis"] = verified
    _save_session(conn, session)
    return {
        "session_id": session_id,
        "verified_diagnosis": verified,
        "bayesian_update": update,
    }


@app.post("/interventions/recommend")
def recommend_intervention(body: dict[str, Any] = Body(...), conn: Connection = Depends(get_connection)):
    session_id = body.get("session_id")
    gap = body.get("gap_type")
    concept_id = body.get("concept_id")
    if session_id:
        session = _get_session(conn, session_id)
        if session:
            diagnosis = session.get("verified_diagnosis") or session.get("initial_diagnosis") or {}
            gap = diagnosis.get("primary_gap", "C4")
            concept_id = session["concept_id"]
    return {
        "session_id": session_id,
        "intervention": intervention_for(gap or "C4", concept_id or "MATH-FRAC-ADD-DIFF-DENOM"),
    }


@app.post("/reassessments/start")
def start_reassessment(body: dict[str, Any] = Body(...), conn: Connection = Depends(get_connection)):
    session_id = body.get("session_id")
    session = _get_session(conn, session_id)
    if not session:
        raise HTTPException(404, "Session not found")
    return {
        "session_id": session_id,
        "concept_id": session["concept_id"],
        "reassessment_question": session["question"]["reassessment_question"],
    }


@app.post("/reassessments/{session_id}/submit")
def submit_reassessment(session_id: str, body: dict[str, Any] = Body(...), conn: Connection = Depends(get_connection)):
    session = _get_session(conn, session_id)
    if not session:
        raise HTTPException(404, "Session not found")
    reassessment = session["question"]["reassessment_question"]
    student_answer = body.get("student_answer", "")
    expected = reassessment["expected_answer"].lower().strip()
    actual = student_answer.lower().strip()
    correct = expected in actual
    pre_correct = session.get("student_answer", "").lower().strip() == session["question"]["expected_answer"].lower().strip()
    session["reassessment"] = {
        "question_id": reassessment["id"],
        "student_answer": student_answer,
        "is_correct": correct,
        "pre_score_correct": pre_correct,
        "improved": correct and not pre_correct,
        "completed_at": iso_now(),
    }
    profile = _get_profile(conn, session["student_id"])
    if profile:
        mastery = profile.get("concept_mastery", {})
        current = mastery.get(session["concept_id"], 0.4)
        mastery[session["concept_id"]] = min(0.95, current + 0.35) if correct else max(0.15, current - 0.1)
        profile["concept_mastery"] = mastery
        profile["completed_sessions"] = profile.get("completed_sessions", 0) + 1
        _save_profile(conn, session["student_id"], profile)
    _save_session(conn, session)
    return {
        "session_id": session_id,
        "reassessment_result": session["reassessment"],
        "feedback": (
            "Congratulations! You successfully transferred the concept to a new problem."
            if correct
            else "The error pattern persisted. We recommend reviewing the prerequisite concepts."
        ),
    }


@app.get("/students/{student_id}/progress")
def get_student_progress(student_id: str, conn: Connection = Depends(get_connection)):
    profile = _get_profile(conn, student_id) or {
        "id": student_id,
        "name": "Student",
        "class_level": "Class 7",
        "concept_mastery": {
            "MATH-FRAC-PARTS": 0.7,
            "MATH-FRAC-EQUIV": 0.6,
            "MATH-FRAC-ADD-DIFF-DENOM": 0.4,
        },
        "completed_sessions": 0,
        "flagged_gaps": ["C4"],
    }
    rows = conn.execute(
        """
        SELECT payload FROM diagnostic_sessions WHERE student_id = %s
        ORDER BY created_at
        """,
        (student_id,),
    ).fetchall()
    recent = []
    for (session,) in rows:
        recent.append(
            {
                "id": session["id"],
                "question_title": session["question"]["title"],
                "concept_id": session["concept_id"],
                "started_at": session["started_at"],
                "primary_gap": (
                    session.get("verified_diagnosis", {}).get("primary_gap")
                    or session.get("initial_diagnosis", {}).get("primary_gap")
                ),
                "reassessment_improved": session.get("reassessment", {}).get("improved"),
            }
        )
    return {"profile": profile, "recent_sessions": recent}


def _read_report(filename: str, error: str):
    path = ROOT / filename
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise HTTPException(503, error)


@app.get("/model/metrics")
def get_model_metrics():
    return _read_report("ml/artefacts/evaluation_metrics.json", "Evaluation artifact is unavailable.")


@app.get("/data/quality-report")
def get_data_quality_report():
    return _read_report("data/processed/data_quality_report.json", "Data quality report is unavailable.")


@app.get("/teacher/analytics")
def get_teacher_analytics(conn: Connection = Depends(get_connection)):
    rows = conn.execute("SELECT payload FROM diagnostic_sessions ORDER BY created_at").fetchall()
    sessions = [row[0] for row in rows]
    gap_counts = {category: 0 for category in CATEGORIES}
    for session in sessions:
        primary = session.get("verified_diagnosis", {}).get("primary_gap")
        if primary in gap_counts:
            gap_counts[primary] += 1
    review_queue = [
        {
            "session_id": session["id"],
            "student_id": session["student_id"],
            "student_name": session["student_name"],
            "question_title": session["question"]["title"],
            "student_answer": session.get("student_answer"),
            "student_explanation": session.get("student_explanation"),
            "probabilities": session.get("initial_diagnosis", {}).get("probabilities"),
            "entropy": session.get("initial_diagnosis", {}).get("entropy"),
        }
        for session in sessions
        if session.get("initial_diagnosis", {}).get("is_ambiguous")
        and not session.get("initial_diagnosis", {}).get("is_correct")
        and not session.get("teacher_reviewed")
    ]
    names = {
        "C1": "Underlying concept model",
        "C2": "Logical deduction",
        "C3": "Procedural accuracy",
        "C4": "Systematic misconception",
        "C5": "Formula and recall",
    }
    top = max(gap_counts, key=gap_counts.get)
    return {
        "total_diagnostics_run": len(sessions),
        "active_class": "Class 7 - Mathematics",
        "learning_gap_distribution": gap_counts,
        "most_prevalent_misconception": names[top] if gap_counts[top] else "No verified pattern yet",
        "review_queue": review_queue,
    }


@app.post("/teacher/review")
def submit_teacher_review(body: dict[str, Any] = Body(...), conn: Connection = Depends(get_connection)):
    session_id = body.get("session_id")
    session = _get_session(conn, session_id)
    if not session:
        raise HTTPException(404, "Session not found")
    session["teacher_reviewed"] = True
    session["teacher_note"] = body.get("teacher_notes")
    gap = body.get("teacher_confirmed_gap")
    if gap and session.get("verified_diagnosis"):
        session["verified_diagnosis"]["primary_gap"] = gap
        session["verified_diagnosis"]["verification_status"] = "SUFFICIENTLY_SUPPORTED"
    _save_session(conn, session)
    return {"success": True, "session_id": session_id, "reviewed_at": iso_now()}


@app.get("/class-checks")
def get_class_checks(conn: Connection = Depends(get_connection)):
    rows = conn.execute(
        """
        SELECT id, parent_check_id, question_id, is_reteach, created_at, payload,
               code, title, class_level, subject, chapter, concept_id, status
        FROM class_checks ORDER BY created_at
        """
    ).fetchall()
    return {"checks": [_check_response(conn, row) for row in rows]}


@app.post("/class-checks")
def create_class_check(body: dict[str, Any] = Body(...), conn: Connection = Depends(get_connection)):
    title = body.get("title")
    concept_id = body.get("concept_id")
    question_id = body.get("question_id")
    if not title or not concept_id or not question_id:
        raise HTTPException(400, "title, concept_id, and question_id are required")
    created = iso_now()
    check_id = f"CHK-{int(time.time() * 1000)}"
    check = {
        "id": check_id,
        "code": f"CHK-{random.randrange(100, 1000)}",
        "title": title.strip(),
        "class_level": body.get("class_level") or "Class 7",
        "subject": body.get("subject") or "Mathematics",
        "chapter": body.get("chapter") or "General",
        "concept_id": concept_id,
        "question_id": question_id,
        "created_at": created,
        "status": "active",
        "is_reteach": False,
    }
    conn.execute(
        """
        INSERT INTO class_checks (
            id, question_id, is_reteach, created_at, payload,
            code, title, class_level, subject, chapter, concept_id, status
        )
        VALUES (%s, %s, FALSE, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            check_id,
            question_id,
            created,
            Jsonb(check),
            check["code"],
            check["title"],
            check["class_level"],
            check["subject"],
            check["chapter"],
            check["concept_id"],
            check["status"],
        ),
    )
    return {"check": {**check, "question": question_by_id(question_id), "submissions_count": 0, "total_roster_count": len(DEMO_ROSTER)}}


@app.get("/class-checks/{check_id}")
def get_class_check(check_id: str, conn: Connection = Depends(get_connection)):
    row = _class_row(conn, check_id)
    if not row:
        raise HTTPException(404, "Class check not found")
    return {"check": _check_response(conn, row)}


@app.get("/class-checks/{check_id}/roster")
def get_class_check_roster(check_id: str, conn: Connection = Depends(get_connection)):
    if not _class_row(conn, check_id):
        raise HTTPException(404, "Class check not found")
    submitted = {item["student_id"] for item in _submissions(conn, check_id)}
    return {
        "roster": [
            {"id": student["id"], "name": student["name"], "has_submitted": student["id"] in submitted}
            for student in DEMO_ROSTER
        ]
    }


def analyze_quiz_response(question: dict[str, Any], answer: str, explanation: str = "") -> dict[str, Any]:
    result = execute_diagnosis(question, answer, explanation)
    if result["is_correct"]:
        return {
            "is_understood": True,
            "category": "UNDERSTOOD",
            "label": "Answer matches the key",
            "description": "The final answer matches the expected answer. Review the written reasoning separately when it is available.",
            "evidence": " ".join(result["evidence_for"]),
            "status": "likely_understood",
        }
    candidate = result["candidate_gap"]
    return {
        "is_understood": False,
        "category": candidate or "UNRESOLVED",
        "label": "Candidate pattern · follow-up needed" if candidate else "Unresolved · needs teacher review",
        "description": result["evidence_for"][0] if result["evidence_for"] else "This response does not match a supported pattern for this question.",
        "evidence": " ".join(result["evidence_for"]),
        "status": "needs_followup",
    }


@app.post("/class-checks/{check_id}/submit")
def submit_class_check(check_id: str, body: dict[str, Any] = Body(...), conn: Connection = Depends(get_connection)):
    row = _class_row(conn, check_id)
    if not row:
        raise HTTPException(404, "Class check not found")
    answer = body.get("student_answer")
    if not isinstance(answer, str) or not answer.strip():
        raise HTTPException(400, "Answer is required")
    check = _check_data(row)
    question = question_by_id(check["question_id"])
    signal = analyze_quiz_response(question, answer, body.get("student_explanation", ""))
    submitted_at = iso_now()
    submission_id = f"SUB-{int(time.time() * 1000)}-{random.randrange(100)}"
    student_id = body.get("student_id") or f"STD-{int(time.time() * 1000)}"
    submission = {
        "id": submission_id,
        "check_id": check_id,
        "student_id": student_id,
        "student_name": body.get("student_name") or "Student",
        "student_answer": answer.strip(),
        "student_explanation": (body.get("student_explanation") or "").strip(),
        "confidence": float(body.get("confidence") or 3),
        "submitted_at": submitted_at,
        "is_understood": signal["is_understood"],
        "detected_signal": signal,
    }
    conn.execute(
        """
        INSERT INTO class_submissions (
            id, check_id, student_id, submitted_at, payload, student_name,
            student_answer, student_explanation, confidence, is_understood,
            teacher_reviewed, teacher_note
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (check_id, student_id) DO UPDATE
        SET id = EXCLUDED.id,
            submitted_at = EXCLUDED.submitted_at,
            payload = EXCLUDED.payload,
            student_name = EXCLUDED.student_name,
            student_answer = EXCLUDED.student_answer,
            student_explanation = EXCLUDED.student_explanation,
            confidence = EXCLUDED.confidence,
            is_understood = EXCLUDED.is_understood,
            teacher_reviewed = EXCLUDED.teacher_reviewed,
            teacher_note = EXCLUDED.teacher_note
        """,
        (
            submission_id,
            check_id,
            student_id,
            submitted_at,
            Jsonb(submission),
            submission["student_name"],
            submission["student_answer"],
            submission["student_explanation"],
            submission["confidence"],
            submission["is_understood"],
            submission.get("teacher_reviewed", False),
            submission.get("teacher_note"),
        ),
    )
    concept = next((item for item in CONCEPT_GRAPH if item["id"] == check["concept_id"]), {})
    record_student_attempt(
        conn,
        {
            "student_id": student_id,
            "student_name": submission["student_name"],
            "check_id": check_id,
            "academic_year": ACADEMIC_YEAR,
            "subject": check["subject"],
            "chapter": check["chapter"],
            "concept_id": check["concept_id"],
            "learning_outcome": concept.get("learning_outcome", "Solve assigned topic diagnostic problem"),
            "question_id": check["question_id"],
            "question_type": "transfer_check" if check["is_reteach"] else "diagnostic_initial",
            "question_version": "v1.0",
            "student_answer": submission["student_answer"],
            "written_explanation": submission["student_explanation"],
            "confidence": submission["confidence"],
            "attempt_timestamp": submitted_at,
            "attempt_type": "transfer_check" if check["is_reteach"] else "first_attempt",
        },
        question["expected_answer"],
    )
    return {
        "success": True,
        "submission_id": submission_id,
        "message": "Response recorded successfully! Your teacher will review class patterns to plan the next lesson.",
    }


@app.get("/class-checks/{check_id}/results")
def get_class_check_results(check_id: str, conn: Connection = Depends(get_connection)):
    row = _class_row(conn, check_id)
    if not row:
        raise HTTPException(404, "Class check not found")
    check = _check_data(row)
    submissions = _submissions(conn, check_id)
    total = len(submissions)
    understood = sum(1 for item in submissions if item["is_understood"])
    grouped = {}
    for submission in submissions:
        if submission["is_understood"]:
            continue
        signal = submission["detected_signal"]
        group = grouped.setdefault(
            signal["label"],
            {
                "name": signal["label"],
                "category": signal["category"],
                "evidence": signal["evidence"],
                "status_label": "Possible pattern" if signal["status"] == "possible_pattern" else "Needs follow-up",
                "students": [],
            },
        )
        group["students"].append(submission["student_name"])
    patterns = [
        {
            "id": f"PAT-{idx}",
            "name": item["name"],
            "frequency": len(item["students"]),
            "percentage": round(len(item["students"]) * 100 / total) if total else 0,
            "evidence_description": item["evidence"],
            "category": item["category"],
            "status_label": item["status_label"],
            "affected_students": item["students"],
        }
        for idx, item in enumerate(grouped.values(), start=1)
    ]
    reteach = {
        "title": "5-Minute Visual Counterexample Mini-Lesson",
        "description": "Notice that multiple students added tops and bottoms directly. Open the interactive fraction bar sandbox and demonstrate why 1/2 + 1/3 cannot equal 2/5 (which is smaller than half a glass!).",
        "partner_prompt": 'Ask student pairs: "If I give you half an apple (1/2) and then another third (1/3), how could the total ever be less than half an apple?"',
        "counterexample": "1/2 (0.50) + 1/3 (0.33) = 5/6 (0.83). The flawed rule gives 2/5 = 0.40.",
    }
    if check["concept_id"] == "SCI-ELEC-SERIES-CIRCUITS":
        reteach = {
            "title": "Current Conservation Analogy & Ammeter Demonstration",
            "description": "Several students suggested Bulb 1 consumes current before Bulb 2. Demonstrate the closed hydrodynamic water pipe loop where water cannot accumulate or disappear in a continuous loop.",
            "partner_prompt": 'Ask pairs: "What is actually used up by the bulb—the flowing electrons (current) or the energy they carry (voltage drop)?"',
            "counterexample": "Ammeters placed before and after Bulb 1 read identical amperes (e.g. 0.50A).",
        }
    elif check["concept_id"] == "MATH-ALG-LINEAR-EQ":
        reteach = {
            "title": "Equation Balance Scale Demonstration",
            "description": "Show that +7 is undone by subtracting 7 from both sides to keep the scales balanced, not by an arbitrary sign-swap rule.",
            "partner_prompt": 'Ask pairs: "Why does adding 7 to 22 unbalance the scale if 3x + 7 was already equal to 22?"',
            "counterexample": "3(5) + 7 = 22. If x were 29/3, 3(29/3) + 7 = 36 != 22.",
        }
    linked = conn.execute(
        "SELECT id FROM class_checks WHERE parent_check_id = %s ORDER BY created_at LIMIT 1",
        (check_id,),
    ).fetchone()
    check["question"] = question_by_id(check["question_id"])
    check["submissions_count"] = total
    check["total_roster_count"] = len(DEMO_ROSTER)
    return {
        "results": {
            "check": check,
            "total_submissions": total,
            "total_roster": len(DEMO_ROSTER),
            "understood_count": understood,
            "understood_percentage": round(understood * 100 / total) if total else 0,
            "needs_support_count": total - understood,
            "patterns": patterns,
            "student_submissions": submissions,
            "suggested_reteach_activity": reteach,
            "has_linked_reteach": bool(linked),
            "linked_reteach_id": linked[0] if linked else None,
        }
    }


@app.post("/class-checks/{check_id}/review")
def review_class_check(check_id: str, body: dict[str, Any] = Body(...), conn: Connection = Depends(get_connection)):
    row = conn.execute(
        "SELECT id, payload FROM class_submissions WHERE check_id = %s AND id = %s",
        (check_id, body.get("submission_id")),
    ).fetchone()
    if not row:
        if not conn.execute("SELECT 1 FROM class_checks WHERE id = %s", (check_id,)).fetchone():
            raise HTTPException(404, "Class check not found")
        raise HTTPException(404, "Submission not found")
    submission = dict(row[1])
    submission["teacher_reviewed"] = bool(body.get("teacher_reviewed", True))
    if "teacher_note" in body:
        submission["teacher_note"] = str(body["teacher_note"]).strip()
    conn.execute(
        """
        UPDATE class_submissions
        SET payload = %s,
            student_name = %s,
            student_answer = %s,
            student_explanation = %s,
            confidence = %s,
            is_understood = %s,
            teacher_reviewed = %s,
            teacher_note = %s
        WHERE id = %s
        """,
        (
            Jsonb(submission),
            submission["student_name"],
            submission["student_answer"],
            submission["student_explanation"],
            submission["confidence"],
            submission["is_understood"],
            submission["teacher_reviewed"],
            submission.get("teacher_note"),
            row[0],
        ),
    )
    return {"success": True, "submission": submission}


@app.post("/class-checks/{check_id}/reteach-check")
def create_reteach_check(check_id: str, conn: Connection = Depends(get_connection)):
    parent_row = _class_row(conn, check_id)
    if not parent_row:
        raise HTTPException(404, "Parent class check not found")
    parent = _check_data(parent_row)
    parent_question = question_by_id(parent["question_id"])
    reassessment_id = parent_question.get("reassessment_question", {}).get("id", parent["question_id"])
    reteach_id = f"{parent['id']}-RETEACH"
    code = f"{parent['code']}B"
    created = iso_now()
    reteach = {
        "id": reteach_id,
        "code": code,
        "title": f"Follow-Up Check: {parent['title']}",
        "class_level": parent["class_level"],
        "subject": parent["subject"],
        "chapter": parent["chapter"],
        "concept_id": parent["concept_id"],
        "question_id": reassessment_id,
        "created_at": created,
        "status": "active",
        "is_reteach": True,
        "parent_check_id": parent["id"],
    }
    conn.execute(
        """
        INSERT INTO class_checks (
            id, parent_check_id, question_id, is_reteach, created_at, payload,
            code, title, class_level, subject, chapter, concept_id, status
        )
        VALUES (%s, %s, %s, TRUE, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (id) DO NOTHING
        """,
        (
            reteach_id,
            parent["id"],
            reassessment_id,
            created,
            Jsonb(reteach),
            reteach["code"],
            reteach["title"],
            reteach["class_level"],
            reteach["subject"],
            reteach["chapter"],
            reteach["concept_id"],
            reteach["status"],
        ),
    )
    row = _class_row(conn, reteach_id)
    return {"reteach_check": _check_response(conn, row)}


@app.get("/class-checks/{check_id}/comparison")
def get_class_check_comparison(check_id: str, conn: Connection = Depends(get_connection)):
    current_row = _class_row(conn, check_id)
    if not current_row:
        raise HTTPException(404, "Class check not found")
    current = _check_data(current_row)
    if current["is_reteach"] and current.get("parent_check_id"):
        parent_id, reteach_id = current["parent_check_id"], check_id
    else:
        parent_id = check_id
        linked = conn.execute(
            "SELECT id FROM class_checks WHERE parent_check_id = %s ORDER BY created_at LIMIT 1",
            (check_id,),
        ).fetchone()
        reteach_id = linked[0] if linked else None
    if not reteach_id:
        raise HTTPException(404, "No linked follow-up reteach check found for this check")
    parent_row, reteach_row = _class_row(conn, parent_id), _class_row(conn, reteach_id)
    if not parent_row or not reteach_row:
        raise HTTPException(404, "No linked follow-up reteach check found for this check")
    parent = _check_data(parent_row)
    pre = {item["student_id"]: item for item in _submissions(conn, parent_id)}
    post = {item["student_id"]: item for item in _submissions(conn, reteach_id)}
    matched, improved, persistent = [], [], []
    pre_understood = post_understood = 0
    for student_id, before in pre.items():
        after = post.get(student_id)
        if not after:
            continue
        matched.append(before["student_name"])
        pre_understood += int(before["is_understood"])
        post_understood += int(after["is_understood"])
        if not before["is_understood"] and after["is_understood"]:
            improved.append(before["student_name"])
        elif not before["is_understood"] and not after["is_understood"]:
            persistent.append(before["student_name"])
    count = len(matched)
    summary = (
        f"{len(improved)} of {count} students who took both checks demonstrated improved reasoning following the reteach."
        if count
        else "No students have completed both checks yet."
    )
    return {
        "comparison": {
            "parent_check_id": parent_id,
            "reteach_check_id": reteach_id,
            "concept_name": parent["title"],
            "matched_students_count": count,
            "pre_understood_count": pre_understood,
            "post_understood_count": post_understood,
            "improved_students": improved,
            "persistent_students": persistent,
            "summary": summary,
        }
    }


@app.get("/api/taxonomy")
def get_taxonomy():
    return {
        "primary_categories": PRIMARY_CATEGORIES,
        "taxonomy": COGNIVAULT_TAXONOMY,
        "total_entries": len(COGNIVAULT_TAXONOMY),
        "version": "1.0",
        "scope": "Class 10 CBSE Learning Patterns Registry",
    }


@app.get("/api/taxonomy/{entry_id}")
def get_taxonomy_entry(entry_id: str):
    entry = COGNIVAULT_TAXONOMY.get(entry_id.upper())
    if not entry:
        raise HTTPException(404, f"Taxonomy entry {entry_id} not found in COGNIVAULT 1.0")
    category = PRIMARY_CATEGORIES.get(entry["primary_category"], {})
    return {"entry": {**entry, "category_name": category.get("name"), "category_description": category.get("description")}}


@app.get("/api/curriculum/cbse10")
def get_cbse10_curriculum():
    configured = [item for item in CONCEPT_GRAPH if item.get("has_diagnostic_items")]
    unconfigured = [item for item in CONCEPT_GRAPH if not item.get("has_diagnostic_items")]
    return {
        "academic_year": ACADEMIC_YEAR,
        "source": "Central Board of Secondary Education (CBSE) Class 10 Framework",
        "total_concepts": len(CONCEPT_GRAPH),
        "configured_concepts_count": len(configured),
        "unconfigured_concepts_count": len(unconfigured),
        "concepts": CONCEPT_GRAPH,
        "questions": DIAGNOSTIC_QUESTIONS,
    }


@app.get("/api/evidence/student/{student_id}/concept/{concept_id}")
def get_student_evidence(student_id: str, concept_id: str, conn: Connection = Depends(get_connection)):
    concept = next((item for item in CONCEPT_GRAPH if item["id"] == concept_id), None)
    return {
        "evidence": evaluate_student_evidence(
            conn,
            student_id,
            concept_id,
            concept.get("name", "Class 10 Concept") if concept else "Class 10 Concept",
            concept.get("subject", "Mathematics") if concept else "Mathematics",
            concept.get("chapter", "General") if concept else "General",
            concept.get("learning_outcome", "Demonstrate concept application") if concept else "Demonstrate concept application",
            _student_name(student_id),
        )
    }


@app.get("/api/evidence/concept/{concept_id}/class")
def get_class_evidence(concept_id: str, conn: Connection = Depends(get_connection)):
    concept = next((item for item in CONCEPT_GRAPH if item["id"] == concept_id), None)
    rows = conn.execute(
        """
        SELECT student_id FROM student_attempts
        WHERE concept_id = %s
        GROUP BY student_id
        ORDER BY MIN(attempt_timestamp)
        """,
        (concept_id,),
    ).fetchall()
    students = [
        evaluate_student_evidence(
            conn,
            row[0],
            concept_id,
            "Class Concept",
            "Subject",
            "Chapter",
            "Learning Outcome",
            f"Student {row[0]}",
        )
        for row in rows
    ]
    supported, understood, transfer, strong, insufficient = {}, 0, 0, 0, 0
    for evidence in students:
        transfer += int(evidence["transfer_achieved"])
        understood += int(evidence["evidence_status"] == "likely_understood")
        if evidence["evidence_status"] == "strong_pattern_detected":
            strong += 1
            pattern = evidence.get("supported_pattern")
            if pattern:
                key = f'{pattern["lg_id"]}: {pattern["name"]}'
                supported[key] = supported.get(key, 0) + 1
        if evidence["evidence_status"] in ("insufficient_evidence", "explore_further"):
            insufficient += 1
    return {
        "concept": concept or {"id": concept_id, "name": "Topic Concept", "subject": "Science", "chapter": "Ch 11"},
        "total_students_tracked": len(students),
        "transfer_achieved_count": transfer,
        "understood_count": understood,
        "strong_pattern_count": strong,
        "insufficient_evidence_count": insufficient,
        "supported_patterns_distribution": supported,
        "students_evidence": students,
    }


@app.post("/api/evidence/attempt")
def post_evidence_attempt(body: dict[str, Any] = Body(...), conn: Connection = Depends(get_connection)):
    for key in ("student_id", "concept_id", "question_id", "student_answer"):
        if not body.get(key):
            raise HTTPException(400, "student_id, concept_id, question_id, and student_answer are required")
    concept_id = body["concept_id"]
    concept = next((item for item in CONCEPT_GRAPH if item["id"] == concept_id), None)
    question = question_by_id(body["question_id"])
    attempt = {
        "student_id": body["student_id"],
        "student_name": body.get("student_name") or "Student",
        "check_id": body.get("check_id") or "CHK-LIVE",
        "academic_year": ACADEMIC_YEAR,
        "subject": concept.get("subject", "Mathematics") if concept else "Mathematics",
        "course_variant": concept.get("course_variant") if concept else None,
        "chapter": concept.get("chapter", "General") if concept else "General",
        "concept_id": concept_id,
        "learning_outcome": concept.get("learning_outcome", "Solve topic problems") if concept else "Solve topic problems",
        "question_id": body["question_id"],
        "question_type": body.get("question_type") or "diagnostic_initial",
        "question_version": "v1.0",
        "student_answer": str(body["student_answer"]).strip(),
        "selected_option": body.get("selected_option"),
        "written_explanation": str(body["written_explanation"]).strip() if body.get("written_explanation") else None,
        "working_steps": body.get("working_steps") if isinstance(body.get("working_steps"), list) else None,
        "confidence": float(body["confidence"]) if body.get("confidence") is not None else None,
        "attempt_timestamp": iso_now(),
        "attempt_type": body.get("attempt_type") or "first_attempt",
    }
    record = record_student_attempt(conn, attempt, question["expected_answer"])
    evidence = evaluate_student_evidence(
        conn,
        attempt["student_id"],
        concept_id,
        concept.get("name", "Topic Concept") if concept else "Topic Concept",
        concept.get("subject", "Mathematics") if concept else "Mathematics",
        concept.get("chapter", "General") if concept else "General",
        concept.get("learning_outcome", "Apply topic principles") if concept else "Apply topic principles",
        attempt["student_name"],
    )
    return {"success": True, "record": record, "evidence": evidence}


@app.post("/api/evidence/teacher-review")
def post_evidence_teacher_review(body: dict[str, Any] = Body(...), conn: Connection = Depends(get_connection)):
    if not body.get("student_id") or not body.get("concept_id") or not body.get("decision"):
        raise HTTPException(400, "student_id, concept_id, and decision are required")
    student_id, concept_id = body["student_id"], body["concept_id"]
    record_teacher_review(
        conn,
        student_id,
        concept_id,
        body["decision"],
        body.get("teacher_notes") or "",
        body.get("confirmed_lg_id"),
        body.get("corrected_lg_id"),
    )
    concept = next((item for item in CONCEPT_GRAPH if item["id"] == concept_id), None)
    return {
        "success": True,
        "evidence": evaluate_student_evidence(
            conn,
            student_id,
            concept_id,
            concept.get("name", "Topic Concept") if concept else "Topic Concept",
            concept.get("subject", "Mathematics") if concept else "Mathematics",
            concept.get("chapter", "General") if concept else "General",
            concept.get("learning_outcome", "Apply topic principles") if concept else "Apply topic principles",
            _student_name(student_id),
        ),
    }


@app.post("/api/evidence/reset-demo")
def reset_demo_evidence(conn: Connection = Depends(get_connection)):
    conn.execute("DELETE FROM student_attempts")
    seed_demo_evidence(conn)
    return {"success": True, "message": "Longitudinal demo evidence reset to baseline seed state."}


dist = ROOT / "dist"
if (dist / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}")
    def serve_frontend(path: str):
        root = dist.resolve()
        candidate = (root / path).resolve()
        if not candidate.is_relative_to(root):
            raise HTTPException(404, "Not found")
        if candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(root / "index.html")
