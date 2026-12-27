import json
import math
import random
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from psycopg import Connection
from psycopg.types.json import Jsonb

DATA = json.loads((Path(__file__).parent / "data" / "curriculum.json").read_text(encoding="utf-8"))
TAXONOMY_DATA = json.loads((Path(__file__).parent / "data" / "taxonomy.json").read_text(encoding="utf-8"))
INTERVENTIONS = json.loads((Path(__file__).parent / "data" / "interventions.json").read_text(encoding="utf-8"))
CONCEPT_GRAPH = DATA["concept_graph"]
DIAGNOSTIC_QUESTIONS = DATA["diagnostic_questions"]
COGNIVAULT_TAXONOMY = TAXONOMY_DATA["taxonomy"]
PRIMARY_CATEGORIES = TAXONOMY_DATA["primary_categories"]
CATEGORIES = ("C1", "C2", "C3", "C4", "C5")
ACADEMIC_YEAR = "2025-26 (CBSE Curriculum Framework)"


def iso_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def rounded(value: float, digits: int = 0) -> float:
    factor = 10**digits
    return math.floor(value * factor + 0.5) / factor


def normalize_answer(value: str | None) -> str:
    return re.sub(r"[^a-z0-9./=+-]", "", (value or "").lower())


def compute_entropy(probabilities: dict[str, float]) -> float:
    total = sum(probabilities.values())
    if total == 0:
        return 2.32
    return -sum((p / total) * math.log2(p / total) for p in probabilities.values() if p > 0)


def update_belief(priors: dict[str, float], favored_category: str, likelihood_ratio: float) -> dict[str, Any]:
    likelihoods = {
        "C1": likelihood_ratio if favored_category == "C1" else (1.5 if favored_category == "C4" else 0.8),
        "C2": likelihood_ratio if favored_category == "C2" else 0.7,
        "C3": likelihood_ratio if favored_category == "C3" else 0.8,
        "C4": likelihood_ratio if favored_category == "C4" else (1.4 if favored_category == "C1" else 0.7),
        "C5": likelihood_ratio if favored_category == "C5" else 0.7,
    }
    steps = []
    normalizer = 0.0
    for category in CATEGORIES:
        unnormalized = priors[category] * likelihoods[category]
        normalizer += unnormalized
        steps.append(
            {
                "category": category,
                "prior": rounded(priors[category], 3),
                "likelihood": rounded(likelihoods[category], 3),
                "unnormalized_posterior": rounded(unnormalized, 3),
                "normalized_posterior": 0,
            }
        )
    updated = {}
    for step in steps:
        posterior = min(0.96, max(0.02, step["unnormalized_posterior"] / (normalizer or 1)))
        step["normalized_posterior"] = rounded(posterior, 3)
        updated[step["category"]] = step["normalized_posterior"]
    sorted_categories = sorted(CATEGORIES, key=lambda category: updated[category], reverse=True)
    primary = sorted_categories[0]
    secondary = [category for category in sorted_categories[1:] if updated[category] >= 0.35]
    entropy = rounded(compute_entropy(updated), 2)
    confidence_delta = rounded(updated[primary] - priors[primary], 3)
    status = "UNVERIFIED"
    if updated[primary] >= 0.78 and entropy < 1.7:
        status = "SUFFICIENTLY_SUPPORTED"
    elif updated[primary] >= 0.55:
        status = "PROVISIONALLY_SUPPORTED"
    explanation = (
        f"Follow-up evidence increased posterior probability of {primary} from "
        f"{rounded(priors[primary] * 100):.0f}% to {rounded(updated[primary] * 100):.0f}% "
        f"(likelihood ratio: {likelihood_ratio:.1f}x, entropy: {entropy})."
    )
    return {
        "previous_probabilities": priors,
        "updated_probabilities": updated,
        "primary_gap": primary,
        "secondary_gaps": secondary,
        "verification_status": status,
        "confidence_delta": confidence_delta,
        "entropy": entropy,
        "bayesian_steps": steps,
        "explanation": explanation,
    }


def execute_diagnosis(
    question: dict[str, Any],
    student_answer: str,
    student_explanation: str,
    student_steps: list[str] | None = None,
) -> dict[str, Any]:
    student_steps = student_steps or []
    answer = normalize_answer(student_answer)
    explanation = f"{student_explanation or ''} {' '.join(student_steps)}".lower()
    options = question.get("options") or []
    matched_option = next(
        (
            option
            for option in options
            if answer == normalize_answer(option["key"])
            or answer == normalize_answer(option["text"])
            or (len(normalize_answer(option["text"])) > 2 and normalize_answer(option["text"]) in answer)
        ),
        None,
    )
    expected = normalize_answer(question.get("expected_answer"))
    correct_option = next((option for option in options if not option.get("indicates_gap")), None)
    answer_is_correct = bool(expected) and (
        answer == expected or (len(expected) > 3 and expected in answer)
    )
    if correct_option:
        answer_is_correct = answer_is_correct or answer in {
            normalize_answer(correct_option["key"]),
            normalize_answer(correct_option["text"]),
        }

    gap = None
    signal = ""
    if question["concept_id"] == "MATH-FRAC-ADD-DIFF-DENOM":
        if (
            re.search(r"\b(top|numerator)\b", explanation)
            and re.search(r"\b(bottom|denominator)\b", explanation)
            and re.search(r"\b(add|added|adding|plus|sum)\b", explanation)
        ):
            gap, signal = "C4", "The explanation says the numerator and denominator were added separately."
        elif re.search(r"common denominator|lcm|sixths", explanation) and re.search(r"2/6|2/12", answer + explanation):
            gap, signal = "C3", "The explanation identifies a common denominator but does not scale both numerators."
    elif question["concept_id"] == "MATH-ALG-LINEAR-EQ" and (
        re.search(r"29/3|9\.67", answer) or re.search(r"added 7|22\s*\+\s*7", explanation)
    ):
        gap, signal = "C3", "The response adds 7 to 22 when isolating the variable."
    elif question["concept_id"] == "SCI-ELEC-SERIES-CIRCUITS" and re.search(
        r"uses? up|consum(ed|es)|less current|fresh current", explanation
    ):
        gap, signal = "C4", "The explanation describes current as being used up by the first bulb."
    if not gap and not answer_is_correct and matched_option and matched_option.get("indicates_gap"):
        gap = matched_option["indicates_gap"]
        signal = f"The response matches option {matched_option['key']}: “{matched_option['text']}”."
    is_correct = answer_is_correct and not gap
    probabilities = {category: 0.2 for category in CATEGORIES}
    evidence_for = (
        [f'The submitted response matches the expected answer for “{question["title"]}”. No learning-gap hypothesis was raised.']
        if is_correct
        else [
            signal,
            f'Observed working: “{" → ".join(student_steps)}”.'
            if student_steps
            else f'Observed answer: “{student_answer}”.',
        ]
        if gap
        else [
            f'The answer “{student_answer}” does not match the expected answer, but it does not match a supported misconception pattern for this question.'
        ]
    )
    return {
        "primary_gap": gap or "C1",
        "candidate_gap": gap,
        "secondary_gaps": [],
        "probabilities": probabilities,
        "verification_status": "UNVERIFIED",
        "entropy": rounded(compute_entropy(probabilities), 2),
        "is_ambiguous": True,
        "is_correct": is_correct,
        "evidence_for": evidence_for,
        "evidence_against": ["One response is not enough to confirm a persistent learning pattern."] if gap else [],
    }


def question_by_id(question_id: str) -> dict[str, Any]:
    question = next((item for item in DIAGNOSTIC_QUESTIONS if item["id"] == question_id), None)
    if question:
        return question
    for original in DIAGNOSTIC_QUESTIONS:
        reassessment = original.get("reassessment_question", {})
        if reassessment.get("id") == question_id:
            return {
                "id": reassessment["id"],
                "concept_id": original["concept_id"],
                "class_level": original["class_level"],
                "subject": original["subject"],
                "chapter": original["chapter"],
                "title": f'{original["title"]} (Follow-Up Check)',
                "prompt": reassessment["prompt"],
                "math_expression": reassessment.get("math_expression"),
                "options": reassessment.get("options"),
                "expected_answer": reassessment["expected_answer"],
                "solution_steps": reassessment["solution_steps"],
                "common_distractors": original.get("common_distractors", []),
                "targeted_followup": original["targeted_followup"],
                "reassessment_question": reassessment,
            }
    return DIAGNOSTIC_QUESTIONS[0]


def public_question(question: dict[str, Any]) -> dict[str, Any]:
    return {
        key: question[key]
        for key in ("id", "concept_id", "class_level", "subject", "chapter", "title", "prompt", "math_expression", "options")
        if key in question
    }


def identify_candidate_lgs(
    concept_id: str,
    answer: str,
    explanation: str = "",
    selected_option: str | None = None,
) -> list[dict[str, Any]]:
    norm_answer = (answer or "").strip().lower()
    norm_explanation = (explanation or "").lower()
    candidates = []

    def candidate(lg_id: str, subcategory_id: str, description: str, primary: str | None = None, evidence: str = ""):
        entry = COGNIVAULT_TAXONOMY.get(lg_id)
        if not entry:
            return
        candidates.append(
            {
                "lg_id": lg_id,
                "lg_name": entry["name"],
                "subcategory_id": subcategory_id,
                "subcategory_description": description,
                "primary_category": primary or entry["primary_category"],
                "evidence_for": [evidence],
                "evidence_against": [],
                "status": "candidate",
            }
        )

    if "ELEC" in concept_id or "CIRCUIT" in concept_id:
        if (
            any(term in norm_answer for term in ("bulb 1", "b1"))
            or selected_option == "B"
            or any(term in norm_explanation for term in ("uses up", "consumes", "less current", "gets current first"))
        ):
            candidate(
                "LG11",
                "LG11A",
                COGNIVAULT_TAXONOMY.get("LG11", {}).get("subcategories", {}).get("LG11A", "Believes a bulb uses up current"),
                evidence=f'Student stated: "{answer}". Reasoning suggests electric current is consumed sequentially as fuel.',
            )
            if any(term in norm_explanation for term in ("voltage", "volts", "power")):
                candidate(
                    "LG16",
                    "LG16A",
                    COGNIVAULT_TAXONOMY.get("LG16", {}).get("subcategories", {}).get("LG16A", ""),
                    evidence=f'Explanation mentions voltage and current interchangeably: "{explanation}".',
                )
        if selected_option == "D" or "i = v * r" in norm_answer or "i = v * r" in norm_explanation:
            candidate("LG32", "LG32A", COGNIVAULT_TAXONOMY.get("LG32", {}).get("subcategories", {}).get("LG32A", ""), evidence="Used I = V * R instead of I = V / R.")
        if any(term in norm_answer for term in ("same voltage", "full battery")) or "full voltage" in norm_explanation:
            candidate("LG14", "LG14A", COGNIVAULT_TAXONOMY.get("LG14", {}).get("subcategories", {}).get("LG14A", ""), evidence="Assumed every series component receives full battery voltage without dividing.")

    if "FRAC" in concept_id or "RATIONAL" in concept_id:
        if any(term in norm_answer for term in ("2/5", "2/7")) or selected_option == "B" or (
            "top" in norm_explanation and "bottom" in norm_explanation
        ) or "1+1" in norm_explanation:
            candidate(
                "LG27",
                "LG27A",
                "Applies whole-number addition directly to fraction numerators and denominators",
                "C4",
                f'Student answered "{answer}". Calculated (1+1)/(2+3) treating fraction components as separate integers.',
            )
            candidate(
                "LG01",
                "LG01A",
                "Answers ratio comparison instead of sum",
                evidence="Could be treating 1:2 and 1:3 as pooled ratios (2 in 5 total items).",
            )
        if any(term in norm_answer for term in ("2/6", "2/12")) or selected_option == "C":
            candidate(
                "LG38",
                "LG38A",
                "Skips numerator equivalence scaling step after identifying LCM",
                evidence="Found common denominator 6, but directly summed original numerators 1 + 1 = 2 without multiplying by equivalence factors.",
            )

    if "ALG" in concept_id or "LINEAR" in concept_id:
        if any(term in norm_answer for term in ("29", "9.67")) or selected_option == "B":
            candidate("LG39", "LG39A", "Positive or negative sign error when transposing across equality", evidence="Added 7 instead of subtracting 7 when isolating variable term.")
            candidate("LG10", "LG10B", "Followed mechanical shift rule without verifying balance equality", evidence="Explanation indicates mechanical transposition rather than inverse operations.")
        if "12" in norm_answer or selected_option == "C":
            candidate("LG04", "LG04A", "Subtracted coefficient 3 instead of dividing multiplicative factor", "C1", "Applied subtraction (15 - 3 = 12) rather than multiplicative inverse (15 / 3 = 5).")

    if not candidates:
        candidate("LG01", "LG01A", "Possible question misread or unstated assumption", evidence=f'Submitted answer "{answer}" does not match the target standard.')
        candidate("LG07", "LG07A", "Missing Information or unstated assumption", evidence=f'Explanation "{explanation}" requires verification through follow-up.')
    return candidates


def check_is_understood(
    concept_id: str,
    answer: str,
    expected_answer: str,
    explanation: str = "",
    selected_option: str | None = None,
) -> bool:
    norm_answer = (answer or "").strip().lower()
    expected = (expected_answer or "").strip().lower()
    if selected_option == "A" and "ALG_REV" not in concept_id:
        return True
    if selected_option == "B" and "REASSESS" in concept_id:
        return True
    if norm_answer == expected or (len(expected) > 15 and len(norm_answer) > 5 and expected in norm_answer):
        return True
    if "5/6" in norm_answer and "FRAC" in concept_id:
        return True
    if "7/12" in norm_answer and "FRAC" in concept_id:
        return True
    if "identical" in norm_answer and "ELEC" in concept_id:
        return True
    if "same current" in norm_answer and "ELEC" in concept_id:
        return True
    if "2 amperes" in norm_answer and "ELEC" in concept_id:
        return True
    return norm_answer in ("x = 5", "5", "y = 6", "6")


def record_student_attempt(
    conn: Connection,
    attempt: dict[str, Any],
    expected_answer: str,
    record_id: str | None = None,
) -> dict[str, Any]:
    understood = check_is_understood(
        attempt["concept_id"],
        attempt["student_answer"],
        expected_answer,
        attempt.get("written_explanation", ""),
        attempt.get("selected_option"),
    )
    contradictory = []
    candidates = []
    if understood:
        contradictory.append(
            f'Attempt on {attempt["question_id"]} ({attempt["attempt_type"]}): Produced correct answer "{attempt["student_answer"]}".'
        )
    else:
        candidates = identify_candidate_lgs(
            attempt["concept_id"],
            attempt["student_answer"],
            attempt.get("written_explanation", ""),
            attempt.get("selected_option"),
        )
    record = {
        **attempt,
        "id": record_id or f'ATT-{int(time.time() * 1000)}-{random.randrange(1000)}',
        "expectedAnswer": expected_answer,
        "is_correct": understood,
        "is_understood": understood,
        "candidate_hypotheses": candidates,
        "contradicting_evidence": contradictory,
    }
    conn.execute(
        """
        INSERT INTO student_attempts (
            id, tenant_id, student_id, student_name, check_id, concept_id, question_id,
            attempt_type, question_type, is_understood, attempt_timestamp, payload
        )
        VALUES (%s, current_setting('app.tenant_id'), %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            record["id"],
            record["student_id"],
            record["student_name"],
            record["check_id"],
            record["concept_id"],
            record["question_id"],
            record["attempt_type"],
            record["question_type"],
            record["is_understood"],
            record["attempt_timestamp"],
            Jsonb(record),
        ),
    )
    return record


def student_attempts(conn: Connection, student_id: str, concept_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT payload, student_name, check_id, question_id, attempt_type,
               question_type, is_understood, attempt_timestamp
        FROM student_attempts
        WHERE student_id = %s AND concept_id = %s
        ORDER BY attempt_timestamp, id
        """,
        (student_id, concept_id),
    ).fetchall()
    attempts = []
    for row in rows:
        attempt = dict(row[0])
        attempt.update(
            student_name=row[1],
            check_id=row[2],
            question_id=row[3],
            attempt_type=row[4],
            question_type=row[5],
            is_understood=row[6],
            attempt_timestamp=row[7].isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        )
        attempts.append(attempt)
    return attempts


def evaluate_student_evidence(
    conn: Connection,
    student_id: str,
    concept_id: str,
    concept_name: str,
    subject: str,
    chapter: str,
    learning_outcome: str,
    student_name: str,
) -> dict[str, Any]:
    attempts = student_attempts(conn, student_id, concept_id)
    summary = {
        "student_id": student_id,
        "student_name": student_name,
        "concept_id": concept_id,
        "concept_name": concept_name,
        "subject": subject,
        "chapter": chapter,
        "learning_outcome": learning_outcome,
        "academic_year": ACADEMIC_YEAR,
        "attempts_count": len(attempts),
        "attempts": attempts,
    }
    if not attempts:
        return {
            **summary,
            "evidence_status": "insufficient_evidence",
            "learning_workflow_status": "not_started",
            "unresolved_candidates": [],
            "transfer_achieved": False,
            "plain_language_feedback": {
                "summary": "No attempts have been completed for this topic yet.",
                "observed_evidence": "Pending student quiz or class check submission.",
                "suggested_next_step": "Assign the initial topic diagnostic check.",
                "repair_activity": "None needed prior to initial assessment.",
                "safeguard_note": "MIND-OS tracks only observable response patterns from assigned educational tasks.",
            },
            "teacher_reteach_recommendation": {
                "title": "Initial Check Pending",
                "activity": "Assign the standard post-lesson check to gather initial formative evidence.",
                "partner_discussion": "Not applicable yet.",
                "counterexample": "Not applicable yet.",
                "repair_strategy_reference": "General concept diagnostic check.",
            },
        }

    latest = attempts[-1]
    occurrence: dict[str, dict[str, Any]] = {}
    has_contradicting_correct = False
    transfer_achieved = False
    for attempt in attempts:
        if attempt["attempt_type"] == "transfer_check" and attempt["is_understood"]:
            transfer_achieved = True
        if attempt["is_understood"]:
            has_contradicting_correct = True
        for candidate in attempt["candidate_hypotheses"]:
            entry = occurrence.setdefault(
                candidate["lg_id"], {"count": 0, "candidate": candidate}
            )
            entry["count"] += 1
    teacher_review = next(
        (item.get("teacher_review") for item in reversed(attempts) if item.get("teacher_review", {}).get("reviewed")),
        None,
    )
    sorted_candidates = sorted(occurrence.values(), key=lambda entry: entry["count"], reverse=True)
    evidence_status = "insufficient_evidence"
    workflow_status = "check_in_progress"
    supported_pattern = None
    unresolved = []

    def support(entry: dict[str, Any], count: int, evidence_summary: str) -> dict[str, Any] | None:
        taxonomy = COGNIVAULT_TAXONOMY.get(entry["lg_id"])
        if not taxonomy:
            return None
        return {
            "lg_id": taxonomy["id"],
            "name": taxonomy["name"],
            "subcategory_id": entry.get("subcategory_id"),
            "subcategory_description": entry.get("subcategory_description"),
            "primary_category": taxonomy["primary_category"],
            "primary_category_name": PRIMARY_CATEGORIES[taxonomy["primary_category"]]["name"],
            "observable_signals": taxonomy["observable_signals"],
            "verification_prompt": taxonomy["verification_prompt"],
            "repair_strategy": taxonomy["repair_strategy"],
            "do_not_infer": taxonomy["do_not_infer"],
            "supporting_responses_count": count,
            "evidence_summary": evidence_summary,
        }

    if transfer_achieved:
        workflow_status, evidence_status = "transfer_achieved", "likely_understood"
    elif teacher_review and teacher_review.get("decision") == "confirmed" and teacher_review.get("confirmed_lg_id"):
        confirmed = teacher_review["confirmed_lg_id"]
        entry = {"lg_id": confirmed}
        supported_pattern = support(
            entry,
            len(attempts),
            f'Pattern confirmed by teacher review: "{teacher_review.get("teacher_notes") or "Confirmed from student response evidence."}"',
        )
        if supported_pattern:
            evidence_status, workflow_status = "strong_pattern_detected", "repair_in_progress"
    elif teacher_review and teacher_review.get("decision") == "dismissed":
        evidence_status, workflow_status = "insufficient_evidence", "teacher_review"
    elif len(attempts) == 1:
        if latest["is_understood"]:
            evidence_status = "likely_understood"
        else:
            unresolved = [item["candidate"] for item in sorted_candidates]
    else:
        top = sorted_candidates[0] if sorted_candidates else None
        if top and top["count"] >= 2 and not latest["is_understood"]:
            supported_pattern = support(
                top["candidate"],
                top["count"],
                f'Observed consistently across {top["count"]} distinct quiz/check responses without contradiction.',
            )
            if supported_pattern:
                evidence_status, workflow_status = "strong_pattern_detected", "repair_in_progress"
        elif has_contradicting_correct and not latest["is_understood"]:
            evidence_status = "unresolved_mixed"
            unresolved = [item["candidate"] for item in sorted_candidates]
        elif len(sorted_candidates) > 1 and sorted_candidates[0]["count"] == sorted_candidates[1]["count"] == 1:
            evidence_status = "explore_further"
            unresolved = [item["candidate"] for item in sorted_candidates]
        elif latest["is_understood"]:
            evidence_status, workflow_status = "likely_understood", "re_tested"

    summary_text = "Your answers suggest a strong grasp of the main ideas for this topic!"
    evidence_text = f"Completed {len(attempts)} learning check(s)."
    next_text = "Ready for a new concept or enrichment challenge."
    repair_text = "Keep practicing with varied application problems."
    if transfer_achieved:
        summary_text = "Transfer demonstrated! You successfully applied the concept to a new, unfamiliar scenario."
        evidence_text = "Verified through correct response to an independent transfer check."
        next_text = "Marked as Transfer Achieved. Proceed to next syllabus outcome."
        repair_text = "Congratulations on working through this concept!"
    elif supported_pattern:
        summary_text = f'Your recent responses showed a recurring pattern: "{supported_pattern["name"]}". This is a very common stepping stone that many students encounter.'
        evidence_text = f'Observed in your calculations and explanations across {supported_pattern["supporting_responses_count"]} separate checks.'
        next_text = f'Try this verification prompt: "{supported_pattern["verification_prompt"]}"'
        repair_text = f'Recommended learning activity: {supported_pattern["repair_strategy"]}'
    elif evidence_status == "insufficient_evidence":
        summary_text = "We need a little more evidence before recommending a specific study activity."
        evidence_text = "A single answer is not enough to conclude how you are reasoning about this topic."
        next_text = "Try the short follow-up question to see how your thinking applies in a slightly different problem."
        repair_text = "Review the key definitions and worked examples for this section."
    elif evidence_status in ("unresolved_mixed", "explore_further"):
        summary_text = "Your responses showed a mix of different reasoning approaches across problems."
        evidence_text = f'Different attempts pointed to different possible ideas ({", ".join(c["lg_name"] for c in unresolved)}).'
        next_text = "Discuss with your teacher to clarify which method fits this topic best."
        repair_text = "Work through a side-by-side comparison problem."

    reteach = {
        "title": "Monitor Progress & Celebrate Transfer",
        "activity": "Student has successfully demonstrated transfer on this learning outcome.",
        "partner_discussion": "Can invite student to share their solution strategy with a peer.",
        "counterexample": "N/A",
        "repair_strategy_reference": "Curriculum Transfer Achieved.",
    }
    if supported_pattern:
        reteach = {
            "title": f'Targeted Reteach for {supported_pattern["name"]} ({supported_pattern["lg_id"]})',
            "activity": f'Conduct a 5-to-10 minute focused intervention: {supported_pattern["repair_strategy"]}',
            "partner_discussion": f'Partner Prompt: "{supported_pattern["verification_prompt"]}"',
            "counterexample": supported_pattern["observable_signals"],
            "repair_strategy_reference": f'COGNIVAULT {supported_pattern["lg_id"]} Strategy: {supported_pattern["repair_strategy"]}',
        }
    elif evidence_status in ("insufficient_evidence", "explore_further"):
        reteach = {
            "title": "Administer Follow-Up / Transfer Check",
            "activity": "Assign an isomorphic or transfer check with different numbers/diagrams to verify whether the initial error was a slip or a recurring pattern.",
            "partner_discussion": 'Ask the student to state: "What is given, what stay fixed, and what are we solving for?"',
            "counterexample": "Single error is insufficient for classification.",
            "repair_strategy_reference": "Awaiting multi-test verification.",
        }

    return {
        **summary,
        "evidence_status": evidence_status,
        "learning_workflow_status": workflow_status,
        "supported_pattern": supported_pattern,
        "unresolved_candidates": unresolved,
        "transfer_achieved": transfer_achieved,
        "teacher_review": teacher_review,
        "plain_language_feedback": {
            "summary": summary_text,
            "observed_evidence": evidence_text,
            "suggested_next_step": next_text,
            "repair_activity": repair_text,
            "safeguard_note": (
                f'Reminder: This indicates an observable response pattern on this specific task ({supported_pattern["name"]}), NOT an inherent trait or permanent learning difficulty. Do not infer: {supported_pattern["do_not_infer"]}'
                if supported_pattern
                else "All observations are based strictly on assigned quiz and check responses."
            ),
        },
        "teacher_reteach_recommendation": reteach,
    }


def record_teacher_review(
    conn: Connection,
    student_id: str,
    concept_id: str,
    decision: str,
    teacher_notes: str,
    confirmed_lg_id: str | None = None,
    corrected_lg_id: str | None = None,
) -> None:
    attempts = student_attempts(conn, student_id, concept_id)
    if not attempts:
        placeholder = {
            "id": f"ATT-TEACHER-{int(time.time() * 1000)}",
            "student_id": student_id,
            "student_name": "Student",
            "check_id": "MANUAL-REVIEW",
            "academic_year": "2025-26",
            "subject": "Mathematics",
            "chapter": "General",
            "concept_id": concept_id,
            "learning_outcome": "Teacher Observation",
            "question_id": "REVIEW",
            "question_type": "diagnostic_initial",
            "question_version": "1.0",
            "student_answer": "Teacher logged observation",
            "attempt_timestamp": iso_now(),
            "attempt_type": "first_attempt",
            "is_correct": False,
            "is_understood": False,
            "candidate_hypotheses": [],
            "contradicting_evidence": [],
        }
        conn.execute(
            """
            INSERT INTO student_attempts (
                id, tenant_id, student_id, student_name, check_id, concept_id, question_id,
                attempt_type, question_type, is_understood, attempt_timestamp, payload
            )
            VALUES (%s, current_setting('app.tenant_id'), %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                placeholder["id"],
                student_id,
                placeholder["student_name"],
                placeholder["check_id"],
                concept_id,
                placeholder["question_id"],
                placeholder["attempt_type"],
                placeholder["question_type"],
                placeholder["is_understood"],
                placeholder["attempt_timestamp"],
                Jsonb(placeholder),
            ),
        )
        attempts.append(placeholder)
    latest = attempts[-1]
    latest["teacher_review"] = {
        "reviewed": True,
        "decision": decision,
        "reviewed_at": iso_now(),
        "teacher_notes": teacher_notes.strip(),
        "confirmed_lg_id": confirmed_lg_id,
        "corrected_lg_id": corrected_lg_id,
    }
    conn.execute(
        "UPDATE student_attempts SET payload = %s WHERE id = %s",
        (Jsonb(latest), latest["id"]),
    )


def seed_demo_evidence(conn: Connection) -> None:
    now = datetime.now(timezone.utc)
    seeds = [
        ("STD-103", "Rohan Gupta", "CHK-DEMO-01", "MATH-FRAC-ADD-DIFF-DENOM", "Q-FRAC-01", "5/6", "2/5", "I added 1+1 on top to get 2, and 2+3 on the bottom to get 5.", "B", "first_attempt", "diagnostic_initial", timedelta(minutes=70), []),
        ("STD-103", "Rohan Gupta", "CHK-DEMO-01-FOLLOWUP", "MATH-FRAC-ADD-DIFF-DENOM", "Q-FRAC-01-FOLLOWUP", "No, 2/5 cannot be right", "2 pieces out of 5 slices total", "1 piece plus 1 piece is 2 slices, out of 2+3=5 total slices.", "F2", "follow_up", "targeted_followup", timedelta(minutes=60), []),
        ("STD-103", "Rohan Gupta", "CHK-DEMO-01-RETEACH", "MATH-FRAC-ADD-DIFF-DENOM", "Q-FRAC-01-REASSESS", "7/12", "7/12", "After seeing the pizza model, I knew 2/7 was wrong. 1/4 = 3/12 and 1/3 = 4/12. 3/12 + 4/12 = 7/12.", "B", "transfer_check", "transfer_check", timedelta(minutes=20), ["1/4 = 3/12", "1/3 = 4/12", "3/12 + 4/12 = 7/12"]),
        ("STD-106", "Kabir Verma", "CHK-DEMO-01", "MATH-FRAC-ADD-DIFF-DENOM", "Q-FRAC-01", "5/6", "2/5", "Added both top and bottom numbers.", "B", "first_attempt", "diagnostic_initial", timedelta(minutes=40), []),
        ("STD-106", "Kabir Verma", "CHK-DEMO-01-RETEACH", "MATH-FRAC-ADD-DIFF-DENOM", "Q-FRAC-01-REASSESS", "7/12", "2/7", "1+1=2 and 4+3=7.", "A", "transfer_check", "transfer_check", timedelta(minutes=10), []),
        ("STD-105", "Ananya Singh", "CHK-ELEC-DEMO", "SCI-ELEC-SERIES-CIRCUITS", "Q-ELEC-01", "Both bulbs have identical brightness", "Bulb 1 is brighter", "Bulb 1 gets fresh current from the battery before Bulb 2 uses up the rest.", "B", "first_attempt", "diagnostic_initial", timedelta(minutes=60), []),
        ("STD-105", "Ananya Singh", "CHK-ELEC-DEMO", "SCI-ELEC-SERIES-CIRCUITS", "Q-ELEC-01-FOLLOWUP", "Exactly 0.50 Amperes", "Less than 0.50 Amperes", "Bulb 1 converted some of the amperes into light and heat.", "E2", "follow_up", "targeted_followup", timedelta(minutes=47), []),
    ]
    for index, seed in enumerate(seeds, start=1):
        student_id, name, check_id, concept_id, question_id, expected, answer, explanation, option, attempt_type, question_type, age, steps = seed
        attempt_id = f"DEMO-ATT-{index:02d}"
        if conn.execute("SELECT 1 FROM student_attempts WHERE id = %s", (attempt_id,)).fetchone():
            continue
        attempt = {
            "id": attempt_id,
            "student_id": student_id,
            "student_name": name,
            "check_id": check_id,
            "academic_year": ACADEMIC_YEAR,
            "subject": "Science" if "ELEC" in concept_id else "Mathematics",
            "chapter": "Electricity (Ch 11/12)" if "ELEC" in concept_id else "Fractions & Rational Numbers",
            "concept_id": concept_id,
            "learning_outcome": "Apply conservation of charge to series electrical circuits" if "ELEC" in concept_id else "Perform addition on unlike rational numbers using equivalent denominators",
            "question_id": question_id,
            "question_type": question_type,
            "question_version": "v1.0",
            "student_answer": answer,
            "selected_option": option,
            "written_explanation": explanation,
            "working_steps": steps,
            "confidence": 4,
            "attempt_timestamp": (now - age).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "attempt_type": attempt_type,
        }
        record_student_attempt(conn, attempt, expected, attempt_id)


def intervention_for(gap_type: str, concept_id: str) -> dict[str, Any]:
    concept = concept_id if concept_id in INTERVENTIONS else "__generic__"
    return {**INTERVENTIONS[concept][gap_type], "concept_id": concept_id}
