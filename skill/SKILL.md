---
name: mindos-learning-diagnostics
description: Use MIND-OS to run tenant-scoped learning diagnostic API workflows, retrieve evidence, and support teacher review.
---

# MIND-OS Learning Diagnostics API

MIND-OS is an educational software prototype. Use it only with a deployment and data set the operator is authorized to access. This skill describes the HTTP API; it does not imply an official marketplace upload format.

## Configure

Set the deployment origin and a tenant-scoped service key in the skill runner's secret store:

- `MINDOS_BASE_URL`: HTTPS origin of the operator's deployment.
- `MINDOS_API_KEY`: API key supplied by that deployment operator. Never put a key in prompts, source files, logs, or a browser bundle.

Send the key as `X-API-Key`. Call `GET /auth/me` first to confirm the configured role and tenant. The API uses stateless service keys, not browser login or user sessions. Operators revoke access by rotating/removing keys in their deployment configuration.

## Capabilities

- Read question, curriculum, taxonomy, and intervention catalogs.
- Start a diagnostic session; submit an answer; retrieve the configured follow-up and Bayesian update.
- Read student progress and longitudinal evidence when the key's role and tenant allow it.
- Create and review class checks with a teacher/admin key.
- Export or erase a student's records through the tenant-authorized privacy endpoints.

Roles are `student`, `teacher`, and `admin`. Student keys are bound to one `student_id`; teacher/admin keys are scoped to one `tenant_id`. PostgreSQL row-level security applies the tenant boundary.

## Inputs and outputs

Diagnostic start accepts `student_id` and optional `question_id` for teacher/admin keys. Student keys use their configured student identity. Answer submission accepts `student_answer`, optional `student_explanation`, `student_steps`, and `confidence`. Responses include a candidate diagnosis, evidence, and (when configured for that question) a targeted follow-up.

Example:

```sh
curl --fail-with-body \
  -H "X-API-Key: $MINDOS_API_KEY" \
  "$MINDOS_BASE_URL/auth/me"

curl --fail-with-body \
  -H "X-API-Key: $MINDOS_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"student_id":"student-123","question_id":"Q-FRAC-01"}' \
  "$MINDOS_BASE_URL/diagnostics/start"
```

Use the returned `session_id` for `/diagnostics/{session_id}/answer`, then use its targeted follow-up option with `/diagnostics/{session_id}/verify`.

## Limits and safety

The API defaults to a 32 KiB request body limit and 120 requests per minute per source IP per backend process; operators can configure both. Multi-replica deployments should add shared gateway rate limiting. The API does not provide a pricing plan or guaranteed service-level agreement.

The live engine is deterministic rule/distractor matching for selected concepts plus an authored Bayesian follow-up update. It is not a trained, generally capable, or independently calibrated model. The 50-entry taxonomy is a catalog; it does not mean every pattern is detected. Outputs are exploratory instructional signals and must not be used as grades, diagnoses, or high-stakes decisions.

Production UI authentication is not included. Do not expose service keys in a web page or use this prototype with real student data before the operator completes privacy/legal review, consent, HTTPS/TLS termination, database and backup encryption arrangements, key management, retention policy, and incident response.

## Privacy and support

The deployment stores student identifiers, responses, explanations, class submissions, teacher notes, and API audit events in PostgreSQL. Authorized callers can use `GET /api/privacy/student/{student_id}/export` and `DELETE /api/privacy/student/{student_id}`. Deletion is immediate and irreversible for live records but does not erase backups or audit events. Retention and backup lifecycle are operator responsibilities.

This package does not claim FERPA, DPDP, COPPA, or other compliance certification. The software contains no staffed support contact; each operator must publish their own support and privacy contact.
