INSERT INTO student_profiles (
    student_id, tenant_id, payload, name, class_level, target_subject, completed_sessions
)
VALUES (
    'STD-101', 'demo',
    '{"id":"STD-101","name":"Aarav Sharma","class_level":"Class 7","target_subject":"Mathematics","completed_sessions":2,"concept_mastery":{"MATH-FACTORS-MULTIPLES":0.85,"MATH-FRAC-PARTS":0.8,"MATH-FRAC-EQUIV":0.65,"MATH-FRAC-ADD-DIFF-DENOM":0.35,"MATH-ALG-LIKE-TERMS":0.75,"MATH-ALG-LINEAR-EQ":0.5},"flagged_gaps":["C4","C3"]}'::jsonb,
    'Aarav Sharma', 'Class 7', 'Mathematics', 2
)
ON CONFLICT (tenant_id, student_id) DO NOTHING;

INSERT INTO class_checks (
    id, tenant_id, parent_check_id, question_id, is_reteach, created_at, payload,
    code, title, class_level, subject, chapter, concept_id, status
)
VALUES
(
    'CHK-DEMO-01',
    'demo',
    NULL,
    'Q-FRAC-01',
    FALSE,
    NOW() - INTERVAL '2 hours',
    '{"id":"CHK-DEMO-01","code":"FRAC-7A","title":"Exit Ticket: Adding Unlike Fractions (1/2 + 1/3)","class_level":"Class 7","subject":"Mathematics","chapter":"Fractions and Decimals","concept_id":"MATH-FRAC-ADD-DIFF-DENOM","question_id":"Q-FRAC-01","status":"active","is_reteach":false}'::jsonb,
    'FRAC-7A', 'Exit Ticket: Adding Unlike Fractions (1/2 + 1/3)',
    'Class 7', 'Mathematics', 'Fractions and Decimals',
    'MATH-FRAC-ADD-DIFF-DENOM', 'active'
),
(
    'CHK-DEMO-01-RETEACH',
    'demo',
    'CHK-DEMO-01',
    'Q-FRAC-01-REASSESS',
    TRUE,
    NOW() - INTERVAL '30 minutes',
    '{"id":"CHK-DEMO-01-RETEACH","code":"FRAC-7B","title":"Follow-Up Check: Transfer on Unlike Fractions (1/4 + 1/3)","class_level":"Class 7","subject":"Mathematics","chapter":"Fractions and Decimals","concept_id":"MATH-FRAC-ADD-DIFF-DENOM","question_id":"Q-FRAC-01-REASSESS","status":"active","is_reteach":true,"parent_check_id":"CHK-DEMO-01"}'::jsonb,
    'FRAC-7B', 'Follow-Up Check: Transfer on Unlike Fractions (1/4 + 1/3)',
    'Class 7', 'Mathematics', 'Fractions and Decimals',
    'MATH-FRAC-ADD-DIFF-DENOM', 'active'
)
ON CONFLICT (tenant_id, id) DO NOTHING;

INSERT INTO class_submissions (
    id, tenant_id, check_id, student_id, submitted_at, payload, student_name,
    student_answer, student_explanation, confidence, is_understood,
    teacher_reviewed, teacher_note
)
VALUES
(
    'SUB-01', 'demo', 'CHK-DEMO-01', 'STD-101', NOW() - INTERVAL '90 minutes',
    '{"id":"SUB-01","check_id":"CHK-DEMO-01","student_id":"STD-101","student_name":"Aarav Sharma","student_answer":"5/6","student_explanation":"Converted 1/2 into 3/6 and 1/3 into 2/6. Added 3/6 + 2/6 = 5/6.","confidence":5,"is_understood":true,"detected_signal":{"category":"UNDERSTOOD","label":"Appears Understood","description":"Response matches target principle and accurate calculation.","evidence":"Correct answer 5/6 with proper LCM common denominator scaling steps.","status":"likely_understood"},"teacher_reviewed":true,"teacher_note":"Demonstrates solid mastery of common denominators."}'::jsonb,
    'Aarav Sharma', '5/6',
    'Converted 1/2 into 3/6 and 1/3 into 2/6. Added 3/6 + 2/6 = 5/6.',
    5, TRUE, TRUE, 'Demonstrates solid mastery of common denominators.'
),
(
    'SUB-02', 'demo', 'CHK-DEMO-01', 'STD-102', NOW() - INTERVAL '80 minutes',
    '{"id":"SUB-02","check_id":"CHK-DEMO-01","student_id":"STD-102","student_name":"Diya Patel","student_answer":"5/6","student_explanation":"LCM of 2 and 3 is 6. So 3/6 + 2/6 = 5/6.","confidence":4,"is_understood":true,"detected_signal":{"category":"UNDERSTOOD","label":"Appears Understood","description":"Response matches target principle and accurate calculation.","evidence":"Correct answer 5/6 with accurate step notes.","status":"likely_understood"}}'::jsonb,
    'Diya Patel', '5/6', 'LCM of 2 and 3 is 6. So 3/6 + 2/6 = 5/6.',
    4, TRUE, FALSE, NULL
),
(
    'SUB-03', 'demo', 'CHK-DEMO-01', 'STD-103', NOW() - INTERVAL '70 minutes',
    '{"id":"SUB-03","check_id":"CHK-DEMO-01","student_id":"STD-103","student_name":"Rohan Gupta","student_answer":"2/5","student_explanation":"I added 1+1 on top to get 2, and 2+3 on the bottom to get 5.","confidence":4,"is_understood":false,"detected_signal":{"category":"C4","label":"Possible Misconception: Added tops and bottoms directly across","description":"Student response suggests treating numerators and denominators as independent whole numbers (1/2 + 1/3 = 2/5).","evidence":"Selected/wrote 2/5. Explicitly confirmed adding 1+1 and 2+3.","status":"possible_pattern"}}'::jsonb,
    'Rohan Gupta', '2/5',
    'I added 1+1 on top to get 2, and 2+3 on the bottom to get 5.',
    4, FALSE, FALSE, NULL
),
(
    'SUB-04', 'demo', 'CHK-DEMO-01', 'STD-104', NOW() - INTERVAL '60 minutes',
    '{"id":"SUB-04","check_id":"CHK-DEMO-01","student_id":"STD-104","student_name":"Priya Patel","student_answer":"2/5","student_explanation":"1 piece plus 1 piece is 2 slices out of 5 slices total.","confidence":3,"is_understood":false,"detected_signal":{"category":"C4","label":"Possible Misconception: Added tops and bottoms directly across","description":"Student response suggests treating numerators and denominators as independent whole numbers (1/2 + 1/3 = 2/5).","evidence":"Answer 2/5 with whole-number piece summation model.","status":"possible_pattern"}}'::jsonb,
    'Priya Patel', '2/5', '1 piece plus 1 piece is 2 slices out of 5 slices total.',
    3, FALSE, FALSE, NULL
),
(
    'SUB-05', 'demo', 'CHK-DEMO-01', 'STD-105', NOW() - INTERVAL '50 minutes',
    '{"id":"SUB-05","check_id":"CHK-DEMO-01","student_id":"STD-105","student_name":"Ananya Singh","student_answer":"2/6","student_explanation":"Common denominator is 6, so I added the top numbers 1 + 1 = 2.","confidence":3,"is_understood":false,"detected_signal":{"category":"C3","label":"Possible Step Slip: Found common denominator but unscaled numerators","description":"Student correctly identified common denominator 6, but simply added numerators without multiplying by equivalence factors.","evidence":"Answer 2/6. Common denominator correct, numerator scaling omitted.","status":"possible_pattern"}}'::jsonb,
    'Ananya Singh', '2/6',
    'Common denominator is 6, so I added the top numbers 1 + 1 = 2.',
    3, FALSE, FALSE, NULL
),
(
    'SUB-06', 'demo', 'CHK-DEMO-01', 'STD-106', NOW() - INTERVAL '40 minutes',
    '{"id":"SUB-06","check_id":"CHK-DEMO-01","student_id":"STD-106","student_name":"Kabir Verma","student_answer":"2/5","student_explanation":"Added both top and bottom.","confidence":4,"is_understood":false,"detected_signal":{"category":"C4","label":"Possible Misconception: Added tops and bottoms directly across","description":"Student response suggests treating numerators and denominators as independent whole numbers (1/2 + 1/3 = 2/5).","evidence":"Answer 2/5. Followed add-across rule.","status":"possible_pattern"}}'::jsonb,
    'Kabir Verma', '2/5', 'Added both top and bottom.', 4, FALSE, FALSE, NULL
),
(
    'SUB-R01', 'demo', 'CHK-DEMO-01-RETEACH', 'STD-101', NOW() - INTERVAL '25 minutes',
    '{"id":"SUB-R01","check_id":"CHK-DEMO-01-RETEACH","student_id":"STD-101","student_name":"Aarav Sharma","student_answer":"7/12","student_explanation":"1/4 is 3/12 and 1/3 is 4/12. 3/12 + 4/12 = 7/12.","confidence":5,"is_understood":true,"detected_signal":{"category":"UNDERSTOOD","label":"Appears Understood","description":"Response matches target principle.","evidence":"Correct 7/12 with equivalent sixths/twelfths scaling.","status":"likely_understood"}}'::jsonb,
    'Aarav Sharma', '7/12',
    '1/4 is 3/12 and 1/3 is 4/12. 3/12 + 4/12 = 7/12.',
    5, TRUE, FALSE, NULL
),
(
    'SUB-R02', 'demo', 'CHK-DEMO-01-RETEACH', 'STD-103', NOW() - INTERVAL '20 minutes',
    '{"id":"SUB-R02","check_id":"CHK-DEMO-01-RETEACH","student_id":"STD-103","student_name":"Rohan Gupta","student_answer":"7/12","student_explanation":"After seeing the pizza model, I knew 2/7 was wrong. 3/12 + 4/12 = 7/12.","confidence":4,"is_understood":true,"detected_signal":{"category":"UNDERSTOOD","label":"Appears Understood","description":"Correct calculation following visual model intervention.","evidence":"Shifted from 2/5 to 7/12 with valid common denominator rationale.","status":"likely_understood"}}'::jsonb,
    'Rohan Gupta', '7/12',
    'After seeing the pizza model, I knew 2/7 was wrong. 3/12 + 4/12 = 7/12.',
    4, TRUE, FALSE, NULL
),
(
    'SUB-R03', 'demo', 'CHK-DEMO-01-RETEACH', 'STD-104', NOW() - INTERVAL '15 minutes',
    '{"id":"SUB-R03","check_id":"CHK-DEMO-01-RETEACH","student_id":"STD-104","student_name":"Priya Patel","student_answer":"7/12","student_explanation":"Converted both to 12ths: 3/12 and 4/12.","confidence":4,"is_understood":true,"detected_signal":{"category":"UNDERSTOOD","label":"Appears Understood","description":"Proper equivalence scaling demonstrated.","evidence":"Correct solution 7/12.","status":"likely_understood"}}'::jsonb,
    'Priya Patel', '7/12', 'Converted both to 12ths: 3/12 and 4/12.',
    4, TRUE, FALSE, NULL
),
(
    'SUB-R04', 'demo', 'CHK-DEMO-01-RETEACH', 'STD-106', NOW() - INTERVAL '10 minutes',
    '{"id":"SUB-R04","check_id":"CHK-DEMO-01-RETEACH","student_id":"STD-106","student_name":"Kabir Verma","student_answer":"2/7","student_explanation":"1+1=2, 4+3=7.","confidence":3,"is_understood":false,"detected_signal":{"category":"C4","label":"Possible Misconception: Added tops and bottoms directly across","description":"Pattern persisted on reassessment. 1-on-1 concrete fractional manipulative practice recommended.","evidence":"Answer 2/7 matches add-across pattern.","status":"needs_followup"}}'::jsonb,
    'Kabir Verma', '2/7', '1+1=2, 4+3=7.', 3, FALSE, FALSE, NULL
)
ON CONFLICT (tenant_id, id) DO NOTHING;
