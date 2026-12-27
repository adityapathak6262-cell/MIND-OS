# mindOS — Cognitive Learning Diagnostics Platform

<div align="center">
  <img src="./docs/images/mindos-preview.png" alt="mindOS Platform Preview" width="100%" />

  <p align="center">
    <strong>A wrong answer is a clue. Explore the reasoning behind it.</strong><br />
    An educational diagnostic prototype with rule-based response matching and Bayesian follow-up updates.
  </p>

  <p align="center">
    <a href="#key-features">Key Features</a> •
    <a href="#quickstart">Quickstart</a> •
    <a href="#architecture">Architecture</a> •
    <a href="#diagnostic-taxonomy">Diagnostic Taxonomy</a> •
    <a href="#teacher--student-workflows">Workflows</a> •
    <a href="#license">License</a>
  </p>
</div>

---

## 🌟 Overview

**MIND-OS** is an educational diagnostic prototype that demonstrates how structured questions and follow-up evidence can help educators investigate student responses.

The live backend uses deterministic rules for a limited set of question concepts and updates candidate probabilities with authored Bayesian likelihood ratios. It is not a trained or independently validated diagnostic model. Results are exploratory instructional signals, not student traits, grades, or high-stakes decisions.

---

## 🚀 Key Features

- **Floating Adaptive Pill Navigation**: Modern, distraction-free pill navbar with responsive states and instant student/teacher role switching.
- **Curriculum-linked examples**: The sample catalog covers selected Mathematics and Science concepts. The live rules do not support every catalogued question.
- **50-entry COGNIVAULT catalog**: A reference taxonomy; it is not evidence that all entries are detected or empirically validated by the live engine.
- **Evidence-oriented workflow**: Candidate signals and follow-up responses are shown for educator review. Evidence thresholds and authored likelihoods have not undergone independent calibration.
- **Interactive Teacher Workspace**: Live exit-ticket dashboards, automated error clustering, student review queue, and counter-example generator.
- **Mathematical Expression Engine**: Seamless inline LaTeX and mathematical fraction formatting for algebraic expressions.
- **Integrated User Manual (`?` Guide)**: Built-in onboarding manual accessible from anywhere in the platform.

---

## 🧠 Diagnostic Taxonomy

mindOS categorizes student errors into 5 foundational cognitive error dimensions:

| Category Code | Dimension | Observable Indicator | Example Remediation |
| :--- | :--- | :--- | :--- |
| **C1** | **Conceptual Gap** | Misapplies definitions or fundamental principles | Concrete visual representations & analogical scaffolds |
| **C2** | **Logical Reasoning** | Correct steps but invalid deductive link | Counter-example generation & claim-evidence reconciliation |
| **C3** | **Procedural Slip** | Knows formula but makes sign/step order execution error | Worked-example contrast & sequence checklist |
| **C4** | **Intuitive Misconception** | Strong naive mental model (e.g. adding denominators directly) | Cognitive conflict probe & targeted boundary testing |
| **C5** | **Factual Recall** | Forgets core constant, notation, or terminology | Spaced retrieval cues & teach-back prompts |

---

## 🛠️ Tech Stack

- **Frontend**: React 19, TypeScript, Tailwind CSS, Lucide Icons, Vite
- **Backend**: Python, FastAPI
- **Database**: PostgreSQL for sessions, student progress, class checks, and longitudinal evidence
- **Diagnostic engine**: Deterministic rules, distractor matching for selected concepts, and an authored Bayesian update step
- **Static curriculum data**: JSON served by the Python backend

---

## 💻 Quickstart

### Prerequisites

- **Python** (3.10+)
- **PostgreSQL** (15+)
- **Node.js** (v20+ recommended)
- **npm** (v9+)

### Installation & Local Setup

1. **Clone the repository**:
   ```bash
   git clone https://github.com/pj2411/mindOS.git
   cd mindOS
   ```

2. **Create a PostgreSQL role and database** (replace the example password with your own):
   ```bash
   psql -U postgres -c "CREATE ROLE mindos_app LOGIN PASSWORD 'replace-with-your-password';"
   psql -U postgres -c "CREATE DATABASE mindos OWNER mindos_app;"
   ```

3. **Configure and install the backend**:
   ```bash
   # Windows PowerShell
   Copy-Item .env.example .env
   # Edit .env and set the password in DATABASE_URL.
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   ```

4. **Install frontend dependencies**:
   ```bash
   npm --prefix frontend install --legacy-peer-deps
   ```

5. **Run the backend and frontend in separate terminals**:
   ```bash
   # Terminal 1: FastAPI backend (applies pending migrations and one-time demo seeds)
   npm --prefix frontend run dev:backend

   # Terminal 2: React/Vite frontend
   npm --prefix frontend run dev
   ```

6. **Open the app** at [`http://localhost:3000`](http://localhost:3000). Vite proxies API requests to FastAPI on port 8000.

For production, build the React app with `npm --prefix frontend run build`, set `DATABASE_URL`, then run `npm --prefix frontend start`. FastAPI serves the built frontend when `dist/index.html` exists.

The three components are `frontend/` (React/Vite), `backend/` (Python/FastAPI), and `database/` (PostgreSQL migrations and seeds). PostgreSQL is the source of truth for mutable application state. Core session, profile, class-check, submission, and attempt fields use relational columns, constraints, and indexes; JSONB retains flexible evidence and API details. Startup serializes migration checks with a PostgreSQL advisory lock, applies each SQL migration transactionally once, and records the Python demo seed once. Add a numbered migration for schema changes and a separately versioned SQL seed for demo-data changes. Configure `DATABASE_URL` in the untracked root `.env` file and never commit database credentials.

### Production API setup

Production mode uses stateless service API keys. It does **not** implement browser login, password accounts, refresh tokens, or a browser session. Do not expose an API key in a public web page. A deployed interactive UI needs a trusted server-side identity provider or backend-for-frontend before real users can sign in.

Set `APP_MODE=production`, configure a non-superuser PostgreSQL account without `BYPASSRLS`, and provide `API_KEYS_JSON` through the deployment secret manager. Each key maps to a unique name, role (`student`, `teacher`, or `admin`), and `tenant_id`; student keys must also map to their own `student_id`. Keys need at least 32 characters. Example shape (replace the placeholder with a secret generated and stored outside source control):

```json
[{"name":"school-admin","key":"REPLACE_WITH_A_RANDOM_32_CHARACTER_OR_LONGER_SECRET","role":"admin","tenant_id":"school-1"}]
```

Send the secret with `X-API-Key`. Use `GET /auth/me` to verify identity. Keys are stateless: revoke one by removing it from the secret configuration and restarting/reloading the service. Set `CORS_ORIGINS` to exact HTTPS origins. Requests are capped by `MAX_REQUEST_BYTES` (default 32768) and rate-limited by source IP in each backend process (`RATE_LIMIT_PER_MINUTE`, default 120); use gateway-level distributed rate limiting when running multiple replicas. Tenant row-level security is enforced by PostgreSQL for all mutable records; production startup refuses superuser or `BYPASSRLS` connections. Demo records are seeded only in demo mode and the production configuration rejects the demo tenant.

The API includes `GET /api/privacy/student/{student_id}/export` and `DELETE /api/privacy/student/{student_id}` for tenant-authorized export and erasure. Deletes are immediate and irreversible from the API; configure and test database backups/retention before relying on it. `POST /api/evidence/reset-demo` is limited to the demo tenant. Existing databases upgraded from earlier releases may contain legacy sample rows labeled as tenant `demo`; production API keys cannot access that tenant. Review/export legacy data before applying your organization's retention policy.

### Privacy and deployment limits

This repository does not itself provide a compliance certification, privacy impact assessment, legal review, browser authentication, or a data-processing agreement. TLS must be terminated at a trusted HTTPS proxy/load balancer; database encryption at rest and backup encryption depend on the selected hosting provider. Audit events are written for authenticated API activity. Do not submit real student data until your organization has completed its required privacy, security, consent, and legal reviews.

See `docs/deployment.md` for container operation, backups, restore, CI, and smoke checks. `skill/SKILL.md` documents the API integration package and makes no claim about a third-party marketplace upload format.

### Tests

Point `MIND_OS_TEST_DATABASE_URL` at a dedicated PostgreSQL test database before running the API tests:
```powershell
$env:MIND_OS_TEST_DATABASE_URL = "postgresql://mindos_app:your-password@localhost:5432/mindos_test"
python -m unittest discover -s tests -v
npm --prefix frontend run lint
npm --prefix frontend run build
```

---

## 🧭 Teacher & Student Workflows

### 👩‍🏫 Teacher Workflow
1. Navigate to **Class check** and select or create an Exit Ticket (e.g., *FRAC-7A*).
2. Share the check code with the classroom.
3. Inspect live student submissions clustered by diagnosed misconception.
4. Review provisional AI signals, approve/adjust diagnoses, and assign counter-example reteach tasks.

### 🧑‍🎓 Student Workflow
1. Open **My learning** to view curriculum mastery across Mathematics, Science, and Social Science.
2. Complete interactive diagnostic items and explain intermediate working steps.
3. Answer the single targeted follow-up probe to verify understanding.
4. Receive targeted, blame-free feedback with step-by-step visual help.

---

## Privacy & Safety

- Student records are tenant-scoped in PostgreSQL; production API access is authenticated using configured API keys and role checks.
- Rule-generated signals are exploratory and require educator interpretation; the live pattern rules and probability updates are not independently validated or calibrated.
- Export and delete endpoints are provided for tenant-authorized operators. Audit events record authenticated API actions.
- This software is not certified as FERPA-, DPDP-, or COPPA-compliant. Operators are responsible for legal review, consent, secure HTTPS hosting, database/backup encryption, and retention configuration.

---

## 📄 License

Distributed under the Apache 2.0 License. See `LICENSE` for more information.

---

<div align="center">
  <sub>Built with ❤️ for thoughtful, evidence-based classroom teaching.</sub>
</div>